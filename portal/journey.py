"""The journey of one project, newest first: the lead and who it was given to, the site visit and site details, the material list, purchases and
delivery, payments, the stage ticks and the KSEB steps.  Everything is read from records that already exist; the stage ticks are logged from now on."""
import datetime
import re

from django.urls import reverse
from django.utils import timezone

from .models import Lead, ProjectEvent, Task


def _when(x):
    """datetime or date -> a naive local datetime for sorting, and whether it has a clock time."""
    if isinstance(x, datetime.datetime):
        if timezone.is_aware(x):
            x = timezone.localtime(x).replace(tzinfo=None)
        return x, True
    return datetime.datetime.combine(x, datetime.time(12, 0)), False


def _name(u):
    return ((u.get_full_name() or u.get_username()) if u else "").split(" ")[0]


def _digits(p):
    return re.sub(r"\D", "", p or "")[-10:]


def lead_of(w):
    qid = w.quotation_id or (w.collection.quotation_id if w.collection_id else None)
    lead = Lead.objects.filter(quotation_id=qid).first() if qid else None
    d = _digits(w.phone)
    if not lead and len(d) == 10:
        for pk, ph in Lead.objects.exclude(phone="").values_list("id", "phone"):
            if _digits(ph) == d:
                lead = Lead.objects.get(pk=pk)
                break
    return lead


def store_customer_of(w):
    try:
        from store.models import Customer
    except Exception:
        return None
    qid = w.quotation_id or (w.collection.quotation_id if w.collection_id else None)
    c = Customer.objects.filter(quotation_id=qid).first() if qid else None
    return c or Customer.objects.filter(name__iexact=w.name).first()


def _stage_detail(w, text, sc):
    """The details that belong to one stage line of the journey (what was added at that step)."""
    t = (text or "").lower()
    money = lambda a, b: [("Amount", ("Rs {:,.0f}".format(a)) if a else ""), ("Paid so far", ("Rs {:,.0f}".format(b)) if b else "")]
    if t.startswith("status"):
        return [("Status", w.work_status), ("Remarks", w.remarks)]
    if t.startswith("ksbe") or t.startswith("kseb"):
        return []
    serials = ", ".join(x.strip() for x in (w.panel_serials or "").replace("\n", ",").split(",") if x.strip())
    store_names = []
    if sc is not None:
        group = "bos" if "bos" in t else ("inverter" if "inverter" in t else ("panel" if "panel" in t else ""))
        for l in sc.lines.all():
            if group and l.store_status == "done" and (l.group == "bos" if group == "bos" else group in (l.name or "").lower()):
                store_names.append(l.name)
    items = [("Issued by the store", ", ".join(store_names[:12]))] if store_names else []
    if "earthing" in t:
        lead = lead_of(w)
        site = getattr(lead, "site", None) if lead else None
        return [("Earth rod position", getattr(site, "earth_rod_position", "") if site else "")]
    if "inverter programming" in t:
        return [("Programming notes", w.programming_notes), ("Wi-Fi", {True: "Connected", False: "Not connected"}.get(w.wifi, "")), ("Inverter", w.inverter_model or w.inverter_make)]
    if "inverter" in t:
        return items + [("Make", w.inverter_make), ("Model", w.inverter_model), ("Phase", w.inverter_phase), ("AC capacity", ("%s kW" % w.ac_kw) if w.ac_kw else ""), ("Serial", w.inverter_serial)]
    if "panel mount" in t:
        return [("Roof type", w.roof_type), ("Panels", str(w.panel_count or ""))]
    if "panel" in t:
        return items + [("Make", w.panel_make), ("Wattage", ("%s Wp" % w.panel_wp) if w.panel_wp else ""), ("Number of panels", str(w.panel_count or "")), ("Serial numbers", serials)]
    if "bos" in t:
        return items
    if "electrical" in t:
        return [("Contractor", w.electrical_contractor)] + money(w.electrical_amount, w.electrical_paid)
    if "structure" in t:
        return [("Contractor", w.structure_contractor), ("Estimated by", w.structure_estimation)] + money(w.structure_amount, w.structure_paid)
    if "meter" in t:
        return [("Net meter make", w.net_meter_make), ("Net meter serial", w.net_meter_serial), ("Energy meter make", w.energy_meter_make), ("Energy meter serial", w.energy_meter_serial)]
    if "design" in t:
        return [("DC capacity", ("%s kWp" % w.dc_kwp) if w.dc_kwp else ""), ("AC capacity", ("%s kW" % w.ac_kw) if w.ac_kw else ""), ("Panel wattage", ("%s Wp" % w.panel_wp) if w.panel_wp else "")]
    if "site estimation" in t:
        return [("Estimated by", w.estimator), ("Structure estimation", w.structure_estimation), ("Roof type", w.roof_type)]
    if "testing" in t:
        return [("Status", w.work_status), ("Wi-Fi", {True: "Connected", False: "Not connected"}.get(w.wifi, ""))]
    return []


