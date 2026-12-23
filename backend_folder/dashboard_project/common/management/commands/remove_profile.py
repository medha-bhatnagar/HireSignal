from django.core.management.base import BaseCommand
from django.db import transaction

from common.models import RemovedProfile, SearchHistory
from developers.models import Profile
from jobs.models import JobMatchResult


class Command(BaseCommand):
    help = "Delete everything saved about a GitHub profile and stop analyzing it."

    def add_arguments(self, parser):
        parser.add_argument("username")

    @transaction.atomic
    def handle(self, username, **options):
        username = username.strip().lower()
        RemovedProfile.objects.get_or_create(username=username)
        SearchHistory.objects.filter(target_username__iexact=username).delete()
        JobMatchResult.objects.filter(target_username__iexact=username).delete()
        Profile.objects.filter(username__iexact=username).delete()
        # A match can stay in the 24-hour cache, but the views check
        # RemovedProfile first, so nobody can reach it.
        self.stdout.write(f"Removed {username}. HireSignal won't analyze this profile again.")
