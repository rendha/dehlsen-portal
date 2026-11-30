"""Team report for the directors: how many quotations, for how much, each person made today / this week / this month.
/quotations/team/?p=today|week|month|lastmonth   and   &name=<person>  for one person (his three periods side by side and his quotations).
No passkey: a signed-in director (or anybody who has entered the admin passkey) opens it.  It shows counts, kW and value - never profit or rates."""
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.shortcuts import redirect, render
from django.urls import reverse

from . import dashboard_stats as stats
from .models import Quotation

INDIA = ZoneInfo("Asia/Kolkata")
PERIODS = [("today", "Today"), ("week", "This week"), ("month", "This month"), ("lastmonth", "Last month")]


def allowed(request):
    from .views import rates_unlocked, _is_director_user
    if rates_unlocked(request):
        return True
    if not _is_director_user(request):
        return False
    try:                                              # a director who switched to "My view" is not in admin mode
        from portal.viewmode import mine_mode
        return not mine_mode(request)
    except Exception:
        return True


def span(code, today):
    """-> (first day, last day) of a period ending today."""
    if code == "week":
        return today - timedelta(days=today.weekday()), today
    if code == "month":
        return today.replace(day=1), today
    if code == "lastmonth":                          # the whole previous calendar month
        end = today.replace(day=1) - timedelta(days=1)
        return end.replace(day=1), end
    return today, today


def _rows(quotations, first, last):
    a = datetime.combine(first, time.min, tzinfo=INDIA)
    b = datetime.combine(last + timedelta(days=1), time.min, tzinfo=INDIA)
    return [q for q in quotations if a <= q.created_at.astimezone(INDIA) < b]


def team_report(request):
    if not allowed(request):
        return redirect(reverse("quotation_dashboard"))
    today = datetime.now(INDIA).date()
    code = request.GET.get("p") if request.GET.get("p") in ("today", "week", "month", "lastmonth") else "today"
    first, last = span(code, today)
    allq = list(Quotation.objects.order_by("-created_at"))
    inside = _rows(allq, first, last)
    people = stats.people(stats.rows_of(inside))
    ctx = {"periods": PERIODS, "code": code, "first": first, "last": last, "today": today,
           "totals": stats.format_summary(stats.summarize_clients(stats.rows_of(inside))), "people": people}

    key_text = request.GET.get("name")
    if key_text is not None:
        key = stats.key_from_link(key_text)
        mine = [q for q in allq if stats.name_key(q.customer_name) == key]
        if mine:
            cards = []
            for c, label in PERIODS:
                f, l = span(c, today)
                cards.append({"code": c, "label": label, "t": stats.format_summary(stats.summarize_clients(stats.rows_of(_rows(mine, f, l))))})
            shown = _rows(mine, first, last)
            ctx.update(person_name=stats.most_common_name(q.customer_name for q in mine) or stats.NO_NAME_TEXT, person_key=stats.link_key_for(key_text),
                       cards=cards, items=[{"q": q, "time": q.created_at.astimezone(INDIA),
                                            "line": stats.format_summary(stats.summarize(stats.rows_of([q])))} for q in shown])
    return render(request, "quotations/team.html", ctx)