def build(w):
    """-> (events newest first, summary lines).  An event: {"at": datetime, "clock": bool, "kind": icon word, "text": str, "who": str}"""
    ev, summary = [], []

    def add(x, kind, text, who="", url="", detail=None):
        if not x:
            return
        at, clock = _when(x)
        ev.append({"at": at, "clock": clock, "kind": kind, "text": text, "who": who, "url": url, "detail": [(a, b) for a, b in (detail or []) if b]})

    lead = lead_of(w)
    if lead:
        if not any(e.kind == "won" for e in lead.events.all()):
            add(lead.created_at, "lead", "Lead entered%s" % ((" - " + lead.area) if lead.area else ""), _name(lead.entered_by))
            if lead.assigned_to:
                add(lead.created_at, "lead", "Given to %s%s" % (_name(lead.assigned_to), (" and " + _name(lead.assigned_to2)) if lead.assigned_to2 else ""), "")
        lead_url = reverse("leads") + "#l%d" % lead.pk
        evs = list(lead.events.select_related("by").all())
        won = next((e for e in evs if e.kind == "won"), None)
        if won:                                            # up to Won the story is on the lead page; the journey carries on from Won
            before = [e for e in evs if e.created_at < won.created_at]
            add(won.created_at, "lead", "Lead won - %d earlier step%s are on the lead page" % (len(before), "" if len(before) == 1 else "s"), "", lead_url)
            evs = [e for e in evs if e.created_at >= won.created_at]
        for e in evs:
            url = ""
            if e.kind == "quoted" and lead.quotation_id:
                url = "/sales/quotation/%d/" % lead.quotation_id
            elif e.kind in ("visit", "site"):
                url = reverse("lead_site", args=[lead.pk])
            add(e.created_at, "lead", e.text[:200], _name(e.by), url or lead_url)
        for t in Task.objects.filter(details__contains="[lead:%d:" % lead.pk).select_related("assigned_to", "task_type"):
            if won and t.created_at < won.created_at:
                continue
            what = t.task_type.name.lower()
            add(t.created_at, "task", "%s task given to %s (due %s)" % (what.capitalize(), _name(t.assigned_to), t.due_date.strftime("%d %b")), "")
            if t.done and t.done_at:
                add(t.done_at, "task", "%s task finished" % what.capitalize(), _name(t.assigned_to))
        site = getattr(lead, "site", None) if hasattr(lead, "site") else None
        try:
            site = lead.site
        except Exception:
            site = None
        if site:
            from .models import SitePhoto
            n_ph = SitePhoto.objects.filter(lead=lead).exclude(caption__in=["Electricity bill"]).count()
            add(site.updated_at, "site", "Site details entered (roof %s x %s)" % (site.roof_length or "-", site.roof_width or "-"), _name(site.updated_by),
                reverse("lead_site", args=[lead.pk]),
                [("Roof length", site.roof_length), ("Roof width", site.roof_width), ("Roof / plant layout", site.roof_layout), ("Inverter position", site.inverter_position),
                 ("ACDB position", site.acdb_position), ("DCDB position", site.dcdb_position), ("Earth rod position", site.earth_rod_position),
                 ("Cable laying", site.cable_laying), ("Meter position", site.meter_position), ("Photos", ("%d saved" % n_ph) if n_ph else "")])
    def _v(x):
        return x.strftime("%d %b %Y") if hasattr(x, "strftime") else (x or "")

    cust = [("Customer", w.name), ("Phone", w.phone), ("Alternate phone", w.alt_phone), ("Email", w.email), ("Place", w.location), ("Site address", w.site_address),
            ("District", w.district), ("Pincode", w.pincode), ("Google Maps", w.map_link), ("Size", ("%s kW" % w.kw) if w.kw else ""), ("System", w.system),
            ("Panel", w.panel_make), ("Inverter", w.inverter_make or w.inverter_model), ("Sales person", w.sales_person), ("Site in-charge", w.engineer), ("Booked on", _v(w.booking_date))]
    add(w.booking_date, "project", "Booked", "", "", cust)
    add(w.invoice_date, "project", "Invoice raised" + ((" " + w.invoice_no) if w.invoice_no else ""), "", "",
        [("Invoice no.", w.invoice_no), ("Invoice date", _v(w.invoice_date)), ("Invoice value", ("Rs {:,.0f}".format(w.invoice_value)) if w.invoice_value else "")])
    serials = [x.strip() for x in (w.panel_serials or "").replace("\n", ",").split(",") if x.strip()]
    add(w.handover_date, "project", "Documents handed over to the customer", "", "",
        [("Handed over on", _v(w.handover_date)), ("Handed over by", w.handed_over_by), ("Note", w.handover_note), ("Panels", str(w.panel_count or len(serials) or "")),
         ("Panel serials", ", ".join(serials)), ("Inverter serial", w.inverter_serial), ("Energy meter serial", w.energy_meter_serial), ("Net meter serial", w.net_meter_serial),
         ("Panel warranty", ("%s years" % w.panel_warranty_yrs) if w.panel_warranty_yrs else ""), ("Inverter warranty", ("%s years" % w.inverter_warranty_yrs) if w.inverter_warranty_yrs else "")])
    for key, label in w.KSEB_STEPS:
        d = None
        if key == "feasibility":
            d = w.feasibility_date
        elif key == "commissioning":
            d = w.commission_date
        else:
            try:
                d = datetime.date.fromisoformat((w.kseb or {}).get(key) or "")
            except ValueError:
                d = None
        add(d, "kseb", "KSEB: " + re.sub(r"^\d+\s*", "", label), "", "",
            [("Date", _v(d)), ("KSEB consumer no.", w.kseb_consumer_no), ("Application no.", w.kseb_ref or w.arn), ("Scheme", w.scheme), ("Registration receipt", w.reg_receipt),
             ("Documents", w.docs_status), ("Inspection", w.inspection_status), ("Subsidy", w.subsidy_status), ("Note", w.kseb_notes)])
    # material list, purchases, delivery
    sc = store_customer_of(w)
    if sc:
        add(sc.created_at, "store", "Material list prepared")
        add(sc.sent_at, "store", "Material list sent to the store")
        lines = list(sc.lines.all())
        if lines and not w.commissioned and all(l.store_status == "done" for l in lines):      # the store has issued everything = material dispatched (stamped the first time it is seen)
            if not ProjectEvent.objects.filter(work=w, text__startswith="Material dispatched").exists():
                ProjectEvent.objects.create(work=w, by=None, text="Material dispatched - all %d items issued by the store" % len(lines))
        if lines:
            done = sum(1 for l in lines if l.store_status == "done")
            summary.append("Material: %d of %d items ready at the store" % (done, len(lines)))
        for p in sc.purchases.select_related("supplier").all():
            det = [("Supplier", str(p.supplier)), ("Invoice no.", p.invoice_no), ("Bill amount", "Rs {:,.0f}".format(p.amount)), ("Ordered on", p.ordered_on.strftime("%d %b %Y")),
                   ("Expected on", p.expected_on.strftime("%d %b %Y") if p.expected_on else ""), ("Received on", p.received_on.strftime("%d %b %Y") if p.received_on else ""), ("Note", p.note)]
            add(p.ordered_on, "buy", "Purchased: %s from %s" % (p.description[:80], p.supplier), p.created_by, "", det)
            if p.received_on:
                add(p.received_on, "buy", "Received: %s" % p.description[:80], "", "", det)
            elif p.expected_on:
                summary.append("Waiting for %s (expected %s)" % (p.description[:50], p.expected_on.strftime("%d %b")))
    if w.material_dispatched:
        summary.append("Material dispatched to the site")
    # payments
    if w.collection_id:
        for p in w.collection.payments.filter(confirmed=True):
            add(p.date or p.created_at, "money", "Received Rs %s (%s)" % ("{:,.0f}".format(p.amount), p.get_stage_display()), "", "",
                [("Stage", p.get_stage_display()), ("Note", p.note), ("Entered by", _name(p.entered_by))])
    # the stage ticks logged by the project people
    for pe in ProjectEvent.objects.filter(work=w).select_related("by"):
        add(pe.created_at, "work", pe.text, _name(pe.by), "", _stage_detail(w, pe.text, sc))
    ev.sort(key=lambda e: e["at"], reverse=True)
    return ev, summary, due_of(w, lead)


