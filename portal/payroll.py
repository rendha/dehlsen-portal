"""Payroll: the monthly salary sheet worked out from attendance, with PF, ESI, professional tax, advances and a payslip.
Only the people in payroll_access() can open it; everybody else can see only his own payslip.
The PF / ESI rates sit in PayrollSettings so they can be changed without code - the accountant should confirm them."""
import calendar
import csv
import datetime
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import attendance as att
from .models import Advance, Attendance, PayrollSettings, Payslip, SalaryProfile

ZERO = Decimal("0")
PAYROLL_NAMES = {"admin", "imran", "rijul", "sahala"}               # you, the director and the accountant


def payroll_access(user):
    if not getattr(user, "is_authenticated", False):
        return False
    if user.is_superuser:
        return True
    names = {(user.username or "").strip().lower(), (user.first_name or "").strip().lower()}
    if names & PAYROLL_NAMES:
        return True
    p = getattr(user, "portal_profile", None)
    return bool(p and getattr(p, "director", False))


def _d(v, default=ZERO):
    try:
        return Decimal(str(v).strip().replace(",", "") or "0")
    except Exception:
        return default


def _r(x):
    return Decimal(x).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _name(u):
    return u.get_full_name() or u.get_username()


def month_of(request):
    try:
        y, m = (request.GET.get("month") or request.POST.get("month") or "").split("-")
        return datetime.date(int(y), int(m), 1)
    except (ValueError, TypeError):
        t = timezone.localdate()
        return t.replace(day=1)


def lop_from_attendance(user, first):
    """Days with no check-in, no approved leave and not a Sunday, up to yesterday."""
    last = first.replace(day=calendar.monthrange(first.year, first.month)[1])
    today = timezone.localdate()
    days = {a.date: a for a in Attendance.objects.filter(user=user, date__gte=first, date__lte=last)}
    leave = att._leave_days([user.id], first, last)
    n, d = 0, first
    while d <= min(last, today):
        if att.day_status(days.get(d), leave.get((user.id, d)), d, today) == "absent":
            n += 1
        d += datetime.timedelta(days=1)
    return Decimal(n)


def work_out(profile, rates, first, lop, bonus=ZERO, other=ZERO, advance=ZERO, prof_tax=None):
    """All the money figures of one payslip.  Pay is cut by the loss-of-pay days out of the days of the month."""
    dim = calendar.monthrange(first.year, first.month)[1]
    rates = type("R", (), {k: Decimal(str(getattr(rates, k))) for k in ("pf_employee_pct", "pf_employer_pct", "pf_wage_ceiling", "esi_employee_pct", "esi_employer_pct", "esi_gross_limit")})
    ratio = max(ZERO, Decimal(dim) - lop) / Decimal(dim)
    basic, allow = _r(Decimal(str(profile.basic)) * ratio), _r(Decimal(str(profile.allowances)) * ratio)
    earned = basic + allow
    gross = earned + bonus
    pf_e = pf_r = esi_e = esi_r = ZERO
    if profile.pf_applicable:
        wage = min(basic, rates.pf_wage_ceiling)
        pf_e, pf_r = _r(wage * rates.pf_employee_pct / 100), _r(wage * rates.pf_employer_pct / 100)
    if profile.esi_applicable and (Decimal(str(profile.basic)) + Decimal(str(profile.allowances))) <= rates.esi_gross_limit:
        esi_e = (earned * rates.esi_employee_pct / 100).quantize(Decimal("1"), rounding=ROUND_CEILING)      # ESI is rounded up to the next rupee
        esi_r = (earned * rates.esi_employer_pct / 100).quantize(Decimal("1"), rounding=ROUND_CEILING)
    pt = profile.professional_tax if prof_tax is None else prof_tax
    net = gross - pf_e - esi_e - pt - advance - other
    return {"days_in_month": dim, "basic": basic, "allowances": allow, "bonus": bonus, "gross": gross, "pf_employee": pf_e, "pf_employer": pf_r,
            "esi_employee": esi_e, "esi_employer": esi_r, "professional_tax": pt, "advance_deduction": advance, "other_deduction": other, "net": net}


def _auto_advance(user):
    """The monthly part of the advances still open."""
    total = ZERO
    for a in Advance.objects.filter(user=user):
        if a.balance > 0:
            total += min(a.monthly_deduction, a.balance)
    return total


def _deny(request):
    messages.error(request, "Payroll is only for the director and the accountant.")
    return redirect("home")


