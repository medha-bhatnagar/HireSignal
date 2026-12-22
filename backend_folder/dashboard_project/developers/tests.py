"""Run with: python manage.py test. GitHub and Groq are replaced, so nothing is sent."""
from datetime import timedelta
from unittest.mock import AsyncMock, patch

import groq
import httpx
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import connection
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from ai.generate import generate_job_match, parse_match
from common.models import RateLimitEntry, SearchHistory

PROFILE = {
    "profile_image": "",
    "full_name": "Ada",
    "username": "ada",
    "profile_readme": "",
    "bio": "",
    "account_age": timezone.now(),
    "tech_stack": ["Python"],
}
MATCH = {"score": 80, "explanation": "Knows Python."}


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
        self.assertEqual(first.json(), {"username": "ada", "job_match": "Knows Python.", "score": 80})
        self.assertEqual(second.json(), first.json())
        self.assertEqual((self.github.await_count, self.match.await_count), (1, 1))

    # Bad input and outside failures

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


class MatchReplyTests(TestCase):
    def test_only_well_formed_replies_are_accepted(self):
        self.assertEqual(parse_match('{"score": 80, "explanation": " Good. "}'), {"score": 80, "explanation": "Good."})
        for bad in (None, "80%", "[]", '{"score": 80}', '{"score": 101, "explanation": "x"}',
                    '{"score": "80", "explanation": "x"}', '{"score": true, "explanation": "x"}',
                    '{"score": 80, "explanation": ""}'):
            self.assertIsNone(parse_match(bad), bad)

    async def test_a_malformed_reply_is_tried_once_more(self):
        def reply(text):
            completion = AsyncMock()
            completion.choices = [AsyncMock()]
            completion.choices[0].message.content = text
            return completion

        with fake("ai.generate.client.chat.completions.create") as create:
            create.side_effect = [reply("Sure! 80%"), reply('{"score": 80, "explanation": "Good."}')]
            self.assertEqual((await generate_job_match({}, "x"))["score"], 80)
            request = httpx.Request("POST", "https://api.groq.com")
            broken = groq.BadRequestError(
                "json_validate_failed", response=httpx.Response(400, request=request), body=None
            )
            create.side_effect = [broken, reply('{"score": 70, "explanation": "Fine."}')]
            self.assertEqual((await generate_job_match({}, "x"))["score"], 70)
            create.side_effect = [reply("no"), reply("no")]
            with self.assertRaises(ValueError):
                await generate_job_match({}, "x")
