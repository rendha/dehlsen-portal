"""
python manage.py set_hoymiles_rates --dry-run     show what would change, save nothing
python manage.py set_hoymiles_rates               add / update the Hoymiles HM-1000 kits in Admin > Products (category Inverter)

Each kit is ONE inverter product with the kit price (GST and freight are extra, as in the price list), so choosing it prices the whole kit once.
Safe to run again: a second run finds everything unchanged.  To change a price later, edit the table and run it again, or edit it in Admin.
"""
from decimal import Decimal

from django.core.management.base import BaseCommand

from quotations.models import Product

# (kW, phase, price Rs)
KITS = [
    (1, "Single Phase", 10499), (2, "Single Phase", 18500), (3, "Single Phase", 25500), (4, "Single Phase", 32500),
    (5, "Single Phase", 39500), (6, "Single Phase", 46500),
    (3, "Three Phase", 27000), (4, "Three Phase", 34000), (5, "Three Phase", 41000), (6, "Three Phase", 48000),
    (7, "Three Phase", 55000), (8, "Three Phase", 62000), (9, "Three Phase", 69000), (10, "Three Phase", 76000),
]


def name_of(kw, phase):
    return "HOYMILES HM-1000 KIT %d KW %s" % (kw, phase.upper())


def includes(kw, phase):
    connectors = 1 if phase == "Single Phase" else 3
    return ("HM-1000 microinverter x %d unit%s + DTU x 1 unit + Female Connector x %d unit%s + Sealing Cap x %d unit%s"
            % (kw, "" if kw == 1 else "s", connectors, "" if connectors == 1 else "s", connectors, "" if connectors == 1 else "s"))


class Command(BaseCommand):
    help = "Add / update the Hoymiles HM-1000 microinverter kit rates."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Show what would change and save nothing.")

    def handle(self, *args, **options):
        dry = options["dry_run"]
        counts = {"updated": 0, "created": 0, "unchanged": 0}
        for kw, phase, price in KITS:
            name, rate = name_of(kw, phase), Decimal(price)
            product = Product.objects.filter(category="inverter", name__iexact=name).first()
            if product is None:
                if not dry:
                    Product.objects.create(name=name, category="inverter", make="Hoymiles", specification=includes(kw, phase), unit="Nos", rate=rate,
                                           inverter_capacity=Decimal(kw), is_active=True)
                counts["created"] += 1
                self.stdout.write("  + %-42s new, Rs %s" % (name, price))
            elif product.rate != rate or not product.is_active or product.inverter_capacity != Decimal(kw):
                self.stdout.write("  ~ %-42s Rs %s -> Rs %s" % (name, product.rate.normalize(), price))
                if not dry:
                    product.rate, product.is_active, product.inverter_capacity = rate, True, Decimal(kw)
                    product.save()
                counts["updated"] += 1
            else:
                counts["unchanged"] += 1
        self.stdout.write("")
        self.stdout.write("Hoymiles kits: %(updated)d updated, %(created)d added, %(unchanged)d already correct" % counts)
        self.stdout.write("DRY RUN - nothing was saved. Run again without --dry-run to save." if dry else "Done. Open Admin > Products to see the kits.")
