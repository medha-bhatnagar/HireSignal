import logging
from functools import wraps

import groq
import httpx
from django.conf import settings
from django.http import JsonResponse
from django.utils import timezone
from asgiref.sync import sync_to_async
from .models import Profile, MetricData, FileData
from ai.generate import generate_summary, generate_job_match
import json
from django.views.decorators.csrf import csrf_exempt

from clients.decorators import optional_jwt
from common.ratelimit import DailyLimitReached, rate_limited
from common.models import RemovedProfile, SearchHistory
from cache.utils import get_or_set, make_cache_key
from jobs.models import JobMatchResult

from .services import(
    request_user,
    request_repo,
    request_repo_info,
    request_repo_languages,
    pull_info, 
    issues,
    top_3_starred_repos,
    readme_encoded,
    get_repo_contents,
    get_file_content
)
from .analytics import(
    profile_pic,
    creation_date,
    total_issues_opened,
    open_issues,
    closed_issues,
    issue_close_rate,
    top_languages,
    display_name,
    display_username,
    get_repo_name,
    get_bio,
    account_creation,
    top_languages,
    readme_decoded,
    profile_readme,
    is_recent,
    get_recent_repos,
    detect_repo_stack,
    detect_tech_stack
)


logger = logging.getLogger(__name__)
MAX_JOB_DESCRIPTION_CHARS = 10_000


def profile_request(view_func):
    """Skips removed profiles, and turns GitHub and AI failures into clear messages."""
    @wraps(view_func)
    async def wrapper(request, username, *args, **kwargs):
        try:
            if await sync_to_async(RemovedProfile.objects.filter(username=username.lower()).exists)():
                return JsonResponse({"error": "This profile isn't available in HireSignal."}, status=404)
            return await view_func(request, username, *args, **kwargs)
        except DailyLimitReached:
            return JsonResponse(
                {"error": "HireSignal has used all its free AI requests for today. Try again tomorrow."}, status=503
            )
        except groq.RateLimitError:
            return JsonResponse({"error": "The AI is busy. Try again in a minute."}, status=503)
        except httpx.HTTPStatusError as error:
            if error.response.status_code == 404:
                return JsonResponse({"error": "GitHub has no profile with that name."}, status=404)
            logger.warning("GitHub returned %s", error.response.status_code)
        except httpx.HTTPError as error:
            logger.warning("Couldn't reach GitHub: %s", type(error).__name__)
        except (groq.APIError, ValueError) as error:
            logger.warning("AI request failed: %s", type(error).__name__)
            return JsonResponse({"error": "The AI couldn't finish that. Try again in a minute."}, status=502)
        return JsonResponse({"error": "GitHub isn't answering right now. Try again in a few minutes."}, status=502)

    return wrapper


async def build_profile_data(username, token=None):
    # token: the requesting user's personal GitHub access token, if they're
    # logged in (set by clients.decorators.optional_jwt as
    # request.github_token). Threaded through every GitHub call below so an
    # authenticated user's lookups draw from their own 5,000/hr GitHub quota
    # instead of the shared fallback token in developers/services.py.
    bio = await get_bio(username, token=token) or ""
    name = await display_name(username, token=token) or ""
    pic = await profile_pic(username, token=token) or ""
    languages = await top_languages(username, token=token)
    stack = await detect_tech_stack(username, token=token)
    tech_stack = [lang["language"] for lang in languages if lang["language"]] + stack
    account_age = await account_creation(username, token=token)
    profile_text_readme = (await profile_readme(username, token=token) or "")[:4000]
    resolved_username = await display_username(username, token=token)

    return {
        "profile_image": pic,
        "full_name": name,
        "username": resolved_username,
        "profile_readme": profile_text_readme,
        "bio": bio,
        "account_age": account_age,
        "tech_stack": tech_stack,
    }


