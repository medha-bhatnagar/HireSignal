"""Collects the public GitHub data HireSignal sends to the AI.

One request per piece of data, run side by side, with these rules:
- Forks are left out, so a developer is judged on their own work.
- A repo GitHub won't answer for is skipped instead of failing the whole lookup.
- Each request waits up to 10 seconds and is tried once more if it times out
  or GitHub has a brief server error.
- GitHub's rate limit and an expired sign-in raise their own errors, so the
  extension can say what actually went wrong.
"""
import asyncio
import base64
import logging
from collections import defaultdict
from datetime import datetime

import httpx

from .analytics import DEPENDENCY_FILES, FRAMEWORK_KEYWORDS, INFRA_INDICATORS, is_recent
from .services import BASE_URL, build_headers


def _headers(token):
    # Leaves out Authorization when there's no token at all, instead of sending "Bearer None".
    headers = build_headers(token)
    if headers.get("Authorization") == "Bearer None":
        del headers["Authorization"]
    return headers

logger = logging.getLogger(__name__)

TIMEOUT = httpx.Timeout(10.0, connect=5.0)
PARALLEL_REQUESTS = 8
README_CHARS = 4000


class GitHubRateLimited(Exception):
    """GitHub has refused more requests for now."""


class GitHubSignInExpired(Exception):
    """GitHub rejected the signed-in user's own token."""


def _is_rate_limit(response):
    if response.status_code == 429:
        return True
    return response.status_code == 403 and (
        response.headers.get("x-ratelimit-remaining") == "0" or "rate limit" in response.text.lower()
    )


class GitHub:
    def __init__(self, client, token=None):
        self.client = client
        self.token = token
        self.slots = asyncio.Semaphore(PARALLEL_REQUESTS)

    async def get(self, path):
        """Returns the response for one GitHub API path, trying once more on a brief failure."""
        async with self.slots:
            for attempt in (1, 2):
                try:
                    response = await self.client.get(f"{BASE_URL}{path}", headers=_headers(self.token))
                except httpx.TimeoutException:
                    if attempt == 2:
                        raise
                    continue
                if response.status_code >= 500 and attempt == 1:
                    continue
                break
        if _is_rate_limit(response):
            raise GitHubRateLimited()
        if response.status_code == 401 and self.token:
            raise GitHubSignInExpired()
        return response

    async def get_json(self, path, required=False):
        """GitHub's JSON for a path. Returns None if GitHub won't answer, unless the data is required."""
        try:
            response = await self.get(path)
        except (GitHubRateLimited, GitHubSignInExpired):
            raise
        except httpx.HTTPError as error:
            if required:
                raise
            logger.info("Skipped %s: %s", path, type(error).__name__)
            return None
        if required:
            response.raise_for_status()
        elif response.status_code != 200:
            logger.info("Skipped %s: GitHub returned %s", path, response.status_code)
            return None
        return response.json()


async def _file_text(github, owner, repo, path):
    data = await github.get_json(f"/repos/{owner}/{repo}/contents/{path}")
    encoded = data.get("content") if isinstance(data, dict) else None
    if not encoded:
        return None
    return base64.b64decode(encoded).decode("utf-8", errors="ignore")


async def _repo_stack(github, owner, repo):
    """Infrastructure and frameworks found in one repo's top folder and dependency files."""
    contents = await github.get_json(f"/repos/{owner}/{repo}/contents/")
    if not isinstance(contents, list):
        return set()
    names = {item.get("name") for item in contents}
    files = {item.get("name") for item in contents if item.get("type") == "file"}

    found = {label for name, label in INFRA_INDICATORS.items() if name in names}
    texts = await asyncio.gather(*(_file_text(github, owner, repo, name) for name in DEPENDENCY_FILES if name in files))
    for text in texts:
        if text:
            lowered = text.lower()
            found.update(label for keyword, label in FRAMEWORK_KEYWORDS.items() if keyword in lowered)
    return found


def _top_languages(language_lists):
    totals = defaultdict(int)
    for languages in language_lists:
        for language, size in (languages or {}).items():
            totals[language] += size
    return [language for language, _ in sorted(totals.items(), key=lambda item: item[1], reverse=True)[:3]]


async def build_profile_data(username, token=None, transport=None):
    # transport lets the tests stand in for GitHub.
    async with httpx.AsyncClient(timeout=TIMEOUT, transport=transport) as client:
        github = GitHub(client, token)
        user, repos = await asyncio.gather(
            github.get_json(f"/users/{username}", required=True),
            github.get_json(f"/users/{username}/repos?per_page=100&sort=pushed", required=True),
        )
        owner = user.get("login") or username
        own_repos = [repo for repo in repos if not repo.get("fork")]
        recent_repos = [repo for repo in own_repos if is_recent(repo)]

        language_lists, stacks, readme = await asyncio.gather(
            asyncio.gather(*(github.get_json(f"/repos/{owner}/{repo['name']}/languages") for repo in own_repos)),
            asyncio.gather(*(_repo_stack(github, owner, repo["name"]) for repo in recent_repos)),
            _file_text_readme(github, owner),
        )

    stack = set().union(*stacks) if stacks else set()
    created = user.get("created_at")
    return {
        "profile_image": f"https://github.com/{owner}.png",
        "full_name": user.get("name") or "",
        "username": owner,
        "profile_readme": (readme or "")[:README_CHARS],
        "bio": user.get("bio") or "",
        "account_age": datetime.fromisoformat(created.replace("Z", "+00:00")) if created else None,
        "tech_stack": _top_languages(language_lists) + sorted(stack),
    }


async def _file_text_readme(github, owner):
    """The profile README, from the repo named after the user, if there is one."""
    data = await github.get_json(f"/repos/{owner}/{owner}/readme")
    encoded = data.get("content") if isinstance(data, dict) else None
    if not encoded:
        return None
    return base64.b64decode(encoded).decode("utf-8", errors="ignore")
