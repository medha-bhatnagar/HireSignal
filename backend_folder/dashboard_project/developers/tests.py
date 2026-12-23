"""Run with: python manage.py test. GitHub and Groq are replaced, so nothing is sent."""
import json
from datetime import timedelta
from io import StringIO
from unittest.mock import AsyncMock, Mock, patch

import groq
import httpx
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.db import connection
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from ai.generate import generate_job_match, generate_summary, parse_match
from common.models import RateLimitEntry, SearchHistory
from common.ratelimit import DailyLimitReached
from jobs.models import JobMatchResult

from .models import Profile

PROFILE = {
    "profile_image": "",
    "full_name": "Ada",
    "username": "ada",
    "profile_readme": "",
    "bio": "",
    "account_age": timezone.now(),
    "tech_stack": ["Python"],
}
MATCH = {"score": 80, "explanation": "Knows Python.", "found": ["Python"], "not_found": ["Go"]}


def fake(target, **kwargs):
    return patch(target, new_callable=AsyncMock, **kwargs)


@override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})
class ApiTests(TestCase):
    def setUp(self):
        cache.clear()
        self.github = self.enterContext(fake("developers.views.build_profile_data", return_value=dict(PROFILE)))
        self.summary = self.enterContext(fake("developers.views.generate_summary", return_value="Experienced."))
        self.match = self.enterContext(fake("developers.views.generate_job_match", return_value=MATCH))

    def analyze(self, username="ada", **headers):
        return self.client.get(f"/api/analyze/{username}/", headers=headers)

    def ask_match(self, username="ada", requirements="Python developer", **headers):
        return self.client.post(
            f"/api/match/{username}/", {"requirements": requirements}, "application/json", headers=headers
        )

    # Sign-in

    def make_user(self):
        return get_user_model().objects.create(username="ada", github_id="1")

    def test_signed_in_user_gets_history(self):
        token = AccessToken.for_user(self.make_user())
        self.assertEqual(self.analyze(Authorization=f"Bearer {token}").status_code, 200)
        self.assertEqual(SearchHistory.objects.count(), 1)

    def test_expired_token_gets_401_so_the_extension_refreshes(self):
        token = AccessToken.for_user(self.make_user())
        token.set_exp(lifetime=-timedelta(minutes=1))
        self.assertEqual(self.analyze(Authorization=f"Bearer {token}").status_code, 401)

    def test_refresh_token_gives_a_working_access_token(self):
        refresh = str(RefreshToken.for_user(self.make_user()))
        reply = self.client.post("/auth/refresh/", {"refresh": refresh}, "application/json")
        self.assertEqual(self.analyze(Authorization=f"Bearer {reply.json()['access']}").status_code, 200)

    # Rate limits

    @override_settings(RATE_LIMIT_ANONYMOUS_PER_HOUR=2)
    def test_anonymous_limit_per_device(self):
        codes = [self.analyze(**{"X-Device-Id": "a"}).status_code for _ in range(3)]
        self.assertEqual(codes, [200, 200, 429])
        self.assertEqual(self.analyze(**{"X-Device-Id": "b"}).status_code, 200)

    @override_settings(RATE_LIMIT_ANONYMOUS_PER_IP_PER_HOUR=3)
    def test_changing_the_device_id_does_not_avoid_the_limit(self):
        codes = [self.analyze(**{"X-Device-Id": f"new-{i}"}).status_code for i in range(4)]
        self.assertEqual(codes, [200, 200, 200, 429])

    @override_settings(RATE_LIMIT_ANONYMOUS_PER_HOUR=1)
    def test_blocked_requests_are_not_counted_and_say_when_to_retry(self):
        self.analyze(**{"X-Device-Id": "a"})
        blocked = self.analyze(**{"X-Device-Id": "a"})
        self.assertGreater(int(blocked["Retry-After"]), 0)
        self.assertEqual(set(RateLimitEntry.objects.values_list("request_count", flat=True)), {1})

    # Saved results

    def test_repeat_profile_uses_the_saved_summary(self):
        self.analyze()
        self.analyze("ADA")
        self.assertEqual((self.github.await_count, self.summary.await_count), (1, 1))

    def test_repeat_match_skips_both_github_and_the_ai(self):
        first, second = self.ask_match(), self.ask_match("ADA", " Python developer ")
        self.assertEqual(first.json(), {"username": "ada", "job_match": "Knows Python.", "score": 80, "found": ["Python"], "not_found": ["Go"]})
        self.assertEqual(second.json(), first.json())
        self.assertEqual((self.github.await_count, self.match.await_count), (1, 1))

    def test_old_summary_is_remade(self):
        self.analyze()
        Profile.objects.update(updated_at=timezone.now() - timedelta(days=31))
        self.analyze()
        self.assertEqual(self.summary.await_count, 2)
        self.assertEqual(Profile.objects.count(), 1)

    def test_removed_profile_is_deleted_and_not_analyzed_again(self):
        self.analyze()
        self.ask_match()
        call_command("remove_profile", "ADA", verbosity=0, stdout=StringIO())
        self.assertFalse(Profile.objects.exists() or JobMatchResult.objects.exists())
        self.assertEqual([self.analyze().status_code, self.ask_match().status_code], [404, 404])
        self.assertEqual((self.summary.await_count, self.match.await_count), (1, 1))

    # Bad input and outside failures

    def test_shared_daily_limit_gives_a_clear_message(self):
        self.summary.side_effect = DailyLimitReached
        reply = self.analyze()
        self.assertEqual(reply.status_code, 503)
        self.assertIn("tomorrow", reply.json()["error"])

    @override_settings(CLIENT_IP_META_KEY="HTTP_X_REAL_IP", RATE_LIMIT_ANONYMOUS_PER_IP_PER_HOUR=1)
    def test_online_visitors_are_counted_separately(self):
        codes = [self.analyze(**{"X-Real-Ip": ip}).status_code for ip in ("1.1.1.1", "2.2.2.2", "1.1.1.1")]
        self.assertEqual(codes, [200, 200, 429])

    def test_public_pages_load(self):
        self.assertContains(self.client.get("/"), "HireSignal")
        self.assertContains(self.client.get("/privacy/"), "Groq")

    def test_bad_job_descriptions_are_refused(self):
        for requirements in ("", "   ", None, 5, "x" * 10_001):
            self.assertEqual(self.ask_match(requirements=requirements).status_code, 400)
        self.github.assert_not_awaited()

    def test_unknown_profile_gets_a_clear_message(self):
        request = httpx.Request("GET", "https://api.github.com/users/nobody")
        response = httpx.Response(404, request=request)
        self.github.side_effect = httpx.HTTPStatusError("not found", request=request, response=response)
        reply = self.analyze("nobody")
        self.assertEqual(reply.status_code, 404)
        self.assertIn("no profile", reply.json()["error"])

    def test_failed_match_is_not_saved(self):
        self.match.side_effect = ValueError("bad reply")
        self.assertEqual(self.ask_match().status_code, 502)
        self.match.side_effect = None
        self.assertEqual(self.ask_match().status_code, 200)


