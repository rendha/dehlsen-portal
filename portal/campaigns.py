"""Campaigns: where our leads come from (an Instagram ad, a newspaper notice, a hoarding in one town, an exhibition ...).
A lead names its campaign (lead form); this page shows, per campaign, the leads it brought, how far they went, what was won and what each cost."""
import datetime
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from .models import Campaign, Lead


def resolve(raw):
    """-> the Campaign for a name typed on the lead form (the same name in other capitals/spacing is the same campaign; a new name is added), or None."""
    name = " ".join((raw or "").split())[:120]
    if not name:
        return None
    found = next((c for c in Campaign.objects.all() if c.name.casefold() == name.casefold()), None)
    if found:
        if not found.active:
            found.active = True
            found.save(update_fields=["active"])
        return found
    return Campaign.objects.create(name=name, start_date=timezone.localdate())


def names():
    return list(Campaign.objects.filter(active=True).values_list("name", flat=True))


def _allowed(request):
    from . import views, viewmode
    return views._is_lead_head(request.user) and not viewmode.mine_mode(request)


def _money(n):
    try:
        from quotations import dashboard_stats as s
        return "Rs " + s.indian(n)
    except Exception:
        return "Rs %s" % int(n)


def _stats(campaign_ids=None):
    """-> {campaign id: numbers}.  Quoted = a quotation exists; Won = the lead is confirmed."""
    from . import views
    qs = Lead.objects.exclude(campaign__isnull=True).select_related("campaign").prefetch_related("events")
    if campaign_ids is not None:
        qs = qs.filter(campaign_id__in=campaign_ids)
    items = views._attach_stages(list(qs))
    out = {}
    for l in items:
        r = out.setdefault(l.campaign_id, {"leads": 0, "called": 0, "visited": 0, "quoted": 0, "won": 0, "lost": 0, "open": 0, "value": Decimal(0)})
        kinds = {e.kind for e in l.events.all()}
        r["leads"] += 1
        r["called"] += 1 if "call" in kinds else 0
        r["visited"] += 1 if kinds & {"visit", "site"} else 0
        r["quoted"] += 1 if l.stage in ("quoted", "waiting", "confirmed") or l.quote else 0
        if l.stage == "confirmed":
            r["won"] += 1
            r["value"] += l.won_amount if l.won_amount is not None else (l.quote_amount or 0)
        elif l.stage == "lost":
            r["lost"] += 1
        else:
            r["open"] += 1
    return out


def campaign_list(request):
    if not _allowed(request):
        return redirect("sales_home")
    stats = _stats()
    rows, tot = [], {"leads": 0, "won": 0, "value": Decimal(0), "spent": Decimal(0)}
    for c in Campaign.objects.all():
        r = stats.get(c.id) or {"leads": 0, "called": 0, "visited": 0, "quoted": 0, "won": 0, "lost": 0, "open": 0, "value": Decimal(0)}
        row = dict(r, c=c, value_text=_money(r["value"]) if r["value"] else "-", spent_text=_money(c.spent) if c.spent else "-",
                   per_lead=_money(c.spent / r["leads"]) if c.spent and r["leads"] else "-",
                   per_won=_money(c.spent / r["won"]) if c.spent and r["won"] else "-",
                   win_pct=("%d%%" % round(r["won"] * 100 / r["leads"])) if r["leads"] else "-")
        rows.append(row)
        tot["leads"] += r["leads"]
        tot["won"] += r["won"]
        tot["value"] += r["value"]
        tot["spent"] += c.spent or 0
    tot_text = {"value": _money(tot["value"]) if tot["value"] else "-", "spent": _money(tot["spent"]) if tot["spent"] else "-",
                "per_lead": _money(tot["spent"] / tot["leads"]) if tot["spent"] and tot["leads"] else "-"}
    return render(request, "portal/campaigns.html", {"rows": rows, "tot": tot, "tot_text": tot_text})


def campaign_form(request, pk=None):
    if not _allowed(request):
        return redirect("sales_home")
    obj = get_object_or_404(Campaign, pk=pk) if pk else None
    error = ""
    v = {"name": obj.name if obj else "", "channel": obj.channel if obj else "instagram", "place": obj.place if obj else "",
         "start_date": obj.start_date.isoformat() if obj and obj.start_date else timezone.localdate().isoformat(),
         "end_date": obj.end_date.isoformat() if obj and obj.end_date else "", "spent": str(obj.spent if obj else "") if (obj and obj.spent) else "",
         "notes": obj.notes if obj else "", "active": "1" if (obj.active if obj else True) else ""}
    if request.method == "POST":
        v = {k: request.POST.get(k, "").strip() for k in v}
        name = " ".join(v["name"].split())[:120]
        clash = next((c for c in Campaign.objects.all() if c.name.casefold() == name.casefold() and (obj is None or c.pk != obj.pk)), None)
        try:
            spent = Decimal(v["spent"].replace(",", "") or "0")
            if spent < 0:
                raise InvalidOperation
        except InvalidOperation:
            spent, error = Decimal(0), "Money spent must be a number, like 15000."
        start, end = _date(v["start_date"]), _date(v["end_date"])
        if not error:
            if not name:
                error = "Type the campaign's name."
            elif clash:
                error = "There is already a campaign called %s." % clash.name
            elif v["channel"] not in dict(Campaign.CHANNELS):
                error = "Choose where the campaign ran."
            elif start and end and end < start:
                error = "The end date is before the start date."
        if not error:
            obj = obj or Campaign()
            obj.name, obj.channel, obj.place, obj.start_date, obj.end_date = name, v["channel"], v["place"][:150], start, end
            obj.spent, obj.notes, obj.active = spent, v["notes"][:300], bool(v["active"])
            obj.save()
            messages.success(request, "Campaign saved.")
            return redirect("campaign_list")
    return render(request, "portal/campaign_form.html", {"v": v, "error": error, "obj": obj, "channels": Campaign.CHANNELS})


def _date(text):
    try:
        return datetime.date.fromisoformat(text) if text else None
    except ValueError:
        return None
