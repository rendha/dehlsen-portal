"""Catch up the leads that were marked Won before master data / Riswan's alert worked for leads without a quotation.
   py manage.py fix_won_leads            -> only lists what it would do
   py manage.py fix_won_leads --apply    -> adds the missing master-data rows and gives Riswan a task for Won leads without a site visit"""
from types import SimpleNamespace

from django.core.management.base import BaseCommand

from portal import views
from portal.models import Lead, ProjectWork
from portal.project_sync import _last10, _same


class Command(BaseCommand):
    help = "Add Won leads (that have no quotation) to master data and tell Riswan about the ones without a site visit."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="really do it (default: only list)")

    def handle(self, *args, **opts):
        works = list(ProjectWork.objects.all())
        riswan = views._riswan_users()
        self.stdout.write("Riswan's login: %s" % (", ".join(u.username for u in riswan) or "NOT FOUND"))
        n_master = n_riswan = n_won = 0
        for lead in Lead.objects.prefetch_related("events").select_related("entered_by"):
            if not any(e.kind == "won" for e in lead.events.all()):
                continue
            n_won += 1
            self.stdout.write("Won lead: %s (%s)  quotation=%s  site visit done=%s  master row=%s" % (
                lead.customer_name, lead.phone, lead.quotation_id or "none", views._visit_done(lead),
                any((_last10(lead.phone) and _last10(w.phone) == _last10(lead.phone)) or _same(w.name, lead.customer_name) for w in works)))
            actor = SimpleNamespace(user=lead.entered_by)
            has_row = any((_last10(lead.phone) and _last10(w.phone) == _last10(lead.phone)) or _same(w.name, lead.customer_name) for w in works)
            if lead.quotation_id is None and not has_row:
                n_master += 1
                self.stdout.write("   master data  <-  %s (%s)" % (lead.customer_name, lead.phone))
                if opts["apply"]:
                    views._won_to_master(lead)
            if not views._visit_done(lead):
                n_riswan += 1
                self.stdout.write("   Riswan task  <-  %s: won, site visit not done" % lead.customer_name)
                if opts["apply"]:
                    views._tell_riswan(actor, lead)
        self.stdout.write("Won leads found: %d" % n_won)
        self.stdout.write("%s %d master-data row(s), %d Riswan task(s)." % ("Done:" if opts["apply"] else "Would add", n_master, n_riswan))