@optional_jwt
@rate_limited
@profile_request
async def analyze_profile(request, username):

    existing_profile = await sync_to_async(
        Profile.objects.filter(
            username__iexact=username, updated_at__gt=timezone.now() - settings.PROFILE_MAX_AGE
        ).first
    )()

    if existing_profile and existing_profile.ai_summary:
        if request.user:
            await sync_to_async(SearchHistory.objects.create)(
                user=request.user,
                request_type="profile",
                target_username=existing_profile.username,
                profile=existing_profile,
            )
        return JsonResponse({
            "username": existing_profile.username,
            "full_name": existing_profile.full_name,
            "bio": existing_profile.bio,
            "tech_stack": existing_profile.tech_stack,
            "ai_summary": existing_profile.ai_summary,
            "saved": True,
        })

    save_profile = sync_to_async(Profile.objects.update_or_create)

    data = await build_profile_data(username, token=request.github_token)
    summary = await generate_summary(data)

    profile_obj, _ = await save_profile(
        username=data["username"],
        defaults={
            "profile_image": data["profile_image"],
            "full_name": data["full_name"],
            "username": data["username"],
            "profile_readme": data["profile_readme"],
            "bio": data["bio"],
            "account_age": data["account_age"],
            "tech_stack": data["tech_stack"],
            "ai_summary": summary,
            "updated_at": timezone.now(),
        },
    )

    if request.user:
        await sync_to_async(SearchHistory.objects.create)(
            user=request.user,
            request_type="profile",
            target_username=data["username"],
            profile=profile_obj,
        )

    data["ai_summary"] = summary
    data["saved"] = True

    return JsonResponse(data)

@csrf_exempt
@optional_jwt
@rate_limited
@profile_request
async def match_job(request, username):

    if request.method != "POST":
        return JsonResponse(
            {"error": "POST request required"},
            status=400
        )

    try:
        body = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse(
            {"error": "Invalid JSON"},
            status=400
        )

    job_requirements = body.get("requirements") if isinstance(body, dict) else None
    if not isinstance(job_requirements, str) or not job_requirements.strip():
        return JsonResponse(
            {"error": "Job requirements required"},
            status=400
        )

    job_requirements = job_requirements.strip()
    if len(job_requirements) > MAX_JOB_DESCRIPTION_CHARS:
        return JsonResponse(
            {"error": f"Keep the job description under {MAX_JOB_DESCRIPTION_CHARS:,} characters."},
            status=400
        )

    # GitHub usernames ignore case, so "Medha" and "medha" share one result.
    username = username.lower()
    # "v3" keeps results saved in older formats from being reused.
    job_hash = make_cache_key("v3", username, job_requirements)

    # Hot cache (TTL'd, see cache/utils.py): avoids repeating the GitHub calls
    # and re-spending LLM tokens
    # for an identical username+job-description pair within the TTL window,
    # regardless of which user (or an anonymous caller) asks for it.
    async def compute_match():
        # Inside this function so a cached result skips GitHub too. Uses the
        # caller's personal token if they're signed in.
        profile_data = await build_profile_data(username, token=request.github_token)
        return await generate_job_match(profile_data, job_requirements)

    match = await get_or_set(f"job_match:{job_hash}", compute_match)

    # Durable record (never expires, unlike the cache above): this is what
    # SearchHistory points to, and what lets this result still be looked up
    # by an admin/analytics query even after the cache entry has expired.
    job_match_obj, _ = await sync_to_async(JobMatchResult.objects.update_or_create)(
        target_username=username,
        job_description_hash=job_hash,
        defaults={
            "job_description_text": job_requirements,
            "match_result_text": json.dumps(match),
        },
    )

    if request.user:
        await sync_to_async(SearchHistory.objects.create)(
            user=request.user,
            request_type="job_match",
            target_username=username,
            job_match=job_match_obj,
        )

    return JsonResponse({
        "username": username,
        "job_match": match["explanation"],
        "score": match["score"],
        "found": match["found"],
        "not_found": match["not_found"],
    })
