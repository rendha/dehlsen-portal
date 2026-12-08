"""Mark customers as finished work (every stage ticked, so they leave Live and show under Finished).
   py manage.py mark_finished              -> only shows what it would do
   py manage.py mark_finished --apply      -> does it
The names are in the list below.  No commissioning date is invented: put the real one on the customer's page if you know it."""
from django.core.management.base import BaseCommand

from portal.models import ProjectEvent, ProjectWork

# (project id, name) - both must match, so a different customer with the same name is never touched
FINISHED = [("DH26-27/040", "PARAMESWARAN PILLAI"), ("DH25-26/108", "VASU A")]


class Command(BaseCommand):
    help = "Mark the listed customers as finished work."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="really do it (default: only list)")

    def handle(self, *args, **opts):
        keys = [k for k, _l in ProjectWork.STAGES]
        for pid, name in FINISHED:
            works = [w for w in ProjectWork.objects.filter(project_id=pid) if w.name.strip().upper() == name]
            if len(works) != 1:
                self.stdout.write("  ?  %s (%s): %d match(es) - skipped, please check" % (name, pid, len(works)))
                continue
            w = works[0]
            todo = [k for k in keys if not getattr(w, k)]
            self.stdout.write("  %s  %s (%s): finished now=%s, stages not ticked: %s" % ("~" if todo or not w.commissioned else "=", name, pid, w.commissioned,
                                                                                      ", ".join(todo) or "none"))
            if opts["apply"] and (todo or not w.commissioned):
                for k in keys:
                    setattr(w, k, True)
                w.save()
                ProjectEvent.objects.create(work=w, text="Marked as finished work (confirmed)")
        self.stdout.write("Done." if opts["apply"] else "Nothing saved - run again with --apply.")
