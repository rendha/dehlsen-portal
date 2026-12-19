"""Read-only: every project update saved in the last N hours, in Indian time, oldest first.
   python manage.py recent_updates --hours 12
   python manage.py recent_updates --hours 12 --name shakeeb"""
import datetime
from zoneinfo import ZoneInfo

from django.core.management.base import BaseCommand
from django.utils import timezone

from portal.models import ProjectEvent

IST = ZoneInfo("Asia/Kolkata")


class Command(BaseCommand):
    help = "List project updates of the last hours, in Indian time (changes nothing)."

    def add_arguments(self, p):
        p.add_argument("--hours", type=int, default=12)
        p.add_argument("--name", default="")

    def handle(self, *a, **o):
        since = timezone.now() - datetime.timedelta(hours=o["hours"])
        qs = ProjectEvent.objects.filter(created_at__gte=since).select_related("work", "by").order_by("created_at")
        if o["name"]:
            qs = qs.filter(work__name__icontains=o["name"])
        n = 0
        for e in qs:
            n += 1
            who = (e.by.first_name or e.by.get_username()) if e.by_id else "(automatic)"
            self.stdout.write("%s  pk %-4s %-28s %s  (%s)" % (e.created_at.astimezone(IST).strftime("%d %b %H:%M"), e.work_id, e.work.name[:28], e.text, who))
        self.stdout.write("\n%d update(s) in the last %d hour(s), times in Indian time." % (n, o["hours"]))
