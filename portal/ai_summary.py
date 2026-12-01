"""The directors' morning summary: the portal's own numbers are collected here (so they are always right), then Claude only WRITES them up in
a few plain lines.  Claude is told to use nothing but these facts.  The facts are always shown too, so any number can be checked.
days=1 is the daily summary; days=7 is the weekly one (the last 7 days against the 7 before)."""
import datetime

from django.utils import timezone

from . import ai

SYSTEM = ("You write the morning briefing for the directors of Dehlsen Energy, a solar installer in Kerala, India. "
          "Use ONLY the facts you are given: never invent a number, a name or a reason. Plain simple English, at most 150 words. "
          "Start with what needs action today (late site visits and quotations, quotations waiting for an answer, overdue tasks, leads nobody has followed up), "
          "most urgent first, as short bullet lines starting with '- '. Then one line on money (open pipeline, payments waiting) and one line on the period just gone "
          "(new leads, quotations, won, lost). If nothing needs attention, say that in one line.")
SYSTEM_WEEK = SYSTEM.replace("morning briefing", "weekly review").replace("what needs action today", "what needs action this week") + \
    " Compare this week with the week before using the numbers given."

_CACHE = {}
REFRESH_MINUTES = 10
TOP = 3


def _name(user):
    return (user.first_name or user.get_username()) if user else "nobody"


def _inr(v):
    try:
        from quotations import dashboard_stats as ds
        return ds.indian(v)
    except Exception:
        return "%d" % (v or 0)


def _group(rows):
    """One line per customer: the same customer entered twice is shown once (the worst case), with a count."""
    seen = {}
    for r in rows:
        k = " ".join((r["name"] or "").lower().split())
        if k in seen:
            seen[k]["times"] += 1
            for f in ("days",):
                if r.get(f, 0) > seen[k].get(f, 0):
                    seen[k][f] = r[f]
        else:
            seen[k] = dict(r, times=1)
    return list(seen.values())


