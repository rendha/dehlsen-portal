"""Find live projects that are really a customer who is already a FINISHED project (same phone or the same name), for example
a customer added to Accounts from a sheet that got a second project instead of joining the old one.
   py manage.py find_duplicate_projects                        -> only lists them, changes nothing
   py manage.py find_duplicate_projects --apply --ids 41,57    -> removes exactly those live projects (ids from the list)
   py manage.py find_duplicate_projects --search vasil         -> shows every project whose name has "vasil", to see the pair by eye
   py manage.py find_duplicate_projects --apply --ids 41 --into 12   -> removes live project 41 and keeps project 12 (when the two do not match by phone/name)
   py manage.py find_duplicate_projects --ids 41 --alone              -> shows the live project 41 that has NO finished twin in the project list (the customer is only in Accounts)
   py manage.py find_duplicate_projects --apply --ids 41 --alone      -> removes that live project only; the customer's Accounts record and payments stay
   py manage.py find_duplicate_projects --sheet                       -> lists every live project that came from the sales-sheet import (project ID starts with S-)
   --ids may hold several numbers: --apply --ids 41,52,60 --alone
When a live project is removed, its Accounts record (if any) is moved onto the finished project that has none, so the payment record is kept.
Photos, journey notes and ticks of the removed project go with it, so the list shows how many there are: only remove what you have checked."""
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from portal.models import Payment, ProjectEvent, ProjectWork
from portal.project_sync import _last10, _same


def _ticks(w):
    keys = [k for k, _l in ProjectWork.STAGES] + ["structure_mat", "meter_mat", "panel_mount", "earthing", "bos_fit", "inverter_fit"]
    return sum(1 for k in keys if getattr(w, k, False))


def _related(w):
    out = {}
    for rel in w._meta.related_objects:
        try:
            n = rel.related_model.objects.filter(**{rel.field.name: w}).count()
        except Exception:
            n = 0
        if n:
            out[rel.related_model.__name__] = n
    return out


def _twin(w, finished):
    for x in finished:
        if x.pk == w.pk:
            continue
        if _last10(w.phone) and _last10(w.phone) == _last10(x.phone):
            return x, "same phone"
        if _same(w.name, x.name) or (w.collection_id and x.collection_id and _same(w.collection.customer, x.collection.customer)):
            return x, "same name"
    return None, ""


