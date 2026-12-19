"""Read-only: for the Won leads of one person, show which project each one is attached to and whether that project counts as finished.
   python manage.py check_won_projects            -> Huda's Won leads
   python manage.py check_won_projects --who riswan
Nothing is changed."""
from django.core.management.base import BaseCommand
from django.db.models import Q

from portal.models import Lead, ProjectWork
from portal.project_sync import _last10, _same


class Command(BaseCommand):
    help = "Show the project behind each Won lead of one person (read-only)."

    def add_arguments(self, p):
        p.add_argument("--who", default="huda")

    def handle(self, *a, **o):
        who = o["who"].lower()
        from django.contrib.auth import get_user_model
        users = [u for u in get_user_model().objects.all() if who in ((u.get_username() or "").lower(), (u.first_name or "").lower())]
        if not users:
            self.stdout.write("No login named %s." % who)
            return
        cond = Q()
        for f in ("entered_by", "assigned_to", "assigned_to2", "site_who", "quote_who", "call_who", "follow_who"):
            cond |= Q(**{f + "__in": users})
        leads = Lead.objects.filter(events__kind="won").filter(cond).distinct()
        works = list(ProjectWork.objects.all())
        self.stdout.write("%d Won lead(s) for %s\n" % (leads.count(), who))
        for l in leads:
            w = None
            if l.quotation_id:
                w = next((x for x in works if x.quotation_id == l.quotation_id), None)
            if w is None and _last10(l.phone):
                w = next((x for x in works if _last10(x.phone) == _last10(l.phone)), None)
            if w is None:
                w = next((x for x in works if _same(x.name, l.customer_name)), None)
            if w is None:
                self.stdout.write("[lead %s] %s | phone %s -> NO PROJECT" % (l.pk, l.customer_name, l.phone or "-"))
                continue
            self.stdout.write("[lead %s] %s | phone %s -> project [%s] %s | %s | project ID %s | booked %s | commission date %s | testing %s | meter fixed %s | sales person %s | created %s"
                              % (l.pk, l.customer_name, l.phone or "-", w.pk, w.name, "FINISHED" if w.commissioned else "LIVE", w.project_id or "-", w.booking_date or "-",
                                 w.commission_date or "-", "yes" if w.testing else "no", "yes" if w.meter_fix else "no", w.sales_person or "-",
                                 w.created_at.date() if getattr(w, "created_at", None) else "-"))