def payroll(request):
    if not payroll_access(request.user):
        return _deny(request)
    first = month_of(request)
    rates = PayrollSettings.get()
    profiles = list(SalaryProfile.objects.filter(active=True, user__is_active=True).select_related("user"))
    profiles.sort(key=lambda p: _name(p.user).lower())
    slips = {s.user_id: s for s in Payslip.objects.filter(month=first)}
    rows = []
    tot = {"gross": ZERO, "ded": ZERO, "net": ZERO, "pf_er": ZERO, "esi_er": ZERO}
    for p in profiles:
        s = slips.get(p.user_id)
        if s is None:                                          # a preview only; it is saved when "Calculate" is pressed
            lop = lop_from_attendance(p.user, first)
            f = work_out(p, rates, first, lop, advance=_auto_advance(p.user))
            s = Payslip(user=p.user, month=first, lop_days=lop, **f)
            saved = False
        else:
            saved = True
        ded = s.pf_employee + s.esi_employee + s.professional_tax + s.advance_deduction + s.other_deduction
        rows.append({"p": p, "s": s, "name": _name(p.user), "saved": saved, "ded": ded})
        tot["gross"] += s.gross
        tot["ded"] += ded
        tot["net"] += s.net
        tot["pf_er"] += s.pf_employer
        tot["esi_er"] += s.esi_employer
    missing = [u for u in get_user_model().objects.filter(is_active=True) if not hasattr(u, "salary_profile")]
    last = first.replace(day=calendar.monthrange(first.year, first.month)[1])
    return render(request, "portal/payroll.html", {"rows": rows, "tot": tot, "month": first, "month_key": first.strftime("%Y-%m"), "missing": missing,
                  "prev_month": (first - datetime.timedelta(days=1)).strftime("%Y-%m"), "next_month": (last + datetime.timedelta(days=1)).strftime("%Y-%m"),
                  "unsaved": any(not r["saved"] for r in rows), "all_paid": bool(rows) and all(r["saved"] and r["s"].paid for r in rows)})


@require_POST
def calculate(request):
    """Save (or refresh) the payslips of the month.  A slip that is already paid is never changed."""
    if not payroll_access(request.user):
        return _deny(request)
    first = month_of(request)
    rates = PayrollSettings.get()
    n = 0
    for p in SalaryProfile.objects.filter(active=True, user__is_active=True).select_related("user"):
        s = Payslip.objects.filter(user=p.user, month=first).first()
        if s and s.paid:
            continue
        if s:
            f = work_out(p, rates, first, s.lop_days, s.bonus, s.other_deduction, s.advance_deduction, s.professional_tax)
            for k, v in f.items():
                setattr(s, k, v)
        else:
            lop = lop_from_attendance(p.user, first)
            f = work_out(p, rates, first, lop, advance=_auto_advance(p.user))
            s = Payslip(user=p.user, month=first, lop_days=lop, **f)
        s.save()
        n += 1
    messages.success(request, "%d payslips calculated for %s." % (n, first.strftime("%B %Y")))
    return redirect("/payroll/?month=" + first.strftime("%Y-%m"))


@require_POST
def slip_edit(request, pk):
    if not payroll_access(request.user):
        return _deny(request)
    s = get_object_or_404(Payslip, pk=pk)
    back = redirect("/payroll/?month=" + s.month.strftime("%Y-%m"))
    if s.paid:
        messages.error(request, "This payslip is already paid and cannot be changed.")
        return back
    P = request.POST
    p = SalaryProfile.objects.filter(user=s.user).first()
    if not p:
        return back
    lop = min(_d(P.get("lop_days"), s.lop_days), Decimal(s.days_in_month))
    f = work_out(p, PayrollSettings.get(), s.month, max(ZERO, lop), _d(P.get("bonus")), _d(P.get("other_deduction")), _d(P.get("advance_deduction")), _d(P.get("professional_tax"), p.professional_tax))
    for k, v in f.items():
        setattr(s, k, v)
    s.lop_days = max(ZERO, lop)
    s.note = (P.get("note") or "").strip()[:200]
    s.save()
    messages.success(request, "%s: saved. Net pay %s." % (_name(s.user), s.net))
    return back


@require_POST
def slip_paid(request, pk):
    if not payroll_access(request.user):
        return _deny(request)
    s = get_object_or_404(Payslip, pk=pk)
    if not s.paid:
        s.paid, s.paid_on = True, timezone.localdate()
        s.save(update_fields=["paid", "paid_on"])
        left = s.advance_deduction                                 # the part taken back from this salary goes against the oldest open advances
        for a in Advance.objects.filter(user=s.user).order_by("date", "id"):
            if left <= 0:
                break
            take = min(left, a.balance)
            if take > 0:
                a.recovered += take
                a.save(update_fields=["recovered"])
                left -= take
        messages.success(request, "%s marked as paid." % _name(s.user))
    return redirect("/payroll/?month=" + s.month.strftime("%Y-%m"))