class EncryptionTests(TestCase):
    def test_github_token_is_encrypted_in_the_database(self):
        user = get_user_model().objects.create(username="ada", github_access_token="secret-token")
        with connection.cursor() as cursor:
            cursor.execute("SELECT github_access_token FROM accounts_user")
            stored = cursor.fetchone()[0]
        self.assertNotIn("secret-token", stored)
        user.refresh_from_db()
        self.assertEqual(user.github_access_token, "secret-token")


GOOD_REPLY = '{"score": 80, "explanation": " Good. ", "found": ["Python", " "], "not_found": []}'


class AiReplyTests(TestCase):
    def setUp(self):
        self.create = AsyncMock()
        groq_client = self.enterContext(patch("ai.generate.AsyncGroq"))
        groq_client.return_value.__aenter__.return_value.chat.completions.create = self.create

    def reply(self, text):
        return Mock(choices=[Mock(message=Mock(content=text))])

    def test_only_well_formed_replies_are_accepted(self):
        good = {"score": 80, "explanation": "Good.", "found": ["Python"], "not_found": []}
        self.assertEqual(parse_match(GOOD_REPLY), good)
        for bad in (
            {"score": 101}, {"score": "80"}, {"score": True}, {"explanation": ""},
            {"found": "Python"}, {"found": [1]}, {"not_found": None},
        ):
            self.assertIsNone(parse_match(json.dumps({**good, **bad})), bad)
        for bad in (None, "80%", "[]", '{"score": 80}'):
            self.assertIsNone(parse_match(bad), bad)

    async def test_a_malformed_reply_is_tried_once_more(self):
        request = httpx.Request("POST", "https://api.groq.com")
        broken = groq.BadRequestError(
            "json_validate_failed", response=httpx.Response(400, request=request), body=None
        )
        for first in (self.reply("Sure! 80%"), broken):
            self.create.side_effect = [first, self.reply(GOOD_REPLY)]
            self.assertEqual((await generate_job_match({}, "x"))["score"], 80)
        self.create.side_effect = [self.reply("no"), self.reply("no")]
        with self.assertRaises(ValueError):
            await generate_job_match({}, "x")

    @override_settings(DAILY_AI_LIMIT=2)
    async def test_everyone_shares_one_daily_limit(self):
        self.create.side_effect = lambda **_: self.reply("Experienced.")
        for _ in range(2):
            self.assertEqual(await generate_summary({}), "Experienced.")
        with self.assertRaises(DailyLimitReached):
            await generate_summary({})
        self.assertEqual(self.create.await_count, 2)