class Command(BaseCommand):
    help = "List (and, with --ids --apply, remove) live projects that duplicate a finished one."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--ids", default="", help="comma separated ids of the live projects to remove")
        parser.add_argument("--sheet", action="store_true", help="list the live projects added by the sales-sheet import (project ID S-...)")
        parser.add_argument("--search", default="", help="list every project whose name contains this text")
        parser.add_argument("--alone", action="store_true", help="with --ids: remove a live project that has no finished twin; its Accounts record is kept")
        parser.add_argument("--into", type=int, default=0, help="with one --ids: the project to keep (its id), when the pair is not found automatically")

    def _line(self, w):
        rel = _related(w)
        return "[%d] %s | %s | project %s | account %s | phone %s | booked %s | commissioned %s | created %s | %d ticks | related: %s" % (
            w.pk, "FINISHED" if w.commissioned else "LIVE    ", w.name, w.project_id or "-", w.collection.project_id if w.collection_id else "none", w.phone or "-",
            w.booking_date or "-", w.commission_date or "-", w.created_at.date() if w.created_at else "-", _ticks(w), ", ".join("%s %d" % kv for kv in rel.items()) or "nothing")

    def handle(self, *a, **o):
        if o["search"]:
            hits = ProjectWork.objects.select_related("collection").filter(name__icontains=o["search"]).order_by("name", "pk")
            self.stdout.write("%d project(s) with %r in the name:" % (hits.count(), o["search"]))
            for w in hits:
                self.stdout.write("   " + self._line(w))
            return
        if o["sheet"]:
            hits = [w for w in ProjectWork.objects.select_related("collection").filter(project_id__startswith="S-").order_by("name") if not w.commissioned]
            self.stdout.write("%d live project(s) added from the sales sheets:" % len(hits))
            for w in hits:
                self.stdout.write("   " + self._line(w))
            self.stdout.write("Any with 0 ticks and nothing related is safe to remove: --apply --ids <numbers> --alone  (the Accounts record stays).")
            return
        if o["alone"]:
            ids = [int(i) for i in o["ids"].replace(" ", "").split(",") if i.strip().isdigit()]
            if not ids:
                raise CommandError("Give --ids with the number of the live project.")
            for i in ids:
                w = ProjectWork.objects.select_related("collection").filter(pk=i).first()
                if w is None:
                    raise CommandError("No project with id %d." % i)
                if w.commissioned:
                    raise CommandError("[%d] %s is a finished project: not removing it." % (i, w.name))
                self.stdout.write(("REMOVE " if o["apply"] else "WOULD REMOVE ") + self._line(w))
                if w.collection_id:
                    self.stdout.write("       Accounts record %s (%s) stays, with its %d payment(s)." % (
                        w.collection.project_id, w.collection.customer, Payment.objects.filter(collection=w.collection).count()))
                if o["apply"]:
                    w.delete()
                    self.stdout.write("[%d] Removed the live project. The Accounts record was not touched." % i)
            if not o["apply"]:
                self.stdout.write("Dry run: nothing changed. Add --apply to remove.")
            return
        works = list(ProjectWork.objects.select_related("collection"))
        finished = [w for w in works if w.commissioned]
        live = [w for w in works if not w.commissioned]
        found = []
        for w in live:
            x, why = _twin(w, finished)
            if x is not None:
                found.append((w, x, why))
        self.stdout.write("Live projects: %d, finished projects: %d. Live ones that look like a finished customer: %d" % (len(live), len(finished), len(found)))
        for w, x, why in found:
            rel = _related(w)
            self.stdout.write("\n[%d] LIVE   %s | project %s | account %s | booked %s | created %s | %d ticks | related: %s" % (
                w.pk, w.name, w.project_id or "-", w.collection.project_id if w.collection_id else "none", w.booking_date or "-",
                w.created_at.date() if w.created_at else "-", _ticks(w), ", ".join("%s %d" % kv for kv in rel.items()) or "nothing"))
            self.stdout.write("     FINISHED %s | project %s | account %s | commissioned %s   (%s)" % (
                x.name, x.project_id or "-", x.collection.project_id if x.collection_id else "none", x.commission_date or "-", why))
        if not o["apply"]:
            self.stdout.write("\nDry run: nothing changed. To remove some, run with  --apply --ids %s" % (",".join(str(w.pk) for w, _x, _y in found[:3]) or "<ids>"))
            return
        ids = {int(i) for i in o["ids"].replace(" ", "").split(",") if i.strip().isdigit()}
        if not ids:
            raise CommandError("Give --ids with the numbers shown in [ ] above.")
        by_id = {w.pk: (w, x, why) for w, x, why in found}
        if o["into"]:
            if len(ids) != 1:
                raise CommandError("--into works with exactly one id in --ids.")
            wid = next(iter(ids))
            w = ProjectWork.objects.select_related("collection").filter(pk=wid).first()
            x = ProjectWork.objects.select_related("collection").filter(pk=o["into"]).first()
            if w is None or x is None or w.pk == x.pk:
                raise CommandError("Check the two ids: the project to remove (--ids) and the one to keep (--into) must both exist and differ.")
            by_id = {wid: (w, x, "chosen by you")}
            self.stdout.write("REMOVE " + self._line(w))
            self.stdout.write("KEEP   " + self._line(x))
        bad = ids - set(by_id)
        if bad:
            raise CommandError("These ids are not live duplicates of a finished project: %s" % sorted(bad))
        with transaction.atomic():
            for i in sorted(ids):
                w, x, why = by_id[i]
                col = w.collection
                if col is not None and x.collection_id is None:
                    from portal.models import Collection
                    keep_id = (x.project_id or "").strip()
                    w.collection = None
                    w.save(update_fields=["collection"])
                    if keep_id and keep_id != col.project_id and not Collection.objects.filter(project_id=keep_id).exists():
                        old_id = col.project_id                       # the real project keeps its own number; the Accounts record takes it
                        col.project_id = keep_id
                        col.save(update_fields=["project_id"])
                        x.collection = col
                        x.save(update_fields=["collection"])
                        self.stdout.write("[%d] Accounts record %s moved to %s and renamed to its project number %s" % (i, old_id, x.name, keep_id))
                    else:
                        x.collection, x.project_id = col, col.project_id
                        x.save(update_fields=["collection", "project_id"])
                        self.stdout.write("[%d] Accounts record %s moved to the finished project %s" % (i, col.project_id, x.name))
                elif col is not None and col.pk != x.collection_id:
                    self.stdout.write("[%d] NOTE: %s has Accounts record %s and the finished project already has %s. Compare them; if %s is the mistaken one use remove_sheet_duplicate." % (
                        i, w.name, col.project_id, x.collection.project_id, col.project_id))
                    w.collection = None
                    w.save(update_fields=["collection"])
                w.delete()
                self.stdout.write("[%d] Removed the live project %s. The finished project %s was not changed (except the account link above)." % (i, w.name, x.name))
