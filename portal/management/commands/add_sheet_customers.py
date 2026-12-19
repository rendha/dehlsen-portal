"""The 16 customers on the sales sheets of IMRAN and RIJUL (photo of 9 Dec).  Each one is looked up in Accounts (Receivables) and in
master data (Project progress) by name; whatever is missing is added, and nothing that already exists is changed.
   py manage.py add_sheet_customers            -> only lists what it found and what it would add
   py manage.py add_sheet_customers --apply    -> adds the missing records
A name that is only SIMILAR to an existing one (not the same) is never linked or added: it is shown as CHECK so you can decide.
By default it adds only the ACCOUNTS record (money received / due).  It makes a live project in master data only with --with-projects:
these are mostly old or finished customers and must not appear as new live projects."""
import datetime
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction

from portal.models import Collection, Payment, ProjectWork
from portal.project_sync import _compact, _same

D = datetime.date
# (sales person, customer, kW, quotation amount, amount received, date on the sheet or None)
SHEET = [
    ("Imran", "Jayakrishnan", "10", 652980, 576000, None),
    ("Imran", "Vasil", "5", 310000, 200000, None),
    ("Imran", "Kuthiravattam Majid", "4.8", 260000, 150000, None),
    ("Imran", "Abdul Rahiman Haris", "5", 350000, 277350, None),
    ("Imran", "MOIEEN TOWER", "30", 1034550, 500000, None),
    ("Imran", "Sayid Shameem", "", 0, 25000, None),
    ("Imran", "AUDITORIYAM", "25", 906592, 450000, None),
    ("Rijul", "ASHRAF NALLALAM", "10", 642000, 480000, None),
    ("Rijul", "MADEENA MASJID", "30", 1651360, 1386000, None),
    ("Rijul", "ANUMAYA", "3", 200000, 40000, D(2025, 2, 10)),
    ("Rijul", "IMDADSHA", "15", 650800, 425000, D(2025, 9, 26)),
    ("Rijul", "CAMS", "20", 961587, 850000, D(2025, 12, 20)),
    ("Rijul", "Velayudhan Kutty", "5", 328000, 164000, D(2025, 12, 31)),
    ("Rijul", "ANANDHAN THRISSUR", "3", 205000, 188800, D(2026, 3, 2)),
    ("Rijul", "JOBBY", "5", 274000, 160000, D(2026, 3, 2)),
    ("Rijul", "PENTIUM CONSTRUCTION", "3", 180000, 90000, None),
    ("Rijul", "SUNNY", "7", 444000, 400000, D(2026, 4, 13)),
]


# the sheet spells these differently from the portal; they are the same customers (confirmed by the owner), so the portal's spelling is kept
ALIASES = {_compact("Kuthiravattam Majid"): "KUTHIRAVATTOM MASJID (MAYIN ALI)", _compact("MOIEEN TOWER"): "MOIDEEN TOWER", _compact("Sayid Shameem"): "SAYED SHAMEEM",
           _compact("IMDADSHA"): "IMDADULLAH SHAH"}


def _money(n):
    return "{:,}".format(int(n))


class Command(BaseCommand):
    help = "Add the customers of the IMRAN / RIJUL sheets that are missing in Accounts or in master data."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="really add them (default: only list)")
        parser.add_argument("--with-projects", action="store_true", help="also add a live project in master data (not wanted for finished customers)")

    def handle(self, *args, **opts):
        apply_ = opts["apply"]
        wp = opts["with_projects"]
        cols = list(Collection.objects.all())
        works = list(ProjectWork.objects.all())
        new_col = new_work = linked = skipped = 0
        for sales, name, kw, quote, got, date in SHEET:
            key = _compact(name)
            look = _compact(ALIASES.get(key, name))
            col = next((c for c in cols if _compact(c.customer) == look), None)
            work = next((w for w in works if _compact(w.name) == look), None)
            if work is None and col is not None:
                work = next((w for w in works if w.collection_id == col.pk), None)
            if col is None and work is not None and work.collection_id:
                col = next((c for c in cols if c.pk == work.collection_id), None)
            near_c = None if col else next((c for c in cols if _same(c.customer, name)), None)
            near_w = None if work else next((w for w in works if _same(w.name, name)), None)
            if work is not None:
                name = work.name                           # keep the spelling the portal already has
            elif col is not None:
                name = col.customer
            head = "%-22s %-7s Rs %9s of %9s" % (name, sales, _money(got), _money(quote))
            if near_c is not None or near_w is not None:
                skipped += 1
                self.stdout.write("%s  CHECK: looks like %s - not added" % (head, " / ".join(x for x in (
                    near_c and "Accounts %s (%s)" % (near_c.customer, near_c.project_id), near_w and "Master %s" % near_w.name) if x)))
                continue
            todo = []
            if col is None:
                todo.append("add to Accounts")
                new_col += 1
            if work is None:
                if wp:
                    todo.append("add to master data")
                    new_work += 1
            elif col is not None and not work.collection_id:
                todo.append("link master to Accounts")
                linked += 1
            if col is not None and (col.received != Decimal(got) or col.net_value != Decimal(quote)):
                todo.append("(exists: Accounts has received %s of %s - left as it is)" % (_money(col.received), _money(col.net_value)))
            if not [t for t in todo if not t.startswith("(")]:
                self.stdout.write("%s  already in both  %s" % (head, " ".join(todo)))
                continue
            self.stdout.write("%s  %s" % (head, ", ".join(todo)))
            if not apply_:
                continue
            with transaction.atomic():
                if col is None:
                    pid, n = "S-%s" % key[:24].upper(), 1
                    while Collection.objects.filter(project_id=pid).exists():
                        n += 1
                        pid = "S-%s-%d" % (key[:20].upper(), n)
                    col = Collection.objects.create(project_id=pid, customer=name[:150], sales_name=sales, kw=Decimal(kw or "0"), booking_date=date,
                                                    deal_value=quote, net_value=quote, received=got, remarks="Added from the sales sheet of %s" % sales)
                    if got:
                        Payment.objects.create(collection=col, amount=got, date=date, stage="other", from_sheet=True, confirmed=True,
                                               note="Total received as per the sales sheet")
                    cols.append(col)
                if work is None and wp:
                    work = ProjectWork.objects.create(name=name[:200], name_key=key, project_id=col.project_id, collection=col, kw=kw,
                                                      sales_person=sales, booking_date=date)
                    works.append(work)
                elif work is not None and not work.collection_id:
                    work.collection, work.project_id = col, col.project_id
                    work.save()
        self.stdout.write("%s %d new Accounts record(s), %d new master-data customer(s), %d link(s).  Not touched (similar name, please check): %d"
                          % ("Done:" if apply_ else "Would add", new_col, new_work, linked, skipped))
