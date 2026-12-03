"""Everything about the company, for the few people allowed to ask the bot about money and performance.
Only admin, Imran, Rijul, Fousan and Siraj are given this; everybody else gets the lead / task data only."""
import datetime
import logging
from collections import defaultdict

from django.db.models import Count, Sum
from django.utils import timezone

log = logging.getLogger(__name__)

ALLOWED = {"admin", "imran", "rijul", "fousan", "fouzan", "siraj"}          # username or first name, any capitals; the superuser login counts as admin


def allowed(user):
    if not getattr(user, "is_authenticated", False):
        return False
    if user.is_superuser:
        return True
    names = {(user.username or "").strip().lower(), (user.first_name or "").strip().lower()}
    return bool(names & ALLOWED)


def _inr(v):
    try:
        return "{:,.0f}".format(float(v or 0))
    except Exception:
        return "0"


def _months(today, n=6):
    out, y, m = [], today.year, today.month
    for _ in range(n):
        out.append((y, m))
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    return out[::-1]


def _section(title, fn, out):
    try:
        lines = fn()
        if lines:
            out.append("== %s ==" % title)
            out.extend(lines)
            out.append("")
    except Exception:
        log.exception("company snapshot section failed: %s", title)


def snapshot():
    """A text picture of the whole company (sales, money in, money out, projects, weekly trend) for the bot to answer from."""
    from .models import Collection, Lead, LeadEvent, Payment, ProjectWork
    today = timezone.localdate()
    out = ["Today is %s." % today.isoformat()]

    def money_in():
        cols = list(Collection.objects.all())
        net, got = sum(c.net_value for c in cols), sum(c.received for c in cols)
        lines = ["All projects in the payment sheet: %d. Deal value (after discount) Rs %s, received Rs %s, still to collect Rs %s." % (len(cols), _inr(net), _inr(got), _inr(net - got))]
        by = defaultdict(float)
        for p in Payment.objects.filter(confirmed=True, date__isnull=False):
            by[(p.date.year, p.date.month)] += float(p.amount)
        lines.append("Money received per month (confirmed payments, newest last): " + ", ".join("%04d-%02d: Rs %s" % (y, m, _inr(by.get((y, m), 0))) for y, m in _months(today)))
        waiting = Payment.objects.filter(confirmed=False)
        lines.append("Payments typed but not yet confirmed by Accounts: %d, Rs %s" % (waiting.count(), _inr(sum(p.amount for p in waiting))))
        per = defaultdict(lambda: [0, 0.0, 0.0])
        for c in cols:
            r = per[c.sales_name or "-"]
            r[0] += 1
            r[1] += float(c.net_value)
            r[2] += float(c.received)
        lines.append("Per sales person (projects, deal value, received, balance): " + "; ".join(
            "%s: %d, Rs %s, Rs %s, Rs %s" % (k, v[0], _inr(v[1]), _inr(v[2]), _inr(v[1] - v[2])) for k, v in sorted(per.items(), key=lambda kv: -kv[1][1])[:15]))
        late = sorted((c for c in cols if c.balance > 0), key=lambda c: -c.balance)[:10]
        lines.append("Largest balances: " + "; ".join("%s Rs %s" % (c.customer, _inr(c.balance)) for c in late))
        return lines

    def money_out():
        from finance.models import Invoice
        invs = list(Invoice.objects.select_related("vendor"))
        owed = [i for i in invs if i.balance > 0]
        lines = ["Supplier invoices: %d in all, %d still unpaid, Rs %s owed to suppliers." % (len(invs), len(owed), _inr(sum(i.balance for i in owed)))]
        by = defaultdict(float)
        for i in owed:
            by[i.vendor.name] += float(i.balance)
        lines.append("Owed per supplier: " + "; ".join("%s Rs %s" % (k, _inr(v)) for k, v in sorted(by.items(), key=lambda kv: -kv[1])[:10]))
        return lines

    def projects():
        works = list(ProjectWork.objects.all())
        done = [w for w in works if w.commission_date]
        live = [w for w in works if not w.commission_date]
        lines = ["Projects: %d in all, %d commissioned, %d in progress, %d not yet handed over after commissioning." % (len(works), len(done), len(live), sum(1 for w in done if not w.handover))]
        per = defaultdict(int)
        for w in done:
            per[(w.commission_date.year, w.commission_date.month)] += 1
        lines.append("Projects commissioned per month: " + ", ".join("%04d-%02d: %d" % (y, m, per.get((y, m), 0)) for y, m in _months(today)))
        lines.append("kW commissioned in all: %s" % _inr(sum(float(w.kw or 0) for w in done)))
        return lines

    def weekly():
        lines = []
        start = today - datetime.timedelta(weeks=8)
        weeks = [(start + datetime.timedelta(weeks=i)) for i in range(8)]
        def bucket(dt):
            d = timezone.localtime(dt).date() if hasattr(dt, "hour") else dt
            i = (d - start).days // 7
            return i if 0 <= i < 8 else None
        new, won, quoted, called = [0] * 8, [0] * 8, [0] * 8, [0] * 8
        for l in Lead.objects.filter(created_at__date__gte=start).only("created_at"):
            b = bucket(l.created_at)
            if b is not None:
                new[b] += 1
        for e in LeadEvent.objects.filter(created_at__date__gte=start, kind__in=("won", "quoted", "call")).only("created_at", "kind"):
            b = bucket(e.created_at)
            if b is not None:
                {"won": won, "quoted": quoted, "call": called}[e.kind][b] += 1
        head = "week starting " + ", ".join(w.strftime("%d %b") for w in weeks)
        lines.append("Weekly (%s):" % head)
        lines.append("New leads: " + ", ".join(map(str, new)))
        lines.append("Calls logged: " + ", ".join(map(str, called)))
        lines.append("Quotations made: " + ", ".join(map(str, quoted)))
        lines.append("Leads won: " + ", ".join(map(str, won)))
        return lines

    def sales():
        from . import ai_summary
        a = ai_summary.facts(7)
        b = ai_summary.facts(30)
        return ["Last 7 days:", a, "", "Last 30 days:", b]

    _section("MONEY IN (customers)", money_in, out)
    _section("MONEY OUT (suppliers)", money_out, out)
    _section("PROJECTS", projects, out)
    _section("WEEKLY TREND (sales activity)", weekly, out)
    _section("SALES PIPELINE SUMMARY", sales, out)
    text = "\n".join(out)
    return text[:14000]


COMPANY_RULES = """The person asking may see the whole company including money, so you may answer about sales, money in, money out, projects and trends from the "Company data" below.
When asked how the company is doing, why something is falling, or what to improve: compare the numbers you are given (this week against earlier weeks, this month against earlier months), name the biggest changes first, give the likely cause the numbers support, and then the 3 most useful things to fix. Never invent a number, a reason or a name that is not in the data; say what the data cannot show."""
