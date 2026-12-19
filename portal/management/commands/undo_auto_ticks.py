"""The portal used to tick BOS / Inverter / Panel by itself when the store had issued the material.  Issued is not dispatched, so those ticks are wrong.
   python manage.py undo_auto_ticks            -> only lists what it would un-tick (changes nothing)
   python manage.py undo_auto_ticks --apply    -> un-ticks them (take a database backup first)
A tick is left alone when a person ticked or set that block themselves after the automatic one (a later update that says ticked or 100%)."""
from django.core.management.base import BaseCommand
from django.db import transaction

from portal.models import ProjectEvent, ProjectWork

KEYS = {"Store issued BOS items": ("bos", "bos", "BOS"), "Store issued Inverter": ("inverter_done", "inverter", "Inverter"),
        "Store issued Panels": ("panel_done", "panel", "Panels")}


class Command(BaseCommand):
    help = "Un-tick BOS / Inverter / Panel that were ticked automatically from store issues."

    def add_arguments(self, p):
        p.add_argument("--apply", action="store_true")

    def handle(self, *a, **o):
        events = ProjectEvent.objects.filter(by__isnull=True, text__startswith="Store issued").select_related("work").order_by("created_at")
        todo = {}
        for e in events:
            hit = next((v for k, v in KEYS.items() if e.text.startswith(k)), None)
            if not hit:
                continue
            key, word, label = hit
            w = e.work
            if not getattr(w, key):
                continue
            later = ProjectEvent.objects.filter(work=w, by__isnull=False, created_at__gt=e.created_at)
            confirmed = [x for x in later if word in x.text.lower() and ("ticked" in x.text.lower() and "un-ticked" not in x.text.lower() or "100%" in x.text)]
            if confirmed:
                continue
            todo.setdefault(w.pk, (w, []))[1].append((key, label))
        if not todo:
            self.stdout.write("Nothing to undo: no automatic store tick is still standing.")
            return
        for w, items in todo.values():
            self.stdout.write("[%s] %s | %s | un-tick: %s" % (w.pk, w.name, w.project_id or "-", ", ".join(l for _k, l in items)))
        if not o["apply"]:
            self.stdout.write("\n%d project(s). Dry run: nothing changed. Add --apply to un-tick them." % len(todo))
            return
        with transaction.atomic():
            for w, items in todo.values():
                for key, label in items:
                    setattr(w, key, False)
                w.save(update_fields=[k for k, _l in items])
                ProjectEvent.objects.create(work=w, by=None, text="Un-ticked %s: the store issuing material is not dispatch" % ", ".join(l for _k, l in items))
        self.stdout.write("\nUn-ticked on %d project(s)." % len(todo))
