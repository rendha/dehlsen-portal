"""Customers that are in master data (Project progress) but have no payment record in Accounts (Receivables).
   py manage.py fix_missing_accounts            -> only lists them
   py manage.py fix_missing_accounts --apply    -> links each to an existing payment record (same phone / same name), or makes one
A confirmed quotation gets its record through the normal sync (price included); a customer with no quotation gets a record with deal value 0,
shown in Receivables as 'no deal value' until the value is entered.  Money already received is never touched."""
from decimal import Decimal, InvalidOperation

from django.core.management.base import BaseCommand

from portal import payments
from portal.models import Collection, ProjectWork
from portal.project_sync import _compact, _last10, _same


def _kw(text):
    try:
        return Decimal(str(text).lower().replace("kw", "").replace("kwp", "").strip() or "0")
    except InvalidOperation:
        return Decimal("0")


class Command(BaseCommand):
    help = "Give every master-data customer a payment record in Accounts."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="really do it (default: only list)")
        parser.add_argument("--include-empty", action="store_true", help="also make deal-value-0 records for customers with no quotation and no payment data (default: skip them)")

    def handle(self, *args, **opts):
        from quotations.models import Quotation
        cols = list(Collection.objects.all())
        todo = [w for w in ProjectWork.objects.select_related("collection") if not w.collection_id]
        self.stdout.write("Customers in master data without an Accounts record: %d" % len(todo))
        linked = made = skipped = 0
        for w in todo:
            col = None
            if w.quotation_id:
                q = Quotation.objects.filter(pk=w.quotation_id).first()
                if q:
                    col = payments._find(q)
                    how = "quotation %s" % q.offer_no
                    if col is None and opts["apply"]:
                        col = payments.sync_quotation(q)
                    elif col is None:
                        how += " (will make the record with its price)"
                    if col is not None or not opts["apply"]:
                        self.stdout.write("   %-35s %s" % (w.name, how))
                        if col is not None and opts["apply"]:
                            made += 1
                            w.collection, w.project_id = col, col.project_id
                            w.save()
                        continue
            if col is None and _last10(w.phone):
                col = next((c for c in cols if _last10(c.phone) == _last10(w.phone)), None)
            if col is None:
                col = next((c for c in cols if _compact(c.customer) == _compact(w.name)), None)      # exactly the same name only
            if col is None:
                near = next((c for c in cols if _same(c.customer, w.name)), None)
                if near is not None:                       # a similar name may be another person: never linked automatically
                    self.stdout.write("   %-35s CHECK: looks like %s (%s) - not linked, may be a different person" % (w.name, near.project_id, near.customer))
            if col is not None:
                linked += 1
                self.stdout.write("   %-35s link to existing record %s (%s)" % (w.name, col.project_id, col.customer))
            elif not opts["include_empty"]:
                skipped += 1
                continue
            else:
                made += 1
                self.stdout.write("   %-35s NEW record, deal value 0" % w.name)
                if opts["apply"]:
                    col = Collection.objects.create(project_id="M-%s" % w.pk, customer=w.name[:150], sales_name=(w.sales_person or "")[:60], phone=(w.phone or "")[:30],
                                                    booking_date=w.booking_date, kw=_kw(w.kw), site_address=w.site_address or "", region=(w.location or "")[:60],
                                                    received=0, net_value=0)
                    cols.append(col)
            if opts["apply"] and col is not None:
                w.collection, w.project_id = col, col.project_id
                w.save()
        self.stdout.write("%s %d link(s), %d new record(s).  Left alone (no quotation, no payment data): %d - use --include-empty to give them empty records."
                          % ("Done:" if opts["apply"] else "Would do", linked, made, skipped))
