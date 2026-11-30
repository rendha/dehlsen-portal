"""The directors' morning summary: the portal's own numbers are collected here (so they are always right), then Claude only WRITES them up in
a few plain lines.  Claude is told to use nothing but these facts.  The facts are always shown too, so any number can be checked."""
import datetime

from django.utils import timezone

from . import ai

SYSTEM = ("You write the morning briefing for the directors of Dehlsen Energy, a solar installer in Kerala, India. "
          "Use ONLY the facts you are given: never invent a number, a name or a reason. Plain simple English, at most 120 words. "
          "Start with what needs action today (late site visits and quotations, overdue tasks, leads nobody has followed up), most urgent first, "
          "as short bullet lines starting with '- '. End with one line on yesterday (new leads, quotations, won, lost). "
          "If nothing needs attention, say that in one line.")

_CACHE = {"day": None, "at": None, "text": "", "error": "", "facts": ""}
REFRESH_MINUTES = 10


def _name(user):
    return (user.first_name or user.get_username()) if user else "nobody"


def facts():
    """The numbers, as plain lines of text."""
    from .models import Lead, Task
    from . import lead_dates
    today = timezone.localdate()
    yesterday = today - datetime.timedelta(days=1)
    now = timezone.now()
    leads = list(Lead.objects.filter(lost=False, done=False).select_related("assigned_to", "assigned_to2", "entered_by").prefetch_related("events"))
    leads = [l for l in leads if not any(e.kind == "won" for e in l.events.all())]
    out = ["Date: %s" % today.strftime("%A %d %B %Y")]
    by_p = {"hot": 0, "medium": 0, "cold": 0}
    for l in leads:
        by_p[l.priority] = by_p.get(l.priority, 0) + 1
    out.append("Open leads: %d (hot %d, medium %d, cold %d)" % (len(leads), by_p["hot"], by_p["medium"], by_p["cold"]))

    stale = []
    for l in leads:
        last = max([e.created_at for e in l.events.all()] + [l.created_at])
        days = (now - last).days
        if days >= 7:
            stale.append((days, l))
    stale.sort(key=lambda x: -x[0])
    out.append("Leads with no follow-up for 7+ days: %d" % len(stale))
    for days, l in stale[:6]:
        out.append("  - %s (%s), %d days, with %s" % (l.customer_name, l.get_priority_display(), days, _name(l.assigned_to)))

    late = {"Site visit": [], "Quotation": []}
    for l in leads:
        for d in lead_dates.status(l, today):
            if d["state"] == "late":
                late[d["label"]].append("%s (%s)" % (l.customer_name, d["text"]))
    for label, rows in late.items():
        out.append("%s overdue: %d" % (label, len(rows)))
        for r in rows[:6]:
            out.append("  - " + r)

    tasks = list(Task.objects.filter(done=False).select_related("assigned_to", "task_type"))
    overdue = [t for t in tasks if t.overdue]
    per = {}
    for t in overdue:
        per[_name(t.assigned_to)] = per.get(_name(t.assigned_to), 0) + 1
    out.append("Tasks overdue: %d%s" % (len(overdue), (" (" + ", ".join("%s %d" % (k, v) for k, v in sorted(per.items(), key=lambda x: -x[1])) + ")") if per else ""))
    out.append("Tasks due today: %d" % sum(1 for t in tasks if t.due_date == today))

    new_y = [l for l in Lead.objects.all() if timezone.localtime(l.created_at).date() == yesterday]
    won_y, lost_y = [], []
    for l in Lead.objects.prefetch_related("events").filter(events__created_at__gte=now - datetime.timedelta(days=2)).distinct():
        for e in l.events.all():
            if timezone.localtime(e.created_at).date() == yesterday:
                if e.kind == "won":
                    won_y.append(l.customer_name)
                elif e.kind == "lost":
                    lost_y.append(l.customer_name)
    out.append("Yesterday: %d new lead(s), %d won%s, %d lost%s" % (
        len(new_y), len(won_y), (" (" + ", ".join(won_y[:5]) + ")") if won_y else "", len(lost_y), (" (" + ", ".join(lost_y[:5]) + ")") if lost_y else ""))
    try:
        from quotations.models import Quotation
        out.append("Quotations made yesterday: %d" % Quotation.objects.filter(date=yesterday).count())
    except Exception:
        pass
    return "\n".join(out)


def build():
    """-> dict(text, error, facts, at, model).  Written once and kept for REFRESH_MINUTES (so opening the page often costs nothing);
    a failed try is not kept, the next visit tries again."""
    now = timezone.now()
    fresh = (_CACHE["day"] == timezone.localdate() and _CACHE["at"] is not None and (now - _CACHE["at"]).total_seconds() < REFRESH_MINUTES * 60)
    if fresh:
        return dict(_CACHE, model=ai.model())
    text_facts = facts()
    text, error = ai.ask(SYSTEM, "Facts from the portal:\n" + text_facts, max_tokens=400)
    _CACHE.update(day=timezone.localdate(), at=(now if text else None), text=text, error=error, facts=text_facts)
    return dict(_CACHE, at=now, model=ai.model())


def leads_snapshot(limit=400, user=None, own_only=False):
    """One line per open lead (and per lead won in the last 30 days) + overdue tasks, for 'Ask the portal'.  Claude answers from these lines only."""
    from .models import Lead, Task
    from . import views
    now = timezone.now()
    today = timezone.localdate()
    qs = Lead.objects.filter(lost=False)
    if own_only and user is not None:                 # a person who may only see his own leads is given only those
        from django.db.models import Q
        qs = qs.filter(Q(entered_by=user) | Q(assigned_to=user) | Q(assigned_to2=user))
    items = list(qs.select_related("assigned_to", "assigned_to2", "entered_by").prefetch_related("events").order_by("-created_at"))
    views._attach_stages(items)
    lines = ["id | customer | place | priority | stage | given to | days since last activity | site visit by | quotation by | created"]
    n = 0
    for l in items:
        last = max([e.created_at for e in l.events.all()] + [l.created_at])
        if l.done and not l.stage == "confirmed":
            continue
        if l.stage == "confirmed" and (now - last).days > 30:
            continue
        who = " + ".join(_name(u) for u in (l.assigned_to, l.assigned_to2) if u) or "nobody"
        lines.append("%d | %s | %s | %s | %s | %s | %d | %s | %s | %s" % (
            l.pk, l.customer_name, l.area or "-", l.priority, l.stage_label, who, (now - last).days,
            l.site_visit_by.isoformat() if l.site_visit_by else "-", l.quotation_by.isoformat() if l.quotation_by else "-", timezone.localtime(l.created_at).date().isoformat()))
        n += 1
        if n >= limit:
            lines.append("(list cut at %d leads)" % limit)
            break
    tq = Task.objects.filter(done=False)
    if own_only and user is not None:
        tq = tq.filter(assigned_to=user)
    tasks = [t for t in tq.select_related("assigned_to", "task_type") if t.overdue]
    lines.append("")
    lines.append("Overdue tasks: %d" % len(tasks))
    for t in tasks[:60]:
        lines.append("- %s | %s | due %s | %s" % (t.task_type.name, _name(t.assigned_to), t.due_date.isoformat(), (t.details or "")[:80]))
    return "Today is %s.\n" % today.isoformat() + "\n".join(lines)
