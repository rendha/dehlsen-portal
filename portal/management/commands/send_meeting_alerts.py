"""py manage.py send_meeting_alerts  -  phone alert about an hour before each meeting that has a time.
Run it every 15 minutes (Render: a Cron Job with the schedule  */15 * * * * ).  --dry-run shows what it would send and sends nothing."""
from django.core.management.base import BaseCommand

from portal import morning_alerts


class Command(BaseCommand):
    help = "Phone alert about an hour before a meeting."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, **options):
        sent = morning_alerts.hour_before(options["dry_run"], self.stdout.write)
        self.stdout.write("%d alert(s)%s." % (len(sent), " (dry run, nothing sent)" if options["dry_run"] else ""))