def collect(days=1):
    """-> (text, data).  The numbers as plain lines of text (for Claude and for checking) and as a dict (for the page)."""
    from .models import Lead, Task, ProjectWork, Collection, BankLoan
    from . import lead_dates, views
    today = timezone.localdate()
    now = timezone.now()
    start = today - datetime.timedelta(days=days)
    pstart = start - datetime.timedelta(days=days)
    period = "yesterday" if days == 1 else "the last 7 days"
    all_leads = list(Lead.objects.select_related("assigned_to", "assigned_to2", "entered_by").prefetch_related("events"))
    leads = [l for l in all_leads if not l.lost and not l.done and not any(e.kind == "won" for e in l.events.all())]
    views._attach_stages(leads)
    D = {"date": today.strftime("%A, %d %B %Y"), "days": days, "period": period}
    out = ["Date: %s" % today.strftime("%A %d %B %Y")]

    by_p = {"hot": 0, "medium": 0, "cold": 0}
    for l in leads:
        by_p[l.priority] = by_p.get(l.priority, 0) + 1
    out.append("Open leads: %d (hot %d, medium %d, cold %d)" % (len(leads), by_p["hot"], by_p["medium"], by_p["cold"]))
    pipe = sum((l.quote_amount or 0) for l in leads)
    pipe_hot = sum((l.quote_amount or 0) for l in leads if l.priority == "hot")
    D.update(open=len(leads), hot=by_p["hot"], medium=by_p["medium"], cold=by_p["cold"], pipeline=int(pipe), pipeline_text=_inr(pipe),
             pipeline_hot_text=_inr(pipe_hot), pipeline_n=sum(1 for l in leads if l.quote_amount))
    out.append("Open pipeline: Rs %s in %d quotations (Rs %s in hot leads)" % (D["pipeline_text"], D["pipeline_n"], D["pipeline_hot_text"]))

    def last_of(l):
        return max([e.created_at for e in l.events.all()] + [l.created_at])

    stale = [dict(pk=l.pk, name=l.customer_name, pri=l.priority, days=(now - last_of(l)).days, who=_name(l.assigned_to)) for l in leads]
    stale = _group([x for x in stale if x["days"] >= 7])
    stale.sort(key=lambda x: -x["days"])
    D["stale_n"], D["stale"] = len(stale), stale[:12]
    out.append("Leads with no follow-up for 7+ days: %d" % len(stale))
    for x in stale[:6]:
        out.append("  - %s (%s), %d days, with %s" % (x["name"], x["pri"], x["days"], x["who"]))

    def _visited(l):
        return any(e.kind in ("visit", "site") for e in l.events.all())
    fw = [dict(pk=l.pk, name=l.customer_name, who=_name(l.assigned_to), days=(now - max(e.created_at for e in l.events.all() if e.kind in ("visit", "site"))).days)
          for l in leads if not l.feas_status and _visited(l)]
    fw = _group(fw)
    fw.sort(key=lambda x: -x["days"])
    fi = _group([dict(pk=l.pk, name=l.customer_name, who=_name(l.assigned_to), note=l.feas_note, days=0) for l in leads if l.feas_status == "issue"])
    D.update(feas_wait_n=len(fw), feas_wait=fw[:12], feas_issue_n=len(fi), feas_issue=fi[:12], feas_ok_n=sum(1 for l in leads if l.feas_status == "ok"))
    out.append("Feasibility: %d leads visited but feasibility not checked yet, %d not feasible, %d feasible" % (len(fw), len(fi), D["feas_ok_n"]))
    for x in fw[:5]:
        out.append("  - waiting: %s, visited %d days ago, with %s" % (x["name"], x["days"], x["who"]))
    for x in fi[:5]:
        out.append("  - not feasible: %s%s" % (x["name"], (" (" + x["note"] + ")") if x["note"] else ""))

    wait = []
    for l in leads:
        qe = [e.created_at for e in l.events.all() if e.kind == "quoted"]
        if qe and l.stage in ("quoted", "waiting"):
            d = (now - max(qe)).days
            if d >= 5:
                wait.append(dict(pk=l.pk, name=l.customer_name, days=d, who=_name(l.assigned_to), amt=_inr(l.quote_amount) if l.quote_amount else ""))
    wait = _group(wait)
    wait.sort(key=lambda x: -x["days"])
    D["wait_n"], D["wait"] = len(wait), wait[:12]
    out.append("Quotations given, customer has not answered for 5+ days: %d" % len(wait))
    for x in wait[:6]:
        out.append("  - %s, %d days, Rs %s, with %s" % (x["name"], x["days"], x["amt"] or "?", x["who"]))

    late = {"Site visit": [], "Quotation": [], "Follow up": [], "Call": []}
    for l in leads:
        for d in lead_dates.status(l, today):
            if d["state"] == "late":
                late[d["label"]].append(dict(pk=l.pk, name=l.customer_name, text=d["text"], who=_name(l.assigned_to), days=int("".join(c for c in d["text"] if c.isdigit()) or 0)))
    ls, lq = _group(late["Site visit"]), _group(late["Quotation"])
    D.update(late_site=ls[:12], late_quote=lq[:12], late_site_n=len(ls), late_quote_n=len(lq))
    for label, rows in (("Site visit", ls), ("Quotation", lq)):
        out.append("%s overdue: %d" % (label, len(rows)))
        for r in rows[:6]:
            out.append("  - %s (%s) with %s" % (r["name"], r["text"], r["who"]))

    tasks = list(Task.objects.filter(done=False).select_related("assigned_to", "task_type"))
    overdue = [t for t in tasks if t.overdue]
    per = {}
    for t in overdue:
        per[_name(t.assigned_to)] = per.get(_name(t.assigned_to), 0) + 1
    old = [t for t in overdue if (today - t.due_date).days > 7]
    top_old = sorted(overdue, key=lambda t: t.due_date)[:10]
    D.update(tasks_overdue=len(overdue), tasks_old=len(old), tasks_today=sum(1 for t in tasks if t.due_date == today),
             tasks_per=sorted(per.items(), key=lambda x: -x[1]),
             tasks_top=[dict(pk=t.pk, type=t.task_type.name, who=_name(t.assigned_to), days=(today - t.due_date).days) for t in top_old])
    out.append("Tasks overdue: %d, of which %d more than a week late%s" % (len(overdue), len(old), (" (" + ", ".join("%s %d" % (k, v) for k, v in D["tasks_per"]) + ")") if per else ""))
    out.append("Tasks due today: %d" % D["tasks_today"])

    def day(dt):
        return timezone.localtime(dt).date()

    def window(a, b):
        new = [l for l in all_leads if a <= day(l.created_at) < b]
        won, lost, quotes = [], [], 0
        act = {}
        for l in all_leads:
            for e in l.events.all():
                if a <= day(e.created_at) < b:
                    if e.kind == "won":
                        won.append(l)
                    elif e.kind == "lost":
                        lost.append(l)
                    if e.kind in ("call", "visit", "site", "quoted"):
                        k = _name(e.by)
                        act.setdefault(k, {"call": 0, "visit": 0, "quoted": 0})
                        act[k]["visit" if e.kind in ("visit", "site") else e.kind] += 1
                        quotes += 1 if e.kind == "quoted" else 0
        return new, won, lost, quotes, act
    new, won, lost, quotes, act = window(start, today)
    pnew, pwon, plost, pquotes, _a = window(pstart, start)
    views._attach_stages(won)
    wv = sum(float(l.won_amount or l.quote_amount or 0) for l in won)
    D.update(new_n=len(new), quotes_n=quotes, won_n=len(won), lost_n=len(lost), won_names=[l.customer_name for l in won][:6], won_value=_inr(wv),
             p_new=len(pnew), p_quotes=pquotes, p_won=len(pwon), p_lost=len(plost),
             people=sorted(([k, v["call"], v["visit"], v["quoted"]] for k, v in act.items()), key=lambda r: -(r[1] + r[2] * 3 + r[3] * 3)))
    try:
        from quotations.models import Quotation
        D["quotes_made"] = Quotation.objects.filter(date__gte=start, date__lt=today).count()
    except Exception:
        D["quotes_made"] = quotes
    out.append("%s: %d new leads (before: %d), %d quotations made (before: %d), %d won for Rs %s (before: %d), %d lost (before: %d)" % (
        period.capitalize(), len(new), len(pnew), D["quotes_made"], pquotes, len(won), D["won_value"], len(pwon), len(lost), len(plost)))
    out.append("Activity %s (name: calls, visits, quotations): %s" % (period, "; ".join("%s: %d, %d, %d" % tuple(r) for r in D["people"][:8]) or "none"))

    m0 = today.replace(day=1)
    wm = [l for l in all_leads if any(e.kind == "won" and day(e.created_at) >= m0 for e in l.events.all())]
    views._attach_stages(wm)
    D.update(won_month_n=len(wm), won_month_value=_inr(sum(float(l.won_amount or l.quote_amount or 0) for l in wm)))
    out.append("Won this month: %d, Rs %s" % (len(wm), D["won_month_value"]))
    disc = []
    for l in all_leads:
        if l.won_amount is not None and any(e.kind == "won" and (now - e.created_at).days <= 30 for e in l.events.all()):
            disc.append(l)
    views._attach_stages(disc)
    dl = [dict(pk=l.pk, name=l.customer_name, pct=l.discount_pct, amt=l.discount_text) for l in disc if l.discount]
    D["discounts"] = dl[:6]
    D["discount_n"], D["won30"] = len(dl), len(disc)
    if disc:
        out.append("Wins in the last 30 days: %d, of which %d with a discount%s" % (len(disc), len(dl), (" (" + ", ".join("%s %s%%" % (x["name"], x["pct"]) for x in dl[:5]) + ")") if dl else ""))

    works = [w for w in ProjectWork.objects.all() if not w.handover]
    waiting = [dict(name=w.name, why=w.work_status) for w in works if (w.work_status or "").strip() and not w.commission_date]
    week_ago = today - datetime.timedelta(days=7)
    D["proj_wait_n"], D["proj_wait"] = len(waiting), waiting[:8]
    D["commissioned"] = sum(1 for w in ProjectWork.objects.filter(commission_date__gte=week_ago, commission_date__lte=today))
    out.append("Projects held up (with the reason): %d%s" % (len(waiting), (" - " + "; ".join("%s: %s" % (x["name"], x["why"][:40]) for x in waiting[:5])) if waiting else ""))
    out.append("Projects commissioned in the last 7 days: %d" % D["commissioned"])

    cols = [c for c in Collection.objects.all() if c.balance > 0]
    cols.sort(key=lambda c: -c.balance)
    D["pay_total"], D["pay_n"] = _inr(sum(c.balance for c in cols)), len(cols)
    D["pay_top"] = [dict(name=c.customer, amt=_inr(c.balance)) for c in cols[:8]]
    out.append("Payments still to collect: Rs %s from %d customers (largest: %s)" % (D["pay_total"], len(cols), ", ".join("%s Rs %s" % (x["name"], x["amt"]) for x in D["pay_top"][:3]) or "-"))
    loans = [b for b in BankLoan.objects.select_related("lead") if b.active]
    slow = [dict(name=b.lead.customer_name, bank=b.bank, days=b.waiting_days) for b in loans if b.waiting_days > 30]
    slow.sort(key=lambda x: -x["days"])
    D["loans_n"], D["loans_slow"] = len(loans), slow[:6]
    out.append("Bank loans waiting: %d, of which %d waiting more than 30 days" % (len(loans), len(slow)))
    D["trend"] = _trend(today, D)
    if D["trend"]:
        out.append("Change since a week ago: " + ", ".join("%s %+d" % (k, v) for k, v in D["trend"].items()))
    return "\n".join(out), D