def salary(request):
    if not payroll_access(request.user):
        return _deny(request)
    users = sorted(get_user_model().objects.filter(is_active=True), key=lambda u: _name(u).lower())
    profiles = {p.user_id: p for p in SalaryProfile.objects.all()}
    rows = [{"u": u, "name": _name(u), "p": profiles.get(u.id)} for u in users]
    return render(request, "portal/payroll_salary.html", {"rows": rows, "rates": PayrollSettings.get(), "advances": Advance.objects.select_related("user").filter(user__is_active=True)[:60]})


@require_POST
def salary_save(request, uid):
    if not payroll_access(request.user):
        return _deny(request)
    u = get_object_or_404(get_user_model(), pk=uid)
    P = request.POST
    p, _ = SalaryProfile.objects.get_or_create(user=u)
    p.basic, p.allowances, p.professional_tax = _d(P.get("basic")), _d(P.get("allowances")), _d(P.get("professional_tax"))
    p.pf_applicable, p.esi_applicable, p.active = P.get("pf") == "1", P.get("esi") == "1", P.get("active") == "1"
    try:
        p.joined_on = datetime.date.fromisoformat(P.get("joined_on") or "")
    except ValueError:
        p.joined_on = None
    p.save()
    messages.success(request, "Salary of %s saved." % _name(u))
    return redirect("payroll_salary")


@require_POST
def rates_save(request):
    if not payroll_access(request.user):
        return _deny(request)
    r, P = PayrollSettings.get(), request.POST
    for f in ("pf_employee_pct", "pf_employer_pct", "pf_wage_ceiling", "esi_employee_pct", "esi_employer_pct", "esi_gross_limit"):
        setattr(r, f, _d(P.get(f), getattr(r, f)))
    r.save()
    messages.success(request, "Rates saved.")
    return redirect("payroll_salary")


@require_POST
def advance_add(request):
    if not payroll_access(request.user):
        return _deny(request)
    P = request.POST
    u = get_user_model().objects.filter(pk=P.get("user") if (P.get("user") or "").isdigit() else 0).first()
    amt = _d(P.get("amount"))
    if not u or amt <= 0:
        messages.error(request, "Choose the person and the amount.")
        return redirect("payroll_salary")
    Advance.objects.create(user=u, amount=amt, monthly_deduction=_d(P.get("monthly_deduction")), note=(P.get("note") or "").strip()[:200])
    messages.success(request, "Advance of %s added for %s." % (amt, _name(u)))
    return redirect("payroll_salary")


def slip(request, pk):
    s = get_object_or_404(Payslip.objects.select_related("user"), pk=pk)
    if not (payroll_access(request.user) or (s.user_id == request.user.id and s.paid)):
        return _deny(request)
    return render(request, "portal/payslip.html", {"s": s, "name": _name(s.user), "deductions": s.pf_employee + s.esi_employee + s.professional_tax + s.advance_deduction + s.other_deduction,
                                                   "earned": s.basic + s.allowances})


def my_slips(request):
    """Everybody sees only his own paid payslips."""
    return render(request, "portal/payroll_mine.html", {"slips": Payslip.objects.filter(user=request.user, paid=True)[:24]})


def sheet_csv(request):
    if not payroll_access(request.user):
        return HttpResponse(status=403)
    first = month_of(request)
    resp = HttpResponse(content_type="text/csv")
    resp["Content-Disposition"] = 'attachment; filename="payroll-%s.csv"' % first.strftime("%Y-%m")
    w = csv.writer(resp)
    w.writerow(["Name", "Days in month", "LOP days", "Basic", "Allowances", "Bonus", "Gross", "PF (employee)", "ESI (employee)", "Professional tax", "Advance", "Other deduction",
                "Net pay", "PF (employer)", "ESI (employer)", "Paid"])
    for s in Payslip.objects.filter(month=first).select_related("user"):
        w.writerow([_name(s.user), s.days_in_month, s.lop_days, s.basic, s.allowances, s.bonus, s.gross, s.pf_employee, s.esi_employee, s.professional_tax, s.advance_deduction,
                    s.other_deduction, s.net, s.pf_employer, s.esi_employer, "Yes" if s.paid else "No"])
    return resp
