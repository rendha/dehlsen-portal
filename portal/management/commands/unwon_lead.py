"""Take back a lead that was marked Won by mistake.
   python manage.py unwon_lead sameer             -> only LISTS the Won leads whose name contains "sameer" (or the lead number/id) and what would be undone
   python manage.py unwon_lead sameer --apply     -> removes the Won mark, the Won amount and Riswan's "won, visit not done" task; the lead is open again
   python manage.py unwon_lead sameer --apply --delete-project
                                                  -> also deletes the master-data row that Won made from the lead (only if it has no quotation, no payments
                                                     row and nothing ticked yet)
Take a fresh Render export before --apply."""
from django.core.management.base import BaseCommand

from portal import views
from portal.models import Lead, LeadEvent, ProjectWork, Task
from portal.project_sync import _last10, _same

STAGES = ["site_estimation", "design", "bos", "inverter_done", "panel_done", "electrical", "structure", "inv_program", "testing", "meter_fix",
          "structure_mat", "meter_mat", "panel_mount", "earthing", "handover"]


class Command(BaseCommand):
    help = "Undo a Won mark that was clicked by mistake."

    def add_arguments(self, parser):
        parser.add_argument("query", help="part of the customer's name, the lead number (e.g. L26-27/0012) or the lead id")
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--delete-project", action="store_true")

    def handle(self, *args, **opts):
        q = opts["query"].strip()
        leads = [l for l in Lead.objects.prefetch_related("events__by").select_related("entered_by", "assigned_to")
                 if any(e.kind == "won" for e in l.events.all())
                 and (q.lower() in l.customer_name.lower() or q.lower() == (l.lead_no or "").lower() or q == str(l.pk))]
        if not leads:
            self.stdout.write("No Won lead matches '%s'." % q)
            return
        works = list(ProjectWork.objects.all())
        for l in leads:
            won = [e for e in l.events.all() if e.kind == "won"]
            who = ", ".join("%s on %s" % ((e.by.get_username() if e.by else "?"), e.created_at.strftime("%d %b %H:%M")) for e in won)
            row = next((w for w in works if (_last10(l.phone) and _last10(w.phone) == _last10(l.phone)) or _same(w.name, l.customer_name)), None)
            tasks = list(Task.objects.filter(details__contains="[lead:%d:won]" % l.pk))
            self.stdout.write("Lead #%d  %s (%s)  %s" % (l.pk, l.customer_name, l.phone, l.lead_no))
            self.stdout.write("   marked Won by: %s" % who)
            self.stdout.write("   won amount: %s   quotation id: %s" % (l.won_amount, l.quotation_id or "none"))
            self.stdout.write("   Riswan / won tasks: %d" % len(tasks))
            safe = False
            if row:
                ticked = [f for f in STAGES if getattr(row, f, False)]
                safe = not row.quotation_id and not row.collection_id and not ticked
                self.stdout.write("   master-data row: #%d %s  (quotation=%s, payments row=%s, ticked steps=%d)  -> %s" % (
                    row.pk, row.name, row.quotation_id or "none", row.collection_id or "none", len(ticked), "can be deleted" if safe else "has real data, will be KEPT"))
            else:
                self.stdout.write("   master-data row: none")
            if l.quotation_id:
                self.stdout.write("   NOTE: this lead has a quotation; Won may have marked it as a confirmed customer. That is NOT reversed here - tell me if it must be.")
            if not opts["apply"]:
                continue
            LeadEvent.objects.filter(lead=l, kind="won").delete()
            l.won_amount = None
            l.save(update_fields=["won_amount"])
            for t in tasks:
                t.delete()
            LeadEvent.objects.create(lead=l, by=None, kind="note", text="the Won mark was removed (it was marked by mistake)")
            fresh = Lead.objects.prefetch_related("events").get(pk=l.pk)
            fresh.next_step = views._auto_next(fresh)
            fresh.save(update_fields=["next_step"])
            if opts["delete_project"] and row is not None and safe:
                row.delete()
                self.stdout.write("   master-data row deleted")
            self.stdout.write("   DONE: the lead is open again.")
        if not opts["apply"]:
            self.stdout.write("\nNothing changed. Add --apply to undo (and --delete-project to also remove the master-data row).")