TREND_KEYS = {"open": "open leads", "hot": "hot leads", "tasks_overdue": "overdue tasks", "stale_n": "untouched leads", "wait_n": "quotes waiting",
              "pipeline": "pipeline"}


def _trend(today, D):
    """Saves today's key numbers and returns the change against the snapshot of about a week ago ({} when there is none yet)."""
    try:
        from .models import SummarySnapshot
        keys = {k: D[k] for k in TREND_KEYS}
        keys["late_n"] = D["late_site_n"] + D["late_quote_n"]
        SummarySnapshot.objects.update_or_create(day=today, defaults={"data": keys})
        old = SummarySnapshot.objects.filter(day__lte=today - datetime.timedelta(days=6), day__gte=today - datetime.timedelta(days=12)).order_by("-day").first()
        if not old:
            return {}
        return {k: keys[k] - old.data.get(k, 0) for k in keys if k in old.data}
    except Exception:
        return {}


def facts(days=1):
    return collect(days)[0]


def fallback(D):
    """A plain written summary made without Claude, so the page is never empty."""
    L = []
    if D["late_site_n"] or D["late_quote_n"]:
        L.append("- %d site visit(s) and %d quotation(s) are late." % (D["late_site_n"], D["late_quote_n"]))
    if D["feas_wait_n"]:
        L.append("- %d lead(s) are visited but feasibility is not checked yet." % D["feas_wait_n"])
    if D["wait_n"]:
        L.append("- %d quotation(s) have waited 5+ days for the customer's answer." % D["wait_n"])
    if D["tasks_overdue"]:
        L.append("- %d task(s) are overdue%s." % (D["tasks_overdue"], (", most with " + D["tasks_per"][0][0]) if D["tasks_per"] else ""))
    if D["stale_n"]:
        L.append("- %d lead(s) have had no follow-up for a week or more." % D["stale_n"])
    L.append("Open pipeline: Rs %s. Payments to collect: Rs %s." % (D["pipeline_text"], D["pay_total"]))
    L.append("%s: %d new lead(s), %d quotation(s), %d won, %d lost." % (D["period"].capitalize(), D["new_n"], D["quotes_made"], D["won_n"], D["lost_n"]))
    return "\n".join(L)


