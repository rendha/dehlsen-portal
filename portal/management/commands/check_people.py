"""List every spelling of a person's name used in the portal, so two spellings of one person (Huda / Hudha) can be found.  Changes nothing.

    python manage.py check_people
"""
from collections import Counter

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand


def key(v):
    return " ".join(str(v or "").split()).casefold()


class Command(BaseCommand):
    help = "List the spellings of people's names (read only)."

    def handle(self, *args, **o):
        from portal.models import Collection, Profile, ProjectWork
        from quotations.models import Quotation
        sources = {
            "Quotation For (quotations)": Counter(Quotation.objects.values_list("customer_name", flat=True)),
            "Sales person (payments sheet)": Counter(Collection.objects.values_list("sales_name", flat=True)),
            "Sales person (projects)": Counter(ProjectWork.objects.values_list("sales_person", flat=True)),
            "Name in Quotation For (profiles)": Counter(Profile.objects.values_list("sales_name", flat=True)),
        }
        for title, c in sources.items():
            self.stdout.write("\n%s" % title)
            for name, n in sorted(c.items(), key=lambda x: (key(x[0]), -x[1])):
                if name:
                    self.stdout.write("  %-26s %d" % (repr(name), n))
        self.stdout.write("\nLogin accounts (leads and tasks follow these)")
        for u in get_user_model().objects.filter(is_active=True).order_by("first_name", "username"):
            self.stdout.write("  %-14s %s" % (u.username, (u.first_name + " " + u.last_name).strip()))
