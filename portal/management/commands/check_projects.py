"""Read-only: which project did an update really go to?  Shows the matching projects, projects that share one record (same Accounts record,
phone or quotation), and the latest updates with the project each was saved on.   py manage.py check_projects --name raysudheen"""
import re
from collections import defaultdict

from django.core.management.base import BaseCommand

from portal.models import ProjectEvent, ProjectWork
from portal.project_sync import _compact, _last10


class Command(BaseCommand):
    help = "Find out which project an update went to, and list projects that share a record (changes nothing)."

    def add_arguments(self, parser):
        parser.add_argument("--name", default="", help="part of a customer's name, for example raysudheen")
        parser.add_argument("--days", type=int, default=0, help="list EVERY project saved in the last N days, and flag the ones saved without a log line")
        parser.add_argument("--events", type=int, default=15, help="how many of the latest updates to show")

    def handle(self, *args, **o):
        key = _compact(o["name"])
        words = [x for x in re.split(r"\W+", o["name"].lower()) if len(x) >= 4]
        works = list(ProjectWork.objects.select_related("collection", "updated_by").order_by("-updated_at"))
        if key:
            self.stdout.write("== Projects matching %r ==" % o["name"])
            for w in works:
                if key in _compact(w.name) or any(x in _compact(w.name) for x in words) or (w.collection_id and key in _compact(w.collection.customer)):
                    ticks = ",".join(k for k, _l in ProjectWork.STAGES if getattr(w, k, False)) or "-"
                    self.stdout.write("  pk %-5s %-14s %-30s accounts=%s phone=%s quotation=%s\n         ticked: %s | updated %s by %s" % (
                        w.pk, w.project_id or "(no id)", w.name[:30], w.collection_id or "-", _last10(w.phone) or "-", w.quotation_id or "-", ticks,
                        w.updated_at.strftime("%d %b %H:%M") if w.updated_at else "-", (w.updated_by.get_username() if w.updated_by_id else "-")))
        if o["days"]:
            from datetime import timedelta
            from django.utils import timezone
            cut = timezone.now() - timedelta(days=o["days"])
            recent = [w for w in works if w.updated_at and w.updated_at >= cut]
            evs = defaultdict(list)
            for e in ProjectEvent.objects.filter(work_id__in=[w.pk for w in recent], created_at__gte=cut - timedelta(minutes=5)):
                evs[e.work_id].append(e.created_at)
            self.stdout.write("== Every project saved in the last %d day(s): %d  (NO LOG = saved with no matching log line, check these) ==" % (o["days"], len(recent)))
            odd = 0
            for w in recent[:150]:
                logged = any(abs((t - w.updated_at).total_seconds()) <= 180 for t in evs.get(w.pk, []))
                odd += 0 if logged else 1
                self.stdout.write("  %s  pk %-5s %-14s %-30s by %-8s %s" % (w.updated_at.strftime("%d %b %H:%M"), w.pk, w.project_id or "(no id)", w.name[:30],
                                                                         w.updated_by.get_username() if w.updated_by_id else "-", "" if logged else "NO LOG"))
            self.stdout.write("  %d of %d saved without a log line" % (odd, min(len(recent), 150)))
        self.stdout.write("== The 8 projects saved most recently (an update with no log line shows up here) ==")
        for w in works[:8]:
            self.stdout.write("  %s  pk %-5s %-14s %-30s by %s" % (w.updated_at.strftime("%d %b %H:%M") if w.updated_at else "-", w.pk, w.project_id or "(no id)", w.name[:30],
                                                                  w.updated_by.get_username() if w.updated_by_id else "-"))
        self.stdout.write("== Projects that share one record (they would change together) ==")
        shared = 0
        for label, fn in (("same Accounts record", lambda w: w.collection_id), ("same phone", lambda w: _last10(w.phone)), ("same quotation", lambda w: w.quotation_id),
                          ("same project ID", lambda w: (w.project_id or "").strip())):
            groups = defaultdict(list)
            for w in works:
                v = fn(w)
                if v:
                    groups[v].append(w)
            for v, ws in groups.items():
                if len(ws) > 1:
                    shared += 1
                    self.stdout.write("  %s (%s): %s" % (label, v, " | ".join("pk %s %s" % (w.pk, w.name[:24]) for w in ws)))
        if not shared:
            self.stdout.write("  none")
        self.stdout.write("== Latest %d updates and the project each was saved on ==" % o["events"])
        for e in ProjectEvent.objects.select_related("work", "by").order_by("-id")[:o["events"]]:
            self.stdout.write("  %s  pk %-5s %-26s %s  (%s)" % (e.created_at.strftime("%d %b %H:%M"), e.work_id, e.work.name[:26], e.text[:60], e.by.get_username() if e.by_id else "-"))