def build(days=1):
    """-> dict(text, error, facts, at, model, data, written).  Written once and kept for REFRESH_MINUTES (so opening the page often costs nothing);
    a failed try is not kept, the next visit tries again."""
    now = timezone.now()
    c = _CACHE.get(days)
    if c and c["day"] == timezone.localdate() and (now - c["at"]).total_seconds() < REFRESH_MINUTES * 60:
        return dict(c, model=ai.model(), written=True)
    text_facts, D = collect(days)
    text, error = ai.ask(SYSTEM if days == 1 else SYSTEM_WEEK, "Facts from the portal:\n" + text_facts, max_tokens=700)
    out = dict(day=timezone.localdate(), at=now, text=text, error=error, facts=text_facts, data=D, model=ai.model(), written=bool(text))
    if text:
        _CACHE[days] = out
    else:
        out["text"] = fallback(D)
    return out


def push_text(D):
    """The short text for the 8 am notification."""
    bits = []
    if D["late_site_n"] + D["late_quote_n"]:
        bits.append("%d late visits/quotes" % (D["late_site_n"] + D["late_quote_n"]))
    if D["wait_n"]:
        bits.append("%d quotes waiting" % D["wait_n"])
    if D["tasks_overdue"]:
        bits.append("%d tasks overdue" % D["tasks_overdue"])
    return "%d open leads (%d hot). %s." % (D["open"], D["hot"], ", ".join(bits) or "Nothing late")


def send_to_directors():
    """Push the summary to every director.  Returns how many were notified."""
    from django.contrib.auth import get_user_model
    from django.urls import reverse
    from . import notify
    D = collect(1)[1]
    n = 0
    for u in get_user_model().objects.filter(is_active=True):
        p = getattr(u, "portal_profile", None)
        if u.is_superuser or (p and p.director):
            try:
                notify.send_push(u, "Daily summary - Dehlsen", push_text(D), reverse("daily_summary"))
                n += 1
            except Exception:
                pass
    return n


def whatsapp_text(D, text):
    return "Dehlsen daily summary (%s)\n\n%s\n\nOpen leads %d, hot %d. Pipeline Rs %s. Payments to collect Rs %s." % (D["date"], text, D["open"], D["hot"], D["pipeline_text"], D["pay_total"])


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
