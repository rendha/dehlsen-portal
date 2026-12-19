"""Remove a customer that add_sheet_customers added by mistake because the same customer already existed under another spelling.
   py manage.py remove_sheet_duplicate --drop S-IMDADSHA --keep "IMDADULLAH SHAH"            -> only shows both records side by side
   py manage.py remove_sheet_duplicate --drop S-IMDADSHA --keep "IMDADULLAH SHAH" --apply    -> removes the mistaken one
Only a record whose project ID starts with S- and whose only payments came from the sheet can be removed. The record you keep is never changed."""
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from portal.models import Collection, Payment, ProjectWork
from portal.project_sync import _compact


class Command(BaseCommand):
    help = "Remove one wrongly added sheet customer (dry run unless --apply)."

    def add_arguments(self, parser):
        parser.add_argument("--drop", required=True, help="project ID of the mistaken record, e.g. S-IMDADSHA")
        parser.add_argument("--keep", required=True, help="the real customer to keep: its project ID (e.g. DH-OLD/273) or its exact name in Accounts")
        parser.add_argument("--apply", action="store_true")

    def handle(self, *a, **o):
        drop_pid = o["drop"]
        if not drop_pid.startswith("S-"):
            raise CommandError("Only records added from the sheets (project ID starting S-) can be removed.")
        bad = Collection.objects.filter(project_id=drop_pid).first()
        if bad is None:
            raise CommandError("No Accounts record with project ID %s." % drop_pid)
        key = _compact(o["keep"])
        keep = list(Collection.objects.filter(project_id=o["keep"].strip()))          # a project ID is exact
        if not keep:
            keep = [c for c in Collection.objects.all() if _compact(c.customer) == key]
        if len(keep) != 1:
            raise CommandError("Found %d Accounts records named %s (need exactly 1)." % (len(keep), o["keep"]))
        keep = keep[0]
        pays = list(Payment.objects.filter(collection=bad))
        other = [p for p in pays if not p.from_sheet]
        works = list(ProjectWork.objects.filter(collection=bad))
        for label, c in (("MISTAKEN", bad), ("KEEP    ", keep)):
            self.stdout.write("%s  %s | %s | quote %s | received %s | payments %d" % (
                label, c.project_id, c.customer, c.net_value, c.received, Payment.objects.filter(collection=c).count()))
        self.stdout.write("Master data rows attached to the mistaken record: %s" % (", ".join(w.name for w in works) or "none"))
        if other:
            raise CommandError("The mistaken record has %d payment(s) that were not from the sheet - not removing it." % len(other))
        if not o["apply"]:
            self.stdout.write("Dry run. Would delete the MISTAKEN Accounts record, its %d sheet payment(s) and %d master row(s)." % (len(pays), len(works)))
            return
        with transaction.atomic():
            Payment.objects.filter(collection=bad).delete()
            ProjectWork.objects.filter(collection=bad).delete()
            bad.delete()
        self.stdout.write("Removed %s. %s was not changed." % (drop_pid, keep.customer))
