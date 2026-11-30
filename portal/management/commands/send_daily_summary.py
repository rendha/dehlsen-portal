"""Push the daily summary to the directors.  Run it by hand to test:  python manage.py send_daily_summary
For 8 am every day use a scheduler that opens  https://<your site>/summary/send/?token=<SUMMARY_TOKEN>  (see the instructions given with this feature)."""
from django.core.management.base import BaseCommand

from portal import ai_summary


class Command(BaseCommand):
    help = "Send the daily summary notification to every director."

    def handle(self, *args, **opts):
        self.stdout.write("Notified %d director(s)." % ai_summary.send_to_directors())