def b64(text):
    import base64
    return base64.b64encode(text.encode()).decode()


RECENT = timezone.now().isoformat().replace("+00:00", "Z")


class GitHubDataTests(TestCase):
    """build_profile_data against a stand-in for GitHub's API."""

    def run_gather(self, routes, token=None):
        import asyncio
        from developers.gather import build_profile_data

        self.calls = []

        def handler(request):
            path = request.url.path + (f"?{request.url.query.decode()}" if request.url.query else "")
            self.calls.append(path)
            answer = routes.get(path, (404, {}))
            if isinstance(answer, Exception):
                raise answer
            if callable(answer):
                answer = answer()
            status, body = answer
            return httpx.Response(status, json=body, headers={"x-ratelimit-remaining": "0"} if status == 403 else {})

        return asyncio.run(build_profile_data("ada", token=token, transport=httpx.MockTransport(handler)))

    def routes(self):
        return {
            "/users/ada": (200, {"login": "ada", "name": "Ada", "bio": "Hi", "created_at": "2020-01-01T00:00:00Z"}),
            "/users/ada/repos?per_page=100&sort=pushed": (200, [
                {"name": "mine", "fork": False, "pushed_at": RECENT},
                {"name": "broken", "fork": False, "pushed_at": RECENT},
                {"name": "forked", "fork": True, "pushed_at": RECENT},
            ]),
            "/repos/ada/mine/languages": (200, {"Python": 900, "TypeScript": 100}),
            "/repos/ada/broken/languages": (451, {}),
            "/repos/ada/forked/languages": (200, {"Zig": 99999}),
            "/repos/ada/mine/contents/": (200, [{"name": "requirements.txt", "type": "file"}, {"name": "Dockerfile", "type": "file"}]),
            "/repos/ada/mine/contents/requirements.txt": (200, {"content": b64("django\n")}),
            "/repos/ada/broken/contents/": httpx.ReadTimeout("slow"),
            "/repos/ada/ada/readme": (200, {"content": b64("# Hello")}),
        }

    def test_forks_are_left_out_and_a_failing_repo_is_skipped(self):
        data = self.run_gather(self.routes())
        self.assertEqual(data["tech_stack"], ["Python", "TypeScript", "Django", "Docker"])
        self.assertEqual(data["profile_readme"], "# Hello")
        self.assertFalse(any("forked" in call and "languages" not in call for call in self.calls))
        self.assertNotIn("Zig", data["tech_stack"])

    def test_a_slow_request_is_tried_once_more(self):
        routes = self.routes()
        attempts = []

        def slow_once():
            attempts.append(1)
            if len(attempts) == 1:
                raise httpx.ReadTimeout("slow")
            return (200, {"Python": 5})

        routes["/repos/ada/mine/languages"] = slow_once
        data = self.run_gather(routes)
        self.assertEqual(len(attempts), 2)
        self.assertEqual(data["tech_stack"][0], "Python")

    def test_rate_limit_and_expired_sign_in_have_their_own_errors(self):
        from developers.gather import GitHubRateLimited, GitHubSignInExpired

        routes = self.routes()
        routes["/repos/ada/mine/languages"] = (403, {"message": "API rate limit exceeded"})
        with self.assertRaises(GitHubRateLimited):
            self.run_gather(routes)
        routes = self.routes()
        routes["/users/ada"] = (401, {"message": "Bad credentials"})
        with self.assertRaises(GitHubSignInExpired):
            self.run_gather(routes, token="old-token")

    def test_missing_profile_is_reported(self):
        routes = self.routes()
        routes["/users/ada"] = (404, {})
        with self.assertRaises(httpx.HTTPStatusError):
            self.run_gather(routes)