def due_of(w, lead):
    """What is waiting now, like a workflow: the lead's open dates, site details not entered, the next stage, the next KSEB step, late KSEB clocks."""
    from . import lead_dates, project_work as pw
    today = timezone.localdate()
    due = []
    if lead:
        try:
            for d in lead_dates.status(lead, today):
                if d["state"] != "done":
                    due.append({"state": d["state"], "text": d["text"], "url": reverse("leads") + "#l%d" % lead.pk})
        except Exception:
            pass
        try:
            ready = bool(lead.site and (lead.site.roof_length or lead.site.roof_width))
        except Exception:
            ready = False
        if not ready and not any(e.kind in ("visit", "site") for e in lead.events.all()):
            due.append({"state": "late" if any(e.kind == "won" for e in lead.events.all()) else "ok", "text": "Site details not entered yet", "url": reverse("lead_site", args=[lead.pk])})
    now_key, now_label, nxt = pw.stage_now(w)
    if nxt:
        due.append({"state": "ok", "text": "Next work stage: %s" % nxt, "url": ""})
    try:
        steps, n_done, kn = pw.kseb_steps(w)
        if kn:
            due.append({"state": "ok", "text": "Next KSEB step: %s" % re.sub(r"^\d+\s*", "", kn), "url": ""})
        for c in pw.kseb_clocks(w, today):
            if not c.get("done") and (c.get("late") or c.get("soon")):
                due.append({"state": "late" if c.get("late") else "soon", "text": "%s by %s%s" % (c["label"], c["date"].strftime("%d %b"), " - late" if c.get("late") else ""), "url": ""})
    except Exception:
        pass
    return due
