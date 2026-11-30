"""Make two spellings of one person in the Quotation list ('Huda' and 'Hudha') into one.
It changes the "Quotation For" name on the old quotations.  Nothing else is touched (no prices, no PDFs, no leads).

    python manage.py merge_quotation_people Hudha Huda            <- list only: shows what would change
    python manage.py merge_quotation_people Hudha Huda --apply    <- do it

The FIRST name is the one to keep; every name after it is changed to it (capitals and extra spaces do not matter).
Also checks the people's saved 'name in Quotation For' (Profile.sales_name) so new quotations use the kept spelling."""
from django.core.management.base import BaseCommand

from quotations.models import Quotation


def key(v):
    return " ".join(str(v or "").split()).casefold()


class Command(BaseCommand):
    help = "Merge spellings of one person in the Quotation list."

    def add_arguments(self, parser):
        parser.add_argument("keep", help="the spelling to keep, e.g. Hudha")
        parser.add_argument("others", nargs="+", help="spellings to change into it, e.g. Huda")
        parser.add_argument("--apply", action="store_true", help="really change them (without this it only lists)")

    def handle(self, *args, **o):
        keep = " ".join(o["keep"].split())
        olds = {key(x) for x in o["others"]} - {key(keep)}
        rows = [q for q in Quotation.objects.all() if key(q.customer_name) in olds or (key(q.customer_name) == key(keep) and q.customer_name != keep)]
        self.stdout.write("Keep: %s" % keep)
        by = {}
        for q in rows:
            by[q.customer_name] = by.get(q.customer_name, 0) + 1
        for name, n in sorted(by.items()):
            self.stdout.write("  %-20s %d quotation(s) -> %s" % (repr(name), n, keep))
        profiles = []
        try:
            from portal.models import Profile
            profiles = [p for p in Profile.objects.all() if key(p.sales_name) in olds]
        except Exception:
            pass
        for p in profiles:
            self.stdout.write("  profile of %s: sales name %r -> %s" % (p.user, p.sales_name, keep))
        self.stdout.write("Total: %d quotation(s), %d profile(s)." % (len(rows), len(profiles)))
        if not o["apply"]:
            self.stdout.write("Nothing changed. Add --apply to do it.")
            return
        for q in rows:
            Quotation.objects.filter(pk=q.pk).update(customer_name=keep)
        for p in profiles:
            p.sales_name = keep
            p.save(update_fields=["sales_name"])
        self.stdout.write("Done.")
