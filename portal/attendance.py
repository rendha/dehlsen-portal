"""Attendance: check in / check out, leave requests, today's list and the month sheet.
Everybody with a login has attendance (My view).  The admin view, leave approval and fixing a missed check-in are for the people in ADMIN_VIEW."""
import calendar
import csv
import datetime

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .models import Attendance, LeaveRequest

MIN_HOURS = 8                                            # everyone works at least 8 hours a day (9:30 to 5:30), whenever they start
WEEKLY_OFF = 6                                           # Sunday


def is_admin(user):
    """You, the directors, Anupama, Fousan and Siraj."""
    if not getattr(user, "is_authenticated", False):
        return False
    if user.is_superuser:
        return True
    from . import company_ai
    if company_ai.allowed(user):
        return True
    names = {(user.username or "").strip().lower(), (user.first_name or "").strip().lower()}
    return any(n.startswith("anupama") for n in names)


def _name(u):
    return u.get_full_name() or u.get_username()


def _people():
    return sorted(get_user_model().objects.filter(is_active=True), key=lambda u: _name(u).lower())


def _local(dt):
    return timezone.localtime(dt) if dt else None


def worked_minutes(att):
    return int((att.check_out - att.check_in).total_seconds() // 60) if (att and att.check_in and att.check_out) else None


def is_late(att):
    """'Short' day: checked in and out, but worked less than 8 hours.  (The status key stays "late" for the pages and payroll.)
    A day that is still going on, or has no check-out yet, is not short."""
    m = worked_minutes(att)
    return m is not None and m < MIN_HOURS * 60


def _leave_days(user_ids, start, end):
    """{(user_id, date): True} for approved leave inside the range."""
    out = {}
    for lv in LeaveRequest.objects.filter(status="approved", user_id__in=user_ids, start__lte=end, end__gte=start):
        d = max(lv.start, start)
        while d <= min(lv.end, end):
            out[(lv.user_id, d)] = True
            d += datetime.timedelta(days=1)
    return out


def day_status(att, on_leave, date, today):
    """present / late / leave / absent / off (Sunday) / '' (a day that has not come yet)."""
    if att and att.check_in:
        return "late" if is_late(att) else "present"
    if on_leave:
        return "leave"
    if date.weekday() == WEEKLY_OFF:
        return "off"
    if date > today:
        return ""
    return "absent" if date < today else "notyet"


def _fmt(dt):
    d = _local(dt)
    if not d:
        return ""
    return "%d:%02d %s" % (d.hour % 12 or 12, d.minute, "am" if d.hour < 12 else "pm")      # not %-I: that fails on Windows


def _month(request):
    try:
        y, m = request.GET.get("month", "").split("-")
        return datetime.date(int(y), int(m), 1)
    except (ValueError, TypeError):
        t = timezone.localdate()
        return t.replace(day=1)


def attendance(request):
    user, today = request.user, timezone.localdate()
    admin = is_admin(user)
    view = "admin" if (admin and request.GET.get("v") == "admin") else "me"
    first = _month(request)
    last = first.replace(day=calendar.monthrange(first.year, first.month)[1])
    ctx = {"admin": admin, "view": view, "today": today, "min_hours": MIN_HOURS, "month": first, "month_key": first.strftime("%Y-%m"),
           "prev_month": (first - datetime.timedelta(days=1)).strftime("%Y-%m"), "next_month": (last + datetime.timedelta(days=1)).strftime("%Y-%m")}
    if view == "me":
        mine = {a.date: a for a in Attendance.objects.filter(user=user, date__gte=first, date__lte=last)}
        leave = _leave_days([user.id], first, last)
        counts = {"present": 0, "late": 0, "leave": 0, "absent": 0}
        history = []
        d = first
        while d <= min(last, today):
            st = day_status(mine.get(d), leave.get((user.id, d)), d, today)
            if st in counts:
                counts[st] += 1
            if st not in ("off",) and (st != "notyet"):
                history.append({"date": d, "att": mine.get(d), "status": st, "in": _fmt(mine[d].check_in) if d in mine else "", "out": _fmt(mine[d].check_out) if d in mine else ""})
            d += datetime.timedelta(days=1)
        counts["present"] += counts["late"]
        t = mine.get(today) if first.month == today.month and first.year == today.year else Attendance.objects.filter(user=user, date=today).first()
        ctx.update({"t": t, "t_in": _fmt(t.check_in) if t else "", "t_out": _fmt(t.check_out) if t else "", "t_late": bool(t and is_late(t)), "counts": counts,
                    "history": list(reversed(history))[:14], "my_leaves": LeaveRequest.objects.filter(user=user).order_by("-start")[:8]})
    else:
        people = _people()
        ids = [p.id for p in people]
        todays = {a.user_id: a for a in Attendance.objects.filter(date=today)}
        on_leave = _leave_days(ids, today, today)
        rows, c = [], {"in": 0, "late": 0, "leave": 0, "notyet": 0}
        for p in people:
            a = todays.get(p.id)
            st = day_status(a, on_leave.get((p.id, today)), today, today)
            if st in ("present", "late"):
                c["in"] += 1
            if st == "late":
                c["late"] += 1
            if st == "leave":
                c["leave"] += 1
            if st in ("notyet", "absent"):
                c["notyet"] += 1
            rows.append({"u": p, "name": _name(p), "status": st, "in": _fmt(a.check_in) if a else "", "out": _fmt(a.check_out) if a else ""})
        att = {(a.user_id, a.date): a for a in Attendance.objects.filter(date__gte=first, date__lte=last)}
        leave = _leave_days(ids, first, last)
        days = [first + datetime.timedelta(days=i) for i in range((last - first).days + 1)]
        sheet = []
        for p in people:
            cells, tot = [], {"present": 0, "leave": 0, "absent": 0, "late": 0}
            for d in days:
                st = day_status(att.get((p.id, d)), leave.get((p.id, d)), d, today)
                st = "" if st == "notyet" else st
                if st in ("present", "late"):
                    tot["present"] += 1
                    if st == "late":
                        tot["late"] += 1
                elif st in ("leave", "absent"):
                    tot[st] += 1
                cells.append(st)
            sheet.append({"name": _name(p), "cells": cells, "tot": tot})
        ctx.update({"rows": rows, "c": c, "days": days, "sheet": sheet, "pending": LeaveRequest.objects.filter(status="pending").select_related("user").order_by("start"), "people": people})
    return render(request, "portal/attendance.html", ctx)


@require_POST
def check(request):
    """One button: the first press of the day checks in, the next checks out."""
    now = timezone.now()
    a, _ = Attendance.objects.get_or_create(user=request.user, date=timezone.localdate())
    if not a.check_in:
        a.check_in = now
        a.save(update_fields=["check_in"])
        messages.success(request, "Checked in at %s." % _fmt(now))
    elif not a.check_out:
        a.check_out = now
        a.save(update_fields=["check_out"])
        mins = int((now - a.check_in).total_seconds() // 60)
        messages.success(request, "Checked out at %s. Total %d h %d min.%s" % (_fmt(now), mins // 60, mins % 60, " That is less than %d hours." % MIN_HOURS if mins < MIN_HOURS * 60 else ""))
    else:
        messages.info(request, "You have already checked out today.")
    return redirect("attendance")


@require_POST
def leave_apply(request):
    P = request.POST
    try:
        s = datetime.date.fromisoformat(P.get("start", ""))
        e = datetime.date.fromisoformat(P.get("end", "") or P.get("start", ""))
    except ValueError:
        messages.error(request, "Please choose the dates.")
        return redirect("attendance")
    if e < s:
        s, e = e, s
    LeaveRequest.objects.create(user=request.user, start=s, end=e, reason=(P.get("reason") or "").strip()[:200])
    messages.success(request, "Leave request sent.")
    return redirect("attendance")


@require_POST
def leave_decide(request, pk, action):
    lv = get_object_or_404(LeaveRequest, pk=pk)
    if action == "cancel":
        if lv.user_id == request.user.id and lv.status == "pending":
            lv.delete()
            messages.success(request, "Request cancelled.")
        return redirect("attendance")
    if not is_admin(request.user):
        messages.error(request, "Only the directors can approve leave.")
        return redirect("attendance")
    lv.status = "approved" if action == "approve" else "rejected"
    lv.decided_by, lv.decided_on = request.user, timezone.localdate()
    lv.save()
    messages.success(request, "%s: %s." % (_name(lv.user), lv.get_status_display().lower()))
    return redirect(request.POST.get("next") if (request.POST.get("next") or "").startswith("/attendance/") else "attendance")


@require_POST
def fix(request):
    """A director fixes a missed check-in / check-out."""
    if not is_admin(request.user):
        messages.error(request, "Only the directors can fix attendance.")
        return redirect("attendance")
    P = request.POST
    u = get_user_model().objects.filter(pk=P.get("user") if (P.get("user") or "").isdigit() else 0).first()
    try:
        d = datetime.date.fromisoformat(P.get("date", ""))
    except ValueError:
        d = None
    if not u or not d:
        messages.error(request, "Choose the person and the date.")
        return redirect("/attendance/?v=admin")

    def _dt(s):
        try:
            t = datetime.time.fromisoformat((s or "").strip())
        except ValueError:
            return None
        return timezone.make_aware(datetime.datetime.combine(d, t))
    a, _ = Attendance.objects.get_or_create(user=u, date=d)
    if P.get("clear") == "1":
        a.check_in = a.check_out = None
    else:
        a.check_in, a.check_out = _dt(P.get("check_in")) or a.check_in, _dt(P.get("check_out")) or a.check_out
    a.note, a.edited_by = (P.get("note") or "").strip()[:200], request.user
    a.save()
    messages.success(request, "Attendance of %s on %s saved." % (_name(u), d.strftime("%d %b")))
    return redirect("/attendance/?v=admin")


def sheet_csv(request):
    if not is_admin(request.user):
        return HttpResponse(status=403)
    first = _month(request)
    last = first.replace(day=calendar.monthrange(first.year, first.month)[1])
    today = timezone.localdate()
    people = _people()
    att = {(a.user_id, a.date): a for a in Attendance.objects.filter(date__gte=first, date__lte=last)}
    leave = _leave_days([p.id for p in people], first, last)
    days = [first + datetime.timedelta(days=i) for i in range((last - first).days + 1)]
    resp = HttpResponse(content_type="text/csv")
    resp["Content-Disposition"] = 'attachment; filename="attendance-%s.csv"' % first.strftime("%Y-%m")
    w = csv.writer(resp)
    w.writerow(["Name"] + [d.day for d in days] + ["Present", "Short (under 8 h)", "Leave", "Absent"])
    code = {"present": "P", "late": "Short", "leave": "L", "absent": "A", "off": "", "": "", "notyet": ""}
    for p in people:
        row, tot = [], {"present": 0, "late": 0, "leave": 0, "absent": 0}
        for d in days:
            st = day_status(att.get((p.id, d)), leave.get((p.id, d)), d, today)
            row.append(code.get(st, ""))
            if st in ("present", "late"):
                tot["present"] += 1
            if st in tot:
                tot[st] += 1
        w.writerow([_name(p)] + row + [tot["present"], tot["late"], tot["leave"], tot["absent"]])
    return resp
