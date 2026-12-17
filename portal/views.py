import datetime
import json
import os

from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_not_required
from django.contrib import messages
from django.db.models import Q
from django.http import HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.shortcuts import get_object_or_404, redirect, render
from django.templatetags.static import static
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import campaigns, dashboard, notify, payments, sales
from .models import Collection, Payment
from .models import BankLoan, Lead, LeadEvent, SiteDetails, SitePhoto, PushSubscription, Task, TaskType

CACHE_VERSION = "2"            # change when the icons or the offline page change, so phones fetch the new ones


def _periods(periods, director=False):
    """The quarter / year cards: only for the sales people (their place or their own target) and the directors, nobody else."""
    if director or any(p["mine"] for p in periods):
        return periods
    return []


def _is_director(user):
    profile = getattr(user, "portal_profile", None)
    return bool(user.is_superuser or (profile and profile.director))


LEAD_HEADS = {"hudha", "fousan", "imran", "rijul"}      # these four see everybody's leads


def _is_lead_head(user):
    names = {(user.get_username() or "").lower(), (user.first_name or "").lower()}
    return bool(user.is_superuser or names & LEAD_HEADS)


def _person(user):
    return user.get_full_name() or user.get_username()


def leads(request):
    """Leads.  Heads see a table per person (Hot / Medium / Cold counts) and can click a count to see those leads;
    everybody else sees the leads he entered or was given."""
    from . import viewmode
    head = _is_lead_head(request.user) and not viewmode.mine_mode(request)       # a director in My view sees only his own leads
    by = "assigned" if request.GET.get("by") == "assigned" else "entered"
    field = "assigned_to_id" if by == "assigned" else "entered_by_id"
    base = Lead.objects.select_related("entered_by", "assigned_to", "assigned_to2", "site", "loan", "campaign", "call_who", "site_who", "quote_who", "follow_who").prefetch_related("events__by")
    who = request.GET.get("who", "")
    prio = request.GET.get("p", "")
    if prio not in ("hot", "medium", "cold"):
        prio = ""
    res = request.GET.get("res") if request.GET.get("res") in ("won", "lost") else ""      # Won / Lost filter
    show_done = request.GET.get("done") == "1" or bool(res)
    summary = []
    if head:
        open_leads = list(base.filter(done=False))
        table = {}
        for l in open_leads:
            owners = [l.assigned_to, l.assigned_to2] if by == "assigned" else [l.entered_by]
            for user in owners:
                if user is None:
                    continue
                row = table.setdefault(user.id, {"id": user.id, "name": _person(user), "hot": 0, "medium": 0, "cold": 0, "total": 0})
                row[l.priority] += 1
                row["total"] += 1
        summary = sorted(table.values(), key=lambda r: (-r["hot"], -r["total"], r["name"].lower()))
        totals = {k: sum(r[k] for r in summary) for k in ("hot", "medium", "cold", "total")}
        qs = base.all()
        if who.isdigit():
            qs = qs.filter(Q(assigned_to_id=int(who)) | Q(assigned_to2_id=int(who))) if by == "assigned" else qs.filter(entered_by_id=int(who))
    else:
        totals = None
        qs = base.filter(Q(entered_by=request.user) | Q(assigned_to=request.user) | Q(assigned_to2=request.user))
    if prio:
        qs = qs.filter(priority=prio)
    camp = None
    if request.GET.get("camp", "").isdigit():
        from .models import Campaign
        camp = Campaign.objects.filter(pk=int(request.GET["camp"])).first()
        if camp:
            qs = qs.filter(campaign=camp)
    if request.GET.get("stale") == "1":
        qs = qs.filter(done=False, created_at__lt=timezone.now() - datetime.timedelta(days=7))
    if not show_done:
        qs = qs.filter(done=False)
    order = {"hot": 0, "medium": 1, "cold": 2}
    items = _attach_stages(list(qs))
    if res:
        items = [l for l in items if (l.stage == "confirmed") == (res == "won") and (res == "won" or l.lost or l.stage == "lost")]
    for l in items:
        l.won = l.stage == "confirmed"                 # Won leads go to the bottom, under their own heading
    items = _attach_track(sorted(items, key=lambda l: (l.done, l.won, -l.created_at.timestamp())))      # newest lead first (done and Won ones stay at the bottom)
    who_name = ""
    if who.isdigit() and head:
        u = User.objects.filter(pk=int(who)).first()
        who_name = _person(u) if u else ""
    attention = []
    if head:
        week_ago = timezone.now() - datetime.timedelta(days=7)
        open_all = Lead.objects.filter(done=False)
        stale = open_all.filter(created_at__lt=week_ago).count()
        hot = open_all.filter(priority="hot").count()
        overdue = sum(1 for t in Task.objects.filter(done=False) if t.overdue)
        attention = [
            {"n": stale, "title": "Leads with no follow-up for 7 days", "sub": "Leads · call these customers again", "url": reverse("leads") + "?by=%s&stale=1" % by},
            {"n": hot, "title": "Hot leads still open", "sub": "Leads · the most likely sales", "url": reverse("leads") + "?by=%s&p=hot" % by},
            {"n": overdue, "title": "Tasks past their due date", "sub": "Task · not finished yet", "url": reverse("task")},
        ]
    return render(request, "portal/leads.html", {
        "attention": attention, "attention_total": sum(a["n"] for a in attention), "head": head, "summary": summary, "totals": totals, "items": items, "by": by, "who": who, "who_name": who_name,
        "prio": prio, "show_done": show_done, "camp": camp, "res": res,
        "people_options": [{"id": u.id, "name": _person(u)} for u in User.objects.filter(is_active=True).order_by("first_name", "username")],
    })


def _attach_track(items):
    """The picture of what happened: one round tick per step in order (New, Called, Re-called, Site visit, Quoted, Won ...) and a grey
    mark for the step that is still waiting.  Also tells the card whether a call / visit was already done."""
    for l in items:
        steps = [{"label": "New", "date": timezone.localtime(l.created_at), "by": _person(l.entered_by).split(" ")[0], "state": "done", "action": "", "url": ""}]
        seen = {"call": 0, "visit": 0, "quoted": 0}
        names = [_person(u).split(" ")[0] for u in (l.assigned_to, l.assigned_to2) if u]
        if names:     # who the lead was given to: its own symbol, so "New" and "Assigned" are not the same tick
            steps.append({"label": "Assigned", "date": timezone.localtime(l.created_at), "by": " + ".join(names), "state": "assigned", "action": "", "url": ""})
        for e in l.events.all():
            label = state = None
            action = url = ""
            if e.kind == "call":
                seen["call"] += 1
                label, action = ("Called" if seen["call"] == 1 else "Re-called"), "call"
            elif e.kind == "visit":
                seen["visit"] += 1
                label, url = ("Site visit" if seen["visit"] == 1 else "Visit again"), reverse("lead_site", args=[l.pk])
            elif e.kind == "site":
                label, url = "Site details", reverse("lead_site", args=[l.pk])
            elif e.kind == "other":
                label = "Work done"
            elif e.kind == "quoted":
                seen["quoted"] += 1
                label = "Quoted" if seen["quoted"] == 1 else "Re-quoted"
                url = "/sales/quotation/%s/" % l.quote["id"] if getattr(l, "quote", None) else ""
                action = "quote" if url else ""
            elif e.kind == "passed":
                label, state = "Handed over", "handed"
            elif e.kind == "won":
                label, state = "Won", "done"
            elif e.kind == "lost":
                label, state = "Lost", "lost"
            if label:
                steps.append({"label": label, "date": timezone.localtime(e.created_at), "by": (_person(e.by).split(" ")[0] if e.by else ""), "state": state or "done",
                              "action": action, "url": url})
        quote = getattr(l, "quote", None)
        if quote and seen["quoted"] == 0:
            # the quotation exists but no history line says so (a lead from before the history, or a quotation linked by phone number)
            step = {"label": "Quoted", "date": quote["date"], "by": "", "state": "done", "action": "quote", "url": "/sales/quotation/%s/" % quote["id"]}
            at = len(steps)
            for n, s in enumerate(steps[1:], 1):
                if s["date"] is not None and s["date"].date() > quote["date"]:
                    at = n
                    break
            steps.insert(at, step)
        if l.next_step and not l.lost:
            nxt = l.next_step
            steps.append({"label": nxt, "date": None, "by": "", "state": "pending",
                          "action": "call" if nxt == "Call" else "visit" if nxt == "Site visit" else "",
                          "url": "/sales/new/?lead=%s" % l.pk if nxt == "Quotation" else ""})
        if l.stage not in ("confirmed", "lost") and not l.done:       # the circles replace the old buttons: a waiting Site visit and a waiting Quotation circle are always there
            if not any(s["label"] == "Call" and s["state"] == "pending" for s in steps) and not any(e.kind == "call" for e in l.events.all()):
                steps.append({"label": "Call", "date": None, "by": "", "state": "pending", "action": "call", "url": ""})
            if not any(s["label"] == "Site visit" and s["state"] == "pending" for s in steps) and not any(e.kind in ("visit", "site") for e in l.events.all()):
                steps.append({"label": "Site visit", "date": None, "by": "", "state": "pending", "action": "visit", "url": ""})
            if not quote and not any(s["label"] == "Quotation" for s in steps):
                steps.append({"label": "Quotation", "date": None, "by": "", "state": "pending", "action": "", "url": "/sales/new/?lead=%s" % l.pk})
        if l.done and not l.lost:
            steps.append({"label": "Completed", "date": None, "by": "", "state": "completed", "action": "", "url": ""})
        l.track = steps
        l.plan_rows = [("call", "Call by", l.call_by, l.call_who_id), ("site", "Site visit", l.site_visit_by, l.site_who_id),
                       ("quote", "Quotation", l.quotation_by, l.quote_who_id), ("follow", "Follow up", l.follow_up_on, l.follow_who_id)]
        l.has_call, l.has_visit = seen["call"] > 0, seen["visit"] > 0 or any(e.kind == "site" for e in l.events.all())
    return items


def _digits(phone):
    d = "".join(c for c in (phone or "") if c.isdigit())
    return d[-10:] if len(d) >= 10 else ""


def _attach_stages(items):
    """Gives every lead its stage: Lead -> Quoted (-> Waiting after 7 days) -> Confirmed, or Lost.  Quotations are matched by the saved link,
    else by the phone number; when there are several the newest is shown and any confirmed one makes the lead Confirmed."""
    try:
        from quotations.models import Quotation
        rows = list(Quotation.objects.values("id", "phone", "date", "is_customer", "offer_no"))
    except Exception:
        rows = []
    by_phone, by_id = {}, {}
    for r in rows:
        by_id[r["id"]] = r
        key = _digits(r["phone"])
        if key:
            by_phone.setdefault(key, []).append(r)
    today = timezone.localdate()
    amount_of = {}             # quotation id -> its final price (GST included), for the "won for" question and the discount
    try:
        from quotations import dashboard_stats as _stats
        from quotations.models import Quotation as _Q
        ids = {l.quotation_id for l in items if l.quotation_id}
        for l in items:
            ids.update(r["id"] for r in by_phone.get(_digits(l.phone), []))
        if ids:
            qs_ = list(_Q.objects.filter(id__in=ids))
            amount_of = {q.id: _stats.row_value(_stats.rows_of([q])[0]) for q in qs_}
    except Exception:
        amount_of = {}
    try:                       # quotation id -> project number (only confirmed quotations have one)
        project_of = {c.quotation_id: c.project_id for c in Collection.objects.exclude(quotation_id__isnull=True).exclude(project_id="").only("quotation_id", "project_id")}
    except Exception:
        project_of = {}
    for l in items:
        found = list(by_phone.get(_digits(l.phone), []))
        if l.quotation_id in by_id and by_id[l.quotation_id] not in found:
            found.append(by_id[l.quotation_id])
        found = [r for r in found if r["date"] >= timezone.localtime(l.created_at).date() - datetime.timedelta(days=1)] if l.quotation_id is None else found
        latest = max(found, key=lambda r: (r["date"], r["id"])) if found else None
        l.quote = latest
        l.won_mark = any(e.kind == "won" for e in l.events.all())        # Won was clicked on this lead (the Won button is then also the Undo button)
        l.quote_amount = amount_of.get(latest["id"]) if latest else None
        l.discount = None
        if l.won_amount is not None and l.quote_amount and l.won_amount < l.quote_amount:
            l.discount = l.quote_amount - l.won_amount
        try:
            from quotations import dashboard_stats as _s
            l.quote_amount_text = _s.indian(l.quote_amount) if l.quote_amount else ""
            l.won_amount_text = _s.indian(l.won_amount) if l.won_amount is not None else ""
            l.discount_text = _s.indian(l.discount) if l.discount else ""
            l.discount_pct = ("%.1f" % (l.discount * 100 / l.quote_amount)) if l.discount else ""
        except Exception:
            l.quote_amount_text = l.won_amount_text = l.discount_text = l.discount_pct = ""
        l.project_no = next((project_of[r["id"]] for r in sorted(found, key=lambda r: -r["id"]) if r["id"] in project_of), "")
        if l.lost:
            l.stage, l.stage_label = "lost", "Lost" + (" · %s" % l.lost_reason if l.lost_reason else "")
        elif (latest and any(r["is_customer"] for r in found)) or any(e.kind == "won" for e in l.events.all()):
            l.stage, l.stage_label = "confirmed", "Won"
        elif latest and (today - latest["date"]).days >= 7:
            l.stage, l.stage_label = "waiting", "Quoted · waiting %d days" % (today - latest["date"]).days
        elif latest:
            l.stage, l.stage_label = "quoted", "Quoted"
        else:
            l.stage, l.stage_label = "lead", "Lead"
        try:
            from . import lead_dates
            l.dates = lead_dates.status(l, today)
            if l.quote and l.quotation_by:            # the quotation was made: its due-date task is ticked
                lead_dates.sync_tasks(l)
        except Exception:
            l.dates = []
    return items


def _lead_log(lead, actor, kind, text, alert=True):
    """Adds a line to the lead's history and tells the person who entered the lead (unless he did it himself)."""
    LeadEvent.objects.create(lead=lead, by=actor, kind=kind, text=text[:400])
    if kind in ("call", "visit", "site", "other", "quoted") and lead.follow_up_on:        # the follow-up happened: its date and task go
        try:
            from . import lead_dates
            Lead.objects.filter(pk=lead.pk).update(follow_up_on=None)
            lead.follow_up_on = None
            lead_dates.sync_tasks(Lead.objects.prefetch_related("events").get(pk=lead.pk), actor)
        except Exception:
            pass
    if kind in ("visit", "site"):                     # the site visit is done: its due-date task (and Riswan's "won, visit not done" task) is ticked
        try:
            from .models import Task
            Task.objects.filter(details__contains="[lead:%d:won]" % lead.pk, done=False).update(done=True, done_at=timezone.now())
        except Exception:
            pass
        try:
            from . import lead_dates
            lead_dates.sync_tasks(Lead.objects.prefetch_related("events").get(pk=lead.pk), actor)
        except Exception:
            pass
    if kind == "call" and lead.call_by:                # the call is made: its call-by task is ticked
        try:
            from . import lead_dates
            lead_dates.sync_tasks(Lead.objects.prefetch_related("events").get(pk=lead.pk), actor)
        except Exception:
            pass
    if alert and lead.entered_by_id and lead.entered_by_id != getattr(actor, "id", None):
        try:
            notify.send_push(lead.entered_by, "Lead: %s" % lead.customer_name, "%s %s" % (_person(actor), text), reverse("leads"))
        except Exception:
            pass


def _auto_next(lead):
    """The next step worked out from what the lead asked for and what is already in its history (so nobody has to type it)."""
    if lead.quotation_id or lead.lost:
        return ""
    wanted = [k for k in (lead.need or "").replace("both", "call,visit").split(",") if k in ("call", "visit")]
    done = {("visit" if e.kind == "site" else e.kind) for e in lead.events.all()}      # a saved site form counts as the site visit
    for k in wanted:
        if k not in done:
            return "Call" if k == "call" else "Site visit"
    return "Quotation"


@require_POST
def lead_quick(request, pk):
    """One tap: 'I called' / 'I did the site visit'.  The history line and the next step are written automatically."""
    obj = get_object_or_404(Lead, pk=pk)
    if not _may_touch(request.user, obj):
        return redirect(request.POST.get("next_url") if (request.POST.get("next_url") or "").startswith("/leads/") else "leads")
    what = request.POST.get("what")
    if what == "visit":
        messages.info(request, "Fill in the site details (roof size or a photo) and save - the site visit is marked done only then.")
        return redirect(reverse("lead_site", args=[obj.pk]))
    if what in ("call", "visit"):
        again = any(e.kind == what for e in obj.events.all())
        _lead_log(obj, request.user, what, ("called again" if again else "called") if what == "call" else ("did the site visit again" if again else "did the site visit"))
        obj = Lead.objects.prefetch_related("events").get(pk=obj.pk)
        nxt = _auto_next(obj)
        if nxt != obj.next_step:
            obj.next_step = nxt
            obj.save(update_fields=["next_step"])
        messages.success(request, "%s - saved. Next: %s." % (obj.customer_name, nxt or "nothing"))
        if what == "visit":
            messages.info(request, "Now fill in the site details: roof size, photos and the positions.")
            return redirect(reverse("lead_site", args=[obj.pk]))
    return redirect(request.POST.get("next_url") if (request.POST.get("next_url") or "").startswith("/leads/") else "leads")


def _may_touch(user, lead):
    return _is_lead_head(user) or user.id in (lead.entered_by_id, lead.assigned_to_id, lead.assigned_to2_id)


@require_POST
def lead_update(request, pk):
    """The person following up says what happened, what comes next, and (if needed) who does it next."""
    obj = get_object_or_404(Lead, pk=pk)
    if not _may_touch(request.user, obj):
        return redirect("leads")
    what = request.POST.get("what", "")
    note = request.POST.get("note", "").strip()[:300]
    nxt = request.POST.get("next", "")
    nxt_text = {"call": "Call", "visit": "Site visit", "quotation": "Quotation", "later": "Decide later"}.get(nxt) or (request.POST.get("next_other", "").strip()[:100] if nxt == "other" else "")
    person = User.objects.filter(pk=request.POST.get("person"), is_active=True).first() if (request.POST.get("person") or "").isdigit() else None
    label = {"call": "called", "visit": "did the site visit", "other": "did some work"}.get(what)
    if label:
        _lead_log(obj, request.user, what, label + (": " + note if note else ""))
    elif note:
        _lead_log(obj, request.user, "note", "noted: " + note)
    changed = []
    if request.POST.get("set_dates") == "1":            # the two due dates (empty = no date)
        from . import lead_dates
        for field, label in (("site_visit_by", "Site visit"), ("quotation_by", "Quotation")):
            new = lead_dates.parse(request.POST.get(field))
            if new != getattr(obj, field):
                setattr(obj, field, new)
                changed.append(field)
                _lead_log(obj, request.user, "dates", ("set %s by %s" % (label, new.strftime("%d %b %Y"))) if new else ("removed the %s date" % label.lower()), alert=False)
    if nxt_text and nxt_text != obj.next_step:
        obj.next_step = "" if nxt == "later" else nxt_text
        changed.append("next_step")
        _lead_log(obj, request.user, "next", "set the next step: " + nxt_text, alert=False)
    if person and person.id != obj.assigned_to_id:
        old = obj.assigned_to
        obj.assigned_to = person
        changed.append("assigned_to")
        _lead_log(obj, request.user, "passed", "handed the lead from %s to %s" % (_person(old) if old else "nobody", _person(person)))
        if person.id != request.user.id:
            try:
                notify.send_push(person, "Lead for you: %s" % obj.customer_name, "%s - next: %s" % (_person(request.user), obj.next_step or "see the lead"), reverse("leads"))
            except Exception:
                pass
    if changed:
        obj.save(update_fields=changed)
        if {"site_visit_by", "quotation_by", "assigned_to"} & set(changed):
            try:
                from . import lead_dates
                lead_dates.sync_tasks(Lead.objects.prefetch_related("events").get(pk=obj.pk), request.user)
            except Exception:
                pass
    messages.success(request, "Updated: %s." % obj.customer_name)
    return redirect(request.POST.get("next_url") if (request.POST.get("next_url") or "").startswith("/leads/") else "leads")


BILL = "Electricity bill"      # caption that marks an electricity-bill photo (kept in the same table as the site photos)


# Photo slots on the site-details page: form field name -> caption used to tag the photo
SLOT_PHOTOS = [("inverter_photo", "Inverter position"), ("netmeter_photo", "Net meter position")]
SLOT_CAPTIONS = [c for _, c in SLOT_PHOTOS]


def _save_bill(lead, files):
    n = 0
    for f in files:
        if f.size <= 6 * 1024 * 1024 and (f.content_type or "").startswith("image/"):
            SitePhoto.objects.create(lead=lead, data=f.read(), content_type=f.content_type, caption=BILL)
            n += 1
    return n


def _site_ready(lead):
    """The site details count as done when the roof size or at least one photo is there."""
    site = SiteDetails.objects.filter(lead=lead).first()
    return bool(site and (site.roof_length or site.roof_width) or SitePhoto.objects.filter(lead=lead).exclude(caption__in=[BILL] + DOC_CAPTIONS).exists())


def _visit_done(lead):
    """The site visit counts as done when a visit / site-details line is in the history, or the site details are filled."""
    return any(e.kind in ("visit", "site") for e in lead.events.all()) or _site_ready(lead)


def _riswan_users():
    """Riswan's login, found by username, first name or last name (any capitals, with or without a surname)."""
    return [u for u in User.objects.filter(is_active=True)
            if "riswan" in " ".join([u.username or "", u.first_name or "", u.last_name or ""]).lower()]


def _tell_riswan(request, lead):
    """Won was clicked but nobody did the site visit: Riswan gets a Task on his list (always) and a phone alert (when his phone has alerts on)."""
    from .models import Task, TaskType
    tag = "[lead:%d:won]" % lead.pk
    task_type = TaskType.objects.get_or_create(name="Site visit")[0]
    told = 0
    for u in _riswan_users():
        if not Task.objects.filter(assigned_to=u, details__contains=tag, done=False).exists():
            Task.objects.create(task_type=task_type, assigned_to=u, created_by=request.user, due_date=timezone.localdate(),
                                details="WON but site visit not done: %s%s - marked Won by %s %s" % (lead.customer_name, (" (%s)" % lead.phone) if lead.phone else "", _person(request.user), tag))
        told += 1
        try:
            notify.send_push(u, "Site visit not done: %s" % lead.customer_name,
                             "%s marked this lead WON, but the site visit is not done yet." % _person(request.user), reverse("lead_site", args=[lead.pk]))
        except Exception:
            pass
    return told


def _carry_feasibility(lead, w):
    """What sales found on the feasibility check goes with the lead to the project (only into empty boxes)."""
    changed = []
    if lead.feas_status and not w.feasibility:
        w.feasibility, w.feasibility_date = lead.feas_status, lead.feas_on
        changed += ["feasibility", "feasibility_date"]
    if lead.feas_note and not w.feasibility_note:
        w.feasibility_note = lead.feas_note
        changed.append("feasibility_note")
    if lead.consumer_no and not w.kseb_consumer_no:
        w.kseb_consumer_no = lead.consumer_no
        changed.append("kseb_consumer_no")
    if changed:
        w.save(update_fields=changed)


def _won_to_master(lead):
    """A Won lead without a quotation still goes into master data (Project progress): a project row is made from the lead.
    When the quotation is confirmed later it finds this row by phone / name and links to it, so nobody is added twice."""
    from .models import ProjectWork
    from .project_sync import _compact, _last10, _same
    works = list(ProjectWork.objects.all())
    found = None
    if _last10(lead.phone):
        found = next((w for w in works if _last10(w.phone) == _last10(lead.phone)), None)
    if found is None:
        found = next((w for w in works if _same(w.name, lead.customer_name)), None)
    if found is not None:
        _carry_feasibility(lead, found)
        return found, False
    system = dict(Lead.SYSTEM_TYPES).get(lead.system_type, "") if lead.system_type else ""
    w = ProjectWork.objects.create(name=lead.customer_name[:200], name_key=_compact(lead.customer_name), phone=lead.phone or "", location=(lead.area or "")[:150],
                                   map_link=lead.map_link or "", system=system[:40], booking_date=timezone.localdate(),
                                   sales_person=_person(lead.entered_by)[:60] if lead.entered_by_id else "")
    _carry_feasibility(lead, w)
    return w, True


def _won_amount(raw, quoted):
    """The amount typed on the Won question (digits, commas ok); empty = the quotation amount itself."""
    from decimal import Decimal, InvalidOperation
    text = "".join(ch for ch in str(raw or "") if ch.isdigit() or ch == ".")
    if not text:
        return quoted
    try:
        value = Decimal(text)
    except InvalidOperation:
        return quoted
    return value if value > 0 else quoted


def _make_won(request, obj, amount_raw=""):
    visit = _visit_done(obj)
    _attach_stages([obj])
    if not obj.quote:
        messages.warning(request, "Make a quotation for %s first (tap the Quotation circle), or link an existing one, then press Won." % obj.customer_name)
        return False
    won = _won_amount(amount_raw, obj.quote_amount)
    if won is not None and won != obj.won_amount:
        obj.won_amount = won
        obj.save(update_fields=["won_amount"])
    quotation = None
    if obj.quote:
        from quotations import dashboard_stats as stats
        from quotations.models import Quotation
        quotation = Quotation.objects.get(pk=obj.quote["id"])
        if not quotation.is_customer:
            key = stats.client_key(stats.rows_of([quotation])[0])
            same = [q.id for q in Quotation.objects.all() if stats.client_key(stats.rows_of([q])[0]) == key]
            Quotation.objects.filter(id__in=same).update(counted=False, is_customer=False)     # one confirmed quotation per client
            Quotation.objects.filter(id=quotation.id).update(counted=True, is_customer=True)
        if obj.quotation_id != quotation.id:
            obj.quotation_id = quotation.id
            obj.save(update_fields=["quotation_id"])
        try:                                             # the new customer appears in Project progress / master data by itself
            from .project_sync import ensure_projects
            ensure_projects(quotation_ids=[quotation.id])
        except Exception:
            pass
    _attach_stages([obj])
    price = ""
    if obj.won_amount is not None:
        price = " for Rs %s" % obj.won_amount_text
        if obj.discount:
            price += " (quotation Rs %s, discount Rs %s = %s%%)" % (obj.quote_amount_text, obj.discount_text, obj.discount_pct)
        elif obj.quote_amount and obj.won_amount == obj.quote_amount:
            price += " (the quotation amount)"
    _lead_log(obj, request.user, "won", "marked the lead WON%s - the customer said yes" % price + ("" if visit else " (site visit not done)"))
    told = _tell_riswan(request, obj) if not visit else 0
    riswan = "" if visit else (" Riswan was told the site visit is not done." if told else " The site visit is not done, but no login named Riswan was found to tell - please tell him.")
    if quotation is None:
        try:
            _, new = _won_to_master(obj)
        except Exception:
            new = False
        messages.success(request, "Won! %s is marked Won%s. There is no quotation yet - link or make one when ready.%s" % (obj.customer_name, " and added to master data" if new else "", riswan))
    else:
        messages.success(request, "Won! %s is now a customer%s - the project person can prepare the material list.%s" % (obj.customer_name, price, riswan))


_WORK_STEPS = ["site_estimation", "design", "bos", "inverter_done", "panel_done", "electrical", "structure", "inv_program", "testing", "meter_fix",
               "structure_mat", "meter_mat", "panel_mount", "earthing", "handover"]


def _unwon(request, obj):
    """Clicking Won again takes the Won mark back (it was a mistake).  Refused once work or payments have started on the project."""
    from .models import ProjectWork
    from .project_sync import _last10, _same
    _attach_stages([obj])
    qid = obj.quote["id"] if obj.quote else None
    rows = [w for w in ProjectWork.objects.select_related("collection")
            if (qid and w.collection_id and w.collection.quotation_id == qid)
            or (_last10(obj.phone) and _last10(w.phone) == _last10(obj.phone)) or _same(w.name, obj.customer_name)]
    started = any(w.commission_date or w.handover or any(getattr(w, f, False) for f in _WORK_STEPS)
                  or (w.collection_id and (w.collection.received or w.collection.payments.exists())) for w in rows)
    if started:
        messages.warning(request, "%s cannot be un-won: work or payments have already started on its project. Ask an admin." % obj.customer_name)
        return False
    for w in rows:
        w.delete()                                       # the master-data row Won made (nothing was ticked on it)
    if qid:
        try:
            from quotations.models import Quotation
            Quotation.objects.filter(id=qid, is_customer=True).update(counted=False, is_customer=False)
        except Exception:
            pass
    LeadEvent.objects.filter(lead=obj, kind="won").delete()
    Task.objects.filter(details__contains="[lead:%d:won]" % obj.pk).delete()
    obj.won_amount = None
    obj.save(update_fields=["won_amount"])
    LeadEvent.objects.create(lead=obj, by=request.user, kind="note", text="removed the Won mark (marked by mistake)")
    fresh = Lead.objects.prefetch_related("events").get(pk=obj.pk)
    fresh.next_step = _auto_next(fresh)
    fresh.save(update_fields=["next_step"])
    messages.success(request, "The Won mark is removed. %s is an open lead again." % obj.customer_name)
    return True


@require_POST
def lead_won(request, pk):
    """The customer said yes.  No site details or quotation are needed; if the site visit is not done, Riswan is told."""
    obj = get_object_or_404(Lead, pk=pk)
    if not _may_touch(request.user, obj):
        return redirect("leads")
    if any(e.kind == "won" for e in obj.events.all()):
        _unwon(request, obj)                              # Won clicked again = undo
    else:
        _make_won(request, obj, request.POST.get("amount", ""))
    return redirect(request.POST.get("next") if (request.POST.get("next") or "").startswith("/leads/") else "leads")


SITE_TEXT = [
    ("roof_length", "Roof length", "e.g. 40 ft", "line"), ("roof_width", "Roof width", "e.g. 25 ft", "line"),
    ("roof_layout", "Roof / plant layout", "Where the panels go, shadow areas, roof type, tilt ...", "area"),
    ("inverter_position", "Inverter position", "Where the inverter will be fixed", "line"),
    ("acdb_position", "ACDB position", "", "line"), ("dcdb_position", "DCDB position", "", "line"),
    ("earth_rod_position", "Earth rod position", "", "line"),
    ("cable_laying", "Cable laying", "Route of the DC and AC cables, conduit, length", "area"),
    ("meter_position", "Meter position", "Where the net meter / energy meter is", "line"),
]


def lead_site(request, pk):
    """The site details of a lead: roof size, layout, positions, cable route and photos."""
    obj = get_object_or_404(Lead, pk=pk)
    if not _may_touch(request.user, obj):
        return redirect("leads")
    site = SiteDetails.objects.filter(lead=obj).first()
    then = request.GET.get("then") or request.POST.get("then") or ""
    if request.method == "POST":
        values = {k: request.POST.get(k, "").strip()[:2000] for k, *_ in SITE_TEXT}
        if "map_link" in request.POST:
            obj.map_link = request.POST.get("map_link", "").strip()[:500]
            obj.save(update_fields=["map_link"])
        site, _ = SiteDetails.objects.update_or_create(lead=obj, defaults=dict(values, updated_by=request.user, updated_at=timezone.now()))
        for pid in request.POST.getlist("delete"):
            if pid.isdigit():
                SitePhoto.objects.filter(lead=obj, pk=int(pid)).delete()
        added = 0
        for f in request.FILES.getlist("photos"):
            if f.size <= 6 * 1024 * 1024 and (f.content_type or "").startswith("image/"):
                SitePhoto.objects.create(lead=obj, data=f.read(), content_type=f.content_type, caption=f.name[:120])
                added += 1
        slot_added = []
        for field, caption in SLOT_PHOTOS:
            for f in request.FILES.getlist(field):
                if f.size <= 6 * 1024 * 1024 and (f.content_type or "").startswith("image/"):
                    SitePhoto.objects.create(lead=obj, data=f.read(), content_type=f.content_type, caption=caption)
                    slot_added.append(caption.lower())
        if slot_added:
            _lead_log(obj, request.user, "site", "added photo of the " + " and ".join(sorted(set(slot_added))))
        bills = _save_bill(obj, request.FILES.getlist("bill"))
        if bills:
            _lead_log(obj, request.user, "note", "added the electricity bill photo")
        _lead_log(obj, request.user, "site" if _site_ready(obj) else "note", "saved the site details" + (" (%d photo%s added)" % (added, "" if added == 1 else "s") if added else ""))
        if then == "won":
            if _site_ready(obj):
                _make_won(request, obj)
            else:
                messages.warning(request, "Add the roof size or a photo, then the lead can be marked Won.")
                return redirect(reverse("lead_site", args=[obj.pk]) + "?then=won")
        elif _site_ready(obj):
            messages.success(request, "Site details saved for %s. The site visit is marked done." % obj.customer_name)
        else:
            messages.warning(request, "Saved, but the site visit is not marked done yet: add the roof size or at least one site photo.")
            return redirect(reverse("lead_site", args=[obj.pk]))
        return redirect("leads")
    fields = [{"name": k, "label": label, "hint": hint, "kind": kind, "value": getattr(site, k, "") if site else ""} for k, label, hint, kind in SITE_TEXT]
    photos = list(SitePhoto.objects.filter(lead=obj).exclude(caption__in=[BILL] + DOC_CAPTIONS + SLOT_CAPTIONS).values_list("id", flat=True))
    bills = list(SitePhoto.objects.filter(lead=obj, caption=BILL).values_list("id", flat=True))
    slots = [{"field": f, "label": c, "ids": list(SitePhoto.objects.filter(lead=obj, caption=c).values_list("id", flat=True))} for f, c in SLOT_PHOTOS]
    return render(request, "portal/lead_site.html", {"lead": obj, "fields": fields, "photos": photos, "bills": bills, "slots": slots, "then": then})


FEASIBILITY_URL = "https://wss.kseb.in/selfservices/reCap"      # the government site where feasibility is checked; change it with the FEASIBILITY_URL setting on Render
BILL_URL = "https://kseb.in/knowyourbill"      # the KSEB site where a customer's bill is viewed; change it with the BILL_URL setting on Render


def lead_feasibility(request, pk):
    """Feasibility of a lead: the button to the government site, the details to copy there, and the result noted here."""
    obj = get_object_or_404(Lead, pk=pk)
    if not _may_touch(request.user, obj):
        return redirect("leads")
    if request.method == "POST":
        status = request.POST.get("feas_status", "")
        obj.feas_status = status if status in ("", "ok", "issue") else ""
        obj.feas_note = request.POST.get("feas_note", "").strip()[:300]
        obj.consumer_no = request.POST.get("consumer_no", "").strip()[:30]
        obj.feas_on = timezone.localdate() if obj.feas_status else None
        obj.save(update_fields=["feas_status", "feas_note", "consumer_no", "feas_on"])
        label = dict(Lead.FEAS).get(obj.feas_status, "Not checked")
        _lead_log(obj, request.user, "note", "feasibility: %s%s" % (label, (" - " + obj.feas_note) if obj.feas_note else ""), alert=False)
        messages.success(request, "Feasibility saved for %s." % obj.customer_name)
        return redirect("leads")
    has_bill = SitePhoto.objects.filter(lead=obj, caption=BILL).exists()
    return render(request, "portal/lead_feasibility.html", {"has_bill": has_bill, "lead": obj, "site_url": os.environ.get("FEASIBILITY_URL", "").strip() or FEASIBILITY_URL, "bill_url": os.environ.get("BILL_URL", "").strip() or BILL_URL,
                                                             "address": (obj.area or ""), "choices": Lead.FEAS[1:]})


def feasibility_list(request):
    """The Feasibility tile: the government site button, and the leads waiting for a feasibility check / not feasible / feasible."""
    from . import viewmode
    from django.db.models import Q
    head = _is_lead_head(request.user) and not viewmode.mine_mode(request)
    qs = Lead.objects.filter(lost=False, done=False).select_related("assigned_to", "entered_by").prefetch_related("events")
    if not head:
        u = request.user
        qs = qs.filter(Q(entered_by=u) | Q(assigned_to=u) | Q(assigned_to2=u))
    now = timezone.now()
    waiting, issue, ok = [], [], []
    for l in qs:
        if any(e.kind == "won" for e in l.events.all()):
            continue
        visits = [e.created_at for e in l.events.all() if e.kind in ("visit", "site")]
        row = {"lead": l, "who": _person(l.assigned_to) if l.assigned_to_id else "", "days": (now - max(visits)).days if visits else None}
        if l.feas_status == "issue":
            issue.append(row)
        elif l.feas_status == "ok":
            ok.append(row)
        elif visits:
            waiting.append(row)
    waiting.sort(key=lambda r: -(r["days"] or 0))
    return render(request, "portal/feasibility_list.html", {"waiting": waiting, "issue": issue, "ok": ok, "head": head,
                                                             "site_url": os.environ.get("FEASIBILITY_URL", "").strip() or FEASIBILITY_URL, "bill_url": os.environ.get("BILL_URL", "").strip() or BILL_URL})


def lead_photo(request, pk, photo_id):
    obj = get_object_or_404(Lead, pk=pk)
    if not _may_touch(request.user, obj):
        return HttpResponse(status=403)
    photo = get_object_or_404(SitePhoto, pk=photo_id, lead=obj)
    return HttpResponse(bytes(photo.data), content_type=photo.content_type or "image/jpeg")


@require_POST
def lead_plan(request, pk):
    """Plan the steps of a lead: for Call / Site visit / Quotation / Follow up a date and who does it (empty = the people who have the lead)."""
    from . import lead_dates
    obj = get_object_or_404(Lead, pk=pk)
    if not (_is_lead_head(request.user) or request.user.id in (obj.entered_by_id, obj.assigned_to_id, obj.assigned_to2_id)):
        return redirect("leads")
    P = request.POST
    notes = []
    for kind, label, field in lead_dates.KINDS:
        when = lead_dates.parse(P.get("date_" + kind, ""))
        raw = P.get("who_" + kind, "")
        person = User.objects.filter(pk=int(raw), is_active=True).first() if raw.isdigit() else None
        if getattr(obj, field) != when or getattr(obj, lead_dates.WHO[kind]) != person:
            setattr(obj, field, when)
            setattr(obj, lead_dates.WHO[kind], person)
            notes.append("%s %s%s" % (label.lower(), when.strftime("%d %b") if when else "date removed", (" - " + _person(person)) if person and when else ""))
    if notes:
        obj.save()
        _lead_log(obj, request.user, "note", "planned: " + "; ".join(notes), alert=False)
        try:
            lead_dates.sync_tasks(Lead.objects.prefetch_related("events").get(pk=obj.pk), request.user)
        except Exception:
            pass
    return redirect(request.POST.get("next") if (request.POST.get("next") or "").startswith("/leads/") else "leads")


@require_POST
def lead_followup(request, pk):
    """Sets (or, with an empty date, clears) the date this lead is to be followed up again; it makes a task and alerts like the other lead dates."""
    from . import lead_dates
    obj = get_object_or_404(Lead, pk=pk)
    if not (_is_lead_head(request.user) or request.user.id in (obj.entered_by_id, obj.assigned_to_id, obj.assigned_to2_id)):
        return redirect("leads")
    when = lead_dates.parse(request.POST.get("on", ""))
    obj.follow_up_on = when
    obj.save(update_fields=["follow_up_on"])
    _lead_log(obj, request.user, "note", ("set the follow-up for %s" % when.strftime("%d %b %Y")) if when else "removed the follow-up date", alert=False)
    try:
        lead_dates.sync_tasks(Lead.objects.prefetch_related("events").get(pk=obj.pk), request.user)
    except Exception:
        pass
    return redirect(request.POST.get("next") if (request.POST.get("next") or "").startswith("/leads/") else "leads")


@require_POST
def lead_lost(request, pk):
    obj = get_object_or_404(Lead, pk=pk)
    if not (_is_lead_head(request.user) or request.user.id in (obj.entered_by_id, obj.assigned_to_id, obj.assigned_to2_id)):
        return redirect("leads")
    reason = request.POST.get("reason", "").strip()[:100]
    if request.POST.get("undo"):
        obj.lost, obj.lost_reason, obj.done = False, "", False
    else:
        obj.lost, obj.lost_reason, obj.done = True, reason, True
    obj.save(update_fields=["lost", "lost_reason", "done"])
    _lead_log(obj, request.user, "lost" if not request.POST.get("undo") else "note",
              ("marked the lead LOST" + (" - " + reason if reason else "")) if not request.POST.get("undo") else "reopened the lead")
    return redirect(request.POST.get("next") if (request.POST.get("next") or "").startswith("/leads/") else "leads")


def _read_type(src):
    """customer type, DCR choice, system type (+ typed text) from a posted form; wrong values become blank."""
    ct = src.get("customer_type", "")
    ct = ct if ct in ("residential", "commercial", "industrial") else ""
    dcr = src.get("dcr_choice", "") if ct == "residential" else ""
    dcr = dcr if dcr in ("dcr", "non_dcr", "undecided") else ("undecided" if ct == "residential" else "")
    st = src.get("system_type", "")
    st = st if st in ("on_grid", "off_grid", "hybrid", "other") else ""
    other = (src.get("system_other", "") or "").strip()[:100] if st == "other" else ""
    return ct, dcr, st, other


SUBSIDY_PHOTOS = {"tax": "Land tax receipt", "cheque": "Cancelled cheque", "aadhar": "Aadhar card", "pan": "Pan card"}      # document photos kept with the lead (captions)
DOC_CAPTIONS = list(SUBSIDY_PHOTOS.values())


def _doc_ids(lead):
    """-> {'tax': [photo ids], 'cheque': [...], ...} of the saved document photos."""
    out = {key: [] for key in SUBSIDY_PHOTOS}
    by_caption = {c: k for k, c in SUBSIDY_PHOTOS.items()}
    for pid, cap in SitePhoto.objects.filter(lead=lead, caption__in=DOC_CAPTIONS).values_list("id", "caption"):
        out[by_caption[cap]].append(pid)
    return out


def _save_subsidy(lead, src, files, dcr, loan=False):
    """Saves the MNRE checklist: the typed details (village, local body, job, email) and the document photos (cancelled cheque, Aadhar, Pan,
    land tax receipt).  The phone, map link and electricity bill are the lead's own fields.  A subsidy lead or a bank-loan lead has the long
    list; a lead with neither has the short one (phone, bill, map, cheque, Aadhar, local body, email)."""
    import json
    full = dcr == "dcr" or loan
    keys = set(Lead.SUBSIDY_ITEMS_KEYS) if full else set(Lead.SUBSIDY_SHORT)
    for key, caption in SUBSIDY_PHOTOS.items():
        if key not in keys:
            continue
        for pid in src.getlist("delete_" + key):
            if pid.isdigit():
                SitePhoto.objects.filter(lead=lead, pk=int(pid), caption=caption).delete()
        for f in files.getlist("doc_" + key):
            if f.size <= 6 * 1024 * 1024 and (f.content_type or "").startswith("image/"):
                SitePhoto.objects.create(lead=lead, data=f.read(), content_type=f.content_type, caption=caption)
    info = {k: " ".join((src.get("sub_" + k, "") or "").split())[:120] for k in ("village", "body", "job", "email") if k in keys}
    info = {k: val for k, val in info.items() if val}
    have = set(SitePhoto.objects.filter(lead=lead, caption__in=DOC_CAPTIONS + [BILL]).values_list("caption", flat=True))
    for key, caption in SUBSIDY_PHOTOS.items():
        if key in keys and caption in have:
            info[key] = "1"
    if BILL in have:
        info["bill"] = "1"
    lead.subsidy_info = json.dumps(info)
    lead.save(update_fields=["subsidy_info"])


def _type_text(ct, dcr, st, other):
    names = {"residential": "Residential", "commercial": "Commercial", "industrial": "Industrial", "dcr": "Subsidy: Yes", "non_dcr": "Subsidy: No",
             "undecided": "Subsidy not decided", "on_grid": "On-grid", "off_grid": "Off-grid", "hybrid": "Hybrid"}
    parts = [names[ct]] if ct else []
    if dcr:
        parts.append(names[dcr])
    if st:
        parts.append(other or "Other" if st == "other" else names[st])
    return ", ".join(parts) or "not set"


@require_POST
def lead_type(request, pk):
    """Change the customer type / DCR / system type after the lead is saved (e.g. on-grid first, hybrid later); it goes in the history."""
    obj = get_object_or_404(Lead, pk=pk)
    if not _may_touch(request.user, obj):
        return redirect("leads")
    old = _type_text(obj.customer_type, obj.dcr_choice, obj.system_type, obj.system_other)
    obj.customer_type, obj.dcr_choice, obj.system_type, obj.system_other = _read_type(request.POST)
    new = _type_text(obj.customer_type, obj.dcr_choice, obj.system_type, obj.system_other)
    if new != old:
        obj.save(update_fields=["customer_type", "dcr_choice", "system_type", "system_other"])
        _lead_log(obj, request.user, "type", "changed the type from %s to %s" % (old, new), alert=False)
        messages.success(request, "Updated the type of %s: %s." % (obj.customer_name, new))
    return redirect(request.POST.get("next_url") if (request.POST.get("next_url") or "").startswith("/leads/") else "leads")



def _set_loan(lead, user, want):
    """Tick / untick 'Bank loan customer' on a lead.  Ticking opens the loan file (documents stage); unticking removes it only if nothing was entered yet."""
    from . import loans
    from .models import BankLoan
    loan = BankLoan.objects.filter(lead=lead).first()
    if want and loan is None:
        BankLoan.objects.create(lead=lead, owner=loans._owner_default())
        _lead_log(lead, user, "note", "marked as a bank loan customer", alert=False)
    elif not want and loan is not None and loan.status == BankLoan.DOCS and not (loan.bank or loan.branch or loan.amount or loan.notes or loan.applied_on):
        loan.delete()
        _lead_log(lead, user, "note", "no longer a bank loan customer", alert=False)


def _bda_resolve(raw):
    """-> the BDA's name as saved.  The same person typed in another spelling (capitals, extra spaces) gets the saved spelling; a new name is added to the BDA list."""
    from .models import BDA
    name = " ".join((raw or "").split())[:120]
    if not name:
        return ""
    found = next((b for b in BDA.objects.all() if b.name.casefold() == name.casefold()), None)
    if found:
        if not found.active:
            found.active = True
            found.save(update_fields=["active"])
        return found.name
    return BDA.objects.create(name=name).name


def _bda_names():
    from .models import BDA
    return list(BDA.objects.filter(active=True).values_list("name", flat=True))


def lead_new(request):
    people = [u for u in User.objects.filter(is_active=True).order_by("first_name", "username")]
    error = ""
    values = {"customer_name": "", "phone": "", "area": "", "need_choice": "call", "other_text": "", "priority": "medium", "note": "", "assigned_to": "", "assigned_to2": "",
              "customer_type": "", "dcr_choice": "", "system_type": "", "system_other": "", "map_link": "", "site_visit_by": "", "quotation_by": "", "call_by": "", "bank_loan": "", "bda_name": "", "campaign_name": ""}
    if request.method == "GET":          # the chat button opens this form with the details it understood (the person checks and saves)
        for k in values:
            if request.GET.get(k):
                values[k] = request.GET[k].strip()[:500]
    if request.method == "POST":
        values = {k: request.POST.get(k, "").strip() for k in values}
        person = User.objects.filter(pk=values["assigned_to"], is_active=True).first() if values["assigned_to"].isdigit() else None
        person2 = User.objects.filter(pk=values["assigned_to2"], is_active=True).first() if values["assigned_to2"].isdigit() else None
        need = values["need_choice"] if values["need_choice"] in ("call", "visit", "call,visit", "other") else ""
        if need == "other" and not values["other_text"]:
            need = ""
            error = "Type what has to be done."
        if error:
            pass
        elif not values["customer_name"]:
            error = "Type the customer's name."
        elif values["priority"] not in ("hot", "medium", "cold"):
            error = "Choose Cold, Medium or Hot."
        elif not need:
            error = "Choose what should be done."
        elif not person:
            error = "Choose who gets this lead."
        elif person2 and person2.id == person.id:
            error = "The two people must be different."
        if not error:
            ctype, dcr, stype, sother = _read_type(values)
            lead = Lead.objects.create(campaign=campaigns.resolve(values["campaign_name"]), bda_name=_bda_resolve(values["bda_name"]), customer_type=ctype, dcr_choice=dcr, system_type=stype, system_other=sother, map_link=values["map_link"][:500], customer_name=values["customer_name"], phone=values["phone"], area=values["area"],
                                       need=need, need_other=values["other_text"] if need == "other" else "", priority=values["priority"], note=values["note"],
                                       entered_by=request.user, assigned_to=person, assigned_to2=person2)
            from . import lead_dates
            lead.site_visit_by, lead.quotation_by, lead.call_by = lead_dates.parse(values["site_visit_by"]), lead_dates.parse(values["quotation_by"]), lead_dates.parse(values["call_by"])
            lead.next_step = _auto_next(lead)
            lead.save(update_fields=["next_step", "site_visit_by", "quotation_by", "call_by"])
            if lead.site_visit_by or lead.quotation_by or lead.call_by:
                try:
                    lead_dates.sync_tasks(lead, request.user)
                except Exception:
                    pass
            _save_bill(lead, request.FILES.getlist("bill"))
            _save_subsidy(lead, request.POST, request.FILES, dcr, bool(values["bank_loan"]))
            _set_loan(lead, request.user, bool(values["bank_loan"]))
            for target in (person, person2):
              if target and target.id != request.user.id:
                try:
                    notify.send_push(target, "New %s lead from %s" % (lead.get_priority_display(), _person(request.user)),
                                     "%s - %s" % (lead.customer_name, ", ".join(lead.need_list)), reverse("leads"))
                except Exception:
                    pass
            return redirect("leads")
    return render(request, "portal/lead_new.html", {
        "people": [{"id": u.id, "name": _person(u)} for u in people], "values": values, "error": error, "bdas": _bda_names(), "campaign_names": campaigns.names(),
        "sub": {k: request.POST.get("sub_" + k, "") for k in ("village", "body", "job", "email")}, "doc_ids": {}})


@require_POST
def lead_unvisit(request, pk):
    """Take back a site visit that was marked done by mistake: removes the visit lines from the history and opens the site-visit task again."""
    obj = get_object_or_404(Lead, pk=pk)
    if not _may_touch(request.user, obj):
        return redirect("leads")
    n = LeadEvent.objects.filter(lead=obj, kind__in=("visit", "site")).delete()[0]
    from . import lead_dates
    for t in Task.objects.filter(details__contains=lead_dates.tag(obj, "site"), done=True):
        t.done, t.done_at = False, None
        t.save(update_fields=["done", "done_at"])
    obj = Lead.objects.prefetch_related("events").get(pk=obj.pk)
    obj.next_step = _auto_next(obj)
    obj.save(update_fields=["next_step"])
    try:
        lead_dates.sync_tasks(obj, request.user)
    except Exception:
        pass
    LeadEvent.objects.create(lead=obj, by=request.user, kind="note", text="site visit mark removed by %s" % _person(request.user))
    messages.success(request, "Site visit mark removed for %s." % obj.customer_name if n else "No site visit mark to remove.")
    return redirect(request.POST.get("next_url") if (request.POST.get("next_url") or "").startswith("/leads/") else "leads")


def lead_edit(request, pk):
    """Change a lead after it was created: details, people, dates, location and the electricity bill photo."""
    obj = get_object_or_404(Lead, pk=pk)
    if not _may_touch(request.user, obj):
        messages.warning(request, "Only the person who entered this lead, the people it is given to, or the lead heads can edit it.")
        return redirect("leads")
    people = [u for u in User.objects.filter(is_active=True).order_by("first_name", "username")]
    error = ""
    need0 = obj.need if obj.need in ("call", "visit", "call,visit") else "other"
    values = {"customer_name": obj.customer_name, "phone": obj.phone, "area": obj.area, "need_choice": need0, "other_text": obj.need_other,
              "priority": obj.priority, "note": obj.note, "assigned_to": str(obj.assigned_to_id or ""), "assigned_to2": str(obj.assigned_to2_id or ""),
              "customer_type": obj.customer_type, "dcr_choice": obj.dcr_choice, "system_type": obj.system_type, "system_other": obj.system_other,
              "map_link": obj.map_link, "site_visit_by": obj.site_visit_by.isoformat() if obj.site_visit_by else "",
              "quotation_by": obj.quotation_by.isoformat() if obj.quotation_by else "",
              "call_by": obj.call_by.isoformat() if obj.call_by else "",
              "bank_loan": "1" if BankLoan.objects.filter(lead=obj).exists() else "", "bda_name": obj.bda_name,
              "campaign_name": obj.campaign.name if obj.campaign_id else ""}
    if request.method == "POST":
        values = {k: request.POST.get(k, "").strip() for k in values}
        person = User.objects.filter(pk=values["assigned_to"], is_active=True).first() if values["assigned_to"].isdigit() else None
        person2 = User.objects.filter(pk=values["assigned_to2"], is_active=True).first() if values["assigned_to2"].isdigit() else None
        need = values["need_choice"] if values["need_choice"] in ("call", "visit", "call,visit", "other") else ""
        if not values["customer_name"]:
            error = "Type the customer's name."
        elif need == "other" and not values["other_text"]:
            error = "Type what has to be done."
        elif values["priority"] not in ("hot", "medium", "cold"):
            error = "Choose Cold, Medium or Hot."
        elif not need:
            error = "Choose what should be done."
        elif not person:
            error = "Choose who gets this lead."
        elif person2 and person2.id == person.id:
            error = "The two people must be different."
        if not error:
            from . import lead_dates
            old = (obj.assigned_to_id, obj.assigned_to2_id)
            ctype, dcr, stype, sother = _read_type(values)
            obj.customer_type, obj.dcr_choice, obj.system_type, obj.system_other = ctype, dcr, stype, sother
            obj.bda_name = _bda_resolve(values["bda_name"])
            obj.campaign = campaigns.resolve(values["campaign_name"])
            obj.map_link, obj.customer_name, obj.phone, obj.area = values["map_link"][:500], values["customer_name"], values["phone"], values["area"]
            obj.need, obj.need_other, obj.priority, obj.note = need, values["other_text"] if need == "other" else "", values["priority"], values["note"]
            obj.assigned_to, obj.assigned_to2 = person, person2
            obj.site_visit_by, obj.quotation_by, obj.call_by = lead_dates.parse(values["site_visit_by"]), lead_dates.parse(values["quotation_by"]), lead_dates.parse(values["call_by"])
            obj.save()
            for pid in request.POST.getlist("delete_bill"):
                if pid.isdigit():
                    SitePhoto.objects.filter(lead=obj, pk=int(pid), caption=BILL).delete()
            added = _save_bill(obj, request.FILES.getlist("bill"))
            _save_subsidy(obj, request.POST, request.FILES, dcr, bool(values["bank_loan"]))
            _set_loan(obj, request.user, bool(values["bank_loan"]))
            try:
                lead_dates.sync_tasks(obj, request.user)
            except Exception:
                pass
            _lead_log(obj, request.user, "note", "Lead edited" + (" - electricity bill added" if added else ""), alert=False)
            for target in (person, person2):
                if target and target.id not in old and target.id != request.user.id:
                    try:
                        notify.send_push(target, "Lead given to you by %s" % _person(request.user), obj.customer_name, reverse("leads"))
                    except Exception:
                        pass
            messages.success(request, "Lead saved." + (" Bill photo added." if added else ""))
            return redirect("leads")
    bills = list(SitePhoto.objects.filter(lead=obj, caption=BILL).values_list("id", flat=True))
    return render(request, "portal/lead_new.html", {
        "people": [{"id": u.id, "name": _person(u)} for u in people], "values": values, "error": error,
        "editing": obj, "bills": bills, "bdas": _bda_names(), "campaign_names": campaigns.names(),
        "sub": {k: request.POST.get("sub_" + k, "") for k in ("village", "body", "job", "email")} if request.method == "POST" else obj.subsidy_data,
        "doc_ids": _doc_ids(obj)})


@require_POST
def lead_done(request, pk):
    obj = get_object_or_404(Lead, pk=pk)
    if request.user.id not in (obj.assigned_to_id, obj.assigned_to2_id):      # only the assigned person marks a lead done / opens it again
        messages.warning(request, "Only the person this lead is assigned to can mark it done or open it again.")
        return redirect(request.POST.get("next") if (request.POST.get("next") or "").startswith("/leads/") else "leads")
    obj.done = not obj.done
    obj.save(update_fields=["done"])
    messages.success(request, "%s marked done. It is hidden from the open list - tap \"Include done\" to see it again." % obj.customer_name if obj.done
                     else "%s is open again." % obj.customer_name)
    return redirect(request.POST.get("next") if (request.POST.get("next") or "").startswith("/leads/") else "leads")


def home(request):
    """The home tiles (and the red margin notice for a director).  The payment collection, sales target and dashboard are on the Sales page."""
    margin_alert = None
    if _is_director(request.user):         # the red notice on the first page: quotations given below the calculated price
        try:
            from quotations import low_margin
            since = timezone.localdate()          # only TODAY's quotations that this person has not opened yet
            seen = set(request.session.get("margin_seen") or [])
            found = [r for r in low_margin.rows(limit=300) if r["date"] and r["date"] >= since and r["id"] not in seen]
            if found:
                margin_alert = {"count": len(found), "latest": found[:3]}
        except Exception:
            margin_alert = None
    return render(request, "portal/home.html", {"margin_alert": margin_alert, "name": request.user.get_full_name() or request.user.get_username()})


def sales_home(request):
    """Sales: the Leads and Quotation buttons, then the payment collection, the sales target and (directors, lead heads) the dashboard."""
    show_dash = _is_director(request.user) or _is_lead_head(request.user)
    rng = request.GET.get("r") if request.GET.get("r") in ("month", "quarter", "year") else "month"
    periods = _periods(sales.for_user(request.user), director=_is_director(request.user))
    try:
        coll = payments.build(request.user, _is_director(request.user))
    except Exception:           # the page must open even if the payment tables are not ready
        coll = None
    dash = dashboard.build(rng) if show_dash else None
    try:
        if dash and dash.get("attention"):
            dash["attention_total"] = sum(a["n"] for a in dash["attention"])
    except Exception:
        pass
    return render(request, "portal/sales_home.html", {"coll": coll, "dash": dash, "rng": rng, "periods": periods,
                                                      "is_director": _is_director(request.user), "show_collections": coll is not None, "show_summary": show_dash})


def daily_summary(request):
    """The morning summary for the directors: the portal's numbers, written up by Claude (see ai_summary.py)."""
    if not (_is_director(request.user) or _is_lead_head(request.user)):
        return redirect("home")
    from . import ai_summary
    from urllib.parse import quote
    s = ai_summary.build(7 if request.GET.get("week") else 1)
    wa = "https://wa.me/?text=" + quote(ai_summary.whatsapp_text(s["data"], s["text"]))
    return render(request, "portal/summary.html", {"s": s, "wa": wa})


@login_not_required
@csrf_exempt
def summary_send(request):
    """For a daily scheduler (e.g. cron-job.org at 8 am): /summary/send/?token=...  pushes the summary to the directors.
    The token is the SUMMARY_TOKEN setting on Render; without it this does nothing."""
    import hmac
    token = os.environ.get("SUMMARY_TOKEN", "")
    if not token or not hmac.compare_digest(request.GET.get("token", "").encode(), token.encode()):
        return JsonResponse({"ok": False}, status=403)
    from . import ai_summary
    return JsonResponse({"ok": True, "sent": ai_summary.send_to_directors()})


def accounts_home(request):
    """Accounts as tiles: money in (Receivables, Received, Customers, To confirm), money out (Payables, Proformas, Advances, Vendors) and Procurement.
    A person with limited Accounts access (a sales person) sees only the money-in tiles."""
    ctx = {"limited": False, "n_confirm": 0, "n_wait": 0, "n_receipts": 0, "n_unchecked": 0}
    try:
        from finance import views as fv
        from finance.receivables import limited
        ctx.update(fv._ctx(request, ""))
        ctx["limited"] = bool(limited(request.user))
    except Exception:
        pass
    return render(request, "portal/accounts_home.html", ctx)


def targets(request):
    """Everybody's target, achieved and percent: for the sales people and the directors only."""
    previous = request.GET.get("q") == "prev"
    periods = _periods(sales.for_user(request.user, previous=previous), director=_is_director(request.user))
    if not periods and not previous:
        return redirect("home")
    return render(request, "portal/targets.html", {"periods": periods, "previous": previous})


def collections(request):
    """Payment collected / still to collect.  Everybody sees the whole company and every region first; a director then sees every person and every
    pending customer, a sales person his own total and his own pending customers."""
    director = _is_director(request.user)
    view = request.GET.get("v") if request.GET.get("v") in ("person", "region", "both") else "both"
    data = payments.build(request.user, director, request.GET.get("person", "") if director else "", request.GET.get("region", "") if director else "")
    for p in data["projects"]:
        p["can_edit"] = True            # the list is already limited to his own customers (a director may edit all)
    return render(request, "portal/collections.html", {"d": data, "director": director, "view": view, "today": timezone.localdate().isoformat(),
                                                       "stages": Payment.STAGES})


CONFIRMERS = {"fousan", "fouzan", "admin"}                       # besides Accounts and the directors, these people confirm customer payments


def _can_confirm_money(user):
    """Accounts, a director, a superuser or a named confirmer (Fousan): their payment entries and confirmations count at once."""
    names = {(user.get_username() or "").lower(), (user.first_name or "").lower(), (getattr(getattr(user, "portal_profile", None), "sales_name", "") or "").lower()}
    if names & CONFIRMERS or user.is_staff:                # a portal admin (Django admin user) can do it too
        return True
    try:
        from store.views import is_accounts, is_boss
        return bool(user.is_superuser or _is_director(user) or is_accounts(user) or is_boss(user))
    except Exception:
        return bool(user.is_superuser or _is_director(user))


@require_POST
def collection_pay(request, pk):
    """The sales person of the customer (or a director) records a payment received."""
    from decimal import Decimal, InvalidOperation
    from django.db.models import F
    c = get_object_or_404(Collection, pk=pk)
    if not (_can_confirm_money(request.user) or payments.can_edit(request.user, c, _is_director(request.user))):
        messages.error(request, "This customer belongs to another sales person.")
        return redirect("collections")
    try:
        amount = Decimal(request.POST.get("amount", "").replace(",", "").strip())
        date = datetime.date.fromisoformat(request.POST.get("date") or timezone.localdate().isoformat())
    except (InvalidOperation, ValueError):
        amount, date = None, None
    if not amount or amount <= 0 or date > timezone.localdate():
        messages.error(request, "Enter the amount, and a date that is not in the future.")
    else:
        stage = "advance" if not c.payments.exists() else "other"      # the first payment is the Advance, the next ones are Payment 1, Payment 2 ... (shown by pay_labels)
        auto = _can_confirm_money(request.user)          # Accounts / a director: counted at once.  A sales person's entry waits for Accounts.
        new_pay = Payment.objects.create(collection=c, amount=amount, date=date, stage=stage, note=request.POST.get("note", "")[:200], entered_by=request.user,
                                         confirmed=auto, confirmed_by=request.user if auto else None, confirmed_on=timezone.localdate() if auto else None)
        payments.tell_accounts(new_pay, request.user)
        if auto:
            Collection.objects.filter(pk=c.pk).update(received=F("received") + amount)
            messages.success(request, "Payment recorded for %s." % c.customer)
        else:
            messages.success(request, "Payment noted for %s. It counts once Accounts confirms it with the bank." % c.customer)
    return redirect(request.POST.get("next") or "collections")


@require_POST
def collection_pay_delete(request, pk):
    """Remove a wrong entry: the person who entered it (same day) or a director.  The total goes down by that amount."""
    from django.db.models import F
    pay = get_object_or_404(Payment, pk=pk)
    director = _is_director(request.user) or _can_confirm_money(request.user)       # Accounts and Fousan remove entries like a director
    if pay.from_sheet and not director:
        messages.error(request, "Only a director can remove an entry that came from the sheet.")
    elif not (director or (pay.entered_by_id == request.user.id and pay.created_at.date() == timezone.now().date())):
        messages.error(request, "Only a director can remove this payment now.")
    else:
        if pay.confirmed:
            Collection.objects.filter(pk=pay.collection_id).update(received=F("received") - pay.amount)
        pay.delete()
        messages.success(request, "Payment removed.")
    return redirect(request.POST.get("next") or "collections")


User = get_user_model()
BLUE, GREEN, ORANGE, RED, GREY = "#3B73B9", "#2e9e5b", "#E8730C", "#d64545", "#9aa5b4"


def _safe_next(request, default):
    target = request.POST.get("next") or request.GET.get("next") or ""
    return target if target.startswith("/task/") else default


TASK_COLORS = ["#0E9F8E", "#7C4DDB", "#D6459A", "#5B5BD6", "#7A9A1E", "#A23BA8", "#1C8C6E", "#8B5E3C", "#00838F", "#8E44AD", "#C0A020", "#2E7D32"]   # no orange, no red (red/grey are kept for overdue / done)


def task_color(task):
    """Each kind of task has its own colour (blues, greens, purples - no orange); the same kind always gets the same one."""
    return TASK_COLORS[task.task_type_id % len(TASK_COLORS)]


def service_color(name):
    """A service other than cleaning (inverter fixing, ...) keeps one colour per service name; cleaning stays blue."""
    import zlib
    return TASK_COLORS[zlib.crc32((name or "").strip().lower().encode()) % len(TASK_COLORS)]


def _task_row(task, user):
    """One task as the pages and the calendar show it."""
    return {"color": task_color(task),
        "id": task.id, "type": task.task_type.name, "details": task.details,
        "by": notify.name_of(task.created_by), "to": notify.name_of(task.assigned_to),
        "added": "%d %s" % (timezone.localtime(task.created_at).day, timezone.localtime(task.created_at).strftime("%b")),
        "due": task.due_text(), "left": task.left_text(), "done": task.done, "overdue": task.overdue,
        "mine": task.assigned_to_id == user.id, "self": bool(task.created_by_id and task.created_by_id == task.assigned_to_id),
        "url": reverse("task_detail", args=[task.id]),
    }


def task(request):
    """The Task page: the calendar (schedules + tasks), who gave what, and the button to give a task."""
    from . import viewmode
    base = Task.objects.select_related("task_type", "created_by", "assigned_to")
    if viewmode.mine_mode(request):                       # a director in My view sees only the tasks given to him
        base = base.filter(assigned_to=request.user)
    tasks = list(base.filter(done=False))
    recent_done = list(base.filter(done=True).order_by("-done_at")[:10])
    rows = [_task_row(t, request.user) for t in tasks + recent_done]
    people = sorted({r["to"] for r in rows})
    directory = [{"name": t.name, "people": [{"name": a.user.get_full_name() or a.user.get_username(), "note": a.note}
                                             for a in t.assignments.all() if a.user.is_active]}
                 for t in TaskType.objects.prefetch_related("assignments__user")]
    return render(request, "portal/task.html", {
        "rows": rows, "people": people, "directory": directory,
        "pending_mine": sum(1 for t in tasks if t.assigned_to_id == request.user.id),
    })


def task_events(request):
    """JSON for the calendar: the cleaning / service schedule AND the tasks, between ?start and ?end."""
    def day(value, default):
        try:
            return datetime.date.fromisoformat((value or "")[:10])
        except ValueError:
            return default
    today = timezone.localdate()
    start = day(request.GET.get("start"), today - datetime.timedelta(days=40))
    end = day(request.GET.get("end"), today + datetime.timedelta(days=80))
    events = []

    from . import viewmode
    cal = Task.objects.select_related("task_type", "created_by", "assigned_to").filter(due_date__gte=start, due_date__lt=end)
    if viewmode.mine_mode(request):
        cal = cal.filter(assigned_to=request.user)
    for t in cal:
        row = _task_row(t, request.user)
        color = GREY if t.done else row["color"]            # each kind of task has its own colour; overdue shows with a ! in front
        events.append({
            "id": "t%d" % t.id, "title": "%s%s · %s→%s" % ("! " if (t.overdue and not t.done) else "", t.task_type.name, row["by"].split(" ")[0], row["to"].split(" ")[0]),
            "start": t.due_date.isoformat() + ("T" + t.due_time.strftime("%H:%M:%S") if t.due_time else ""),
            "allDay": t.due_time is None, "backgroundColor": color, "borderColor": color,
            "extendedProps": dict(row, kind="task", person=row["to"]),
        })

    try:
        from cleaning.models import CleaningSchedule
        schedules = (CleaningSchedule.objects.select_related("customer", "site", "assigned_to", "service_type")
                     .filter(scheduled_date__gte=start, scheduled_date__lt=end).exclude(status="Cancelled"))
        for s in schedules:
            service = s.service_name
            cleaning = service.strip().lower() == "cleaning"
            name = s.get_customer_name() or ""
            color = GREY if s.status == "Completed" else (BLUE if cleaning else service_color(service))
            events.append({
                "id": "s%d" % s.id, "title": name if cleaning else "%s – %s" % (service, name),
                "start": s.scheduled_date.isoformat() + ("T" + s.scheduled_time.strftime("%H:%M:%S") if s.scheduled_time else ""),
                "allDay": s.scheduled_time is None, "backgroundColor": color, "borderColor": color,
                "extendedProps": {
                    "kind": "cleaning" if cleaning else "service", "type": service, "customer": name,
                    "place": s.get_location() or "", "status": s.status, "notes": s.notes or "",
                    "person": notify.name_of(s.assigned_to) if s.assigned_to_id else "",
                },
            })
    except Exception:                       # the calendar still shows the tasks if the Service tables are not ready
        pass
    return JsonResponse(events, safe=False)


def task_new(request):
    """Give a task: pick the task, then only the people who do that task are shown."""
    types = list(TaskType.objects.prefetch_related("assignments__user"))
    crew = {str(t.id): [{"id": a.user_id, "name": a.user.get_full_name() or a.user.get_username(), "note": a.note}
                        for a in t.assignments.all() if a.user.is_active] for t in types}
    error = ""
    values = {"type": request.GET.get("type", ""), "person": "", "details": "", "due_date": request.GET.get("date", ""), "due_time": ""}
    if request.method == "POST":
        values = {k: request.POST.get(k, "").strip() for k in values}
        task_type = TaskType.objects.filter(pk=values["type"] or 0).first() if values["type"].isdigit() else None
        person = task_type.people.filter(pk=values["person"], is_active=True).first() if task_type and values["person"].isdigit() else None
        try:
            due_date = datetime.date.fromisoformat(values["due_date"])
        except ValueError:
            due_date = None
        due_time = None
        if values["due_time"]:
            try:
                due_time = datetime.time.fromisoformat(values["due_time"])
            except ValueError:
                error = "The time is not valid."
        if not task_type:
            error = "Choose the task."
        elif not person:
            error = "Choose a person who does this task."
        elif not due_date:
            error = "Choose the due date."
        if not error:
            created = Task.objects.create(task_type=task_type, details=values["details"], created_by=request.user,
                                          assigned_to=person, due_date=due_date, due_time=due_time)
            notify.send_push(person, "New task from %s" % notify.name_of(request.user),
                             "%s – due %s" % (task_type.name, created.due_text()), reverse("task_mine"))
            return redirect(reverse("task_detail", args=[created.id]) + "?new=1")
    return render(request, "portal/task_new.html", {"types": types, "crew": crew, "values": values, "error": error})


def task_detail(request, pk):
    obj = get_object_or_404(Task.objects.select_related("task_type", "created_by", "assigned_to"), pk=pk)
    link = request.build_absolute_uri(reverse("task_mine"))
    can_finish = request.user.is_superuser or request.user.id in (obj.assigned_to_id, obj.created_by_id)
    try:
        from . import lead_dates
        task_lead = lead_dates.lead_of_task(obj)[0]
    except Exception:
        task_lead = None
    return render(request, "portal/task_detail.html", {
        "task_lead": task_lead, "t": obj, "row": _task_row(obj, request.user), "new": request.GET.get("new") == "1", "can_finish": can_finish,
        "wa_link": notify.whatsapp_link(obj, link), "has_number": bool(notify.whatsapp_number(obj.assigned_to)),
        "message": notify.message_text(obj, link),
    })


def task_mine(request):
    """My tasks (newest first) and the tasks I gave."""
    base = Task.objects.select_related("task_type", "created_by", "assigned_to")
    mine = [_task_row(t, request.user) for t in base.filter(assigned_to=request.user, done=False).order_by("-created_at", "-id")]
    finished = [_task_row(t, request.user) for t in base.filter(assigned_to=request.user, done=True).order_by("-done_at")[:10]]
    given = [_task_row(t, request.user) for t in base.filter(created_by=request.user).order_by("done", "due_date")[:40]]
    return render(request, "portal/task_mine.html", {
        "mine": mine, "finished": finished, "given": given,
        "push_on": notify.push_enabled(), "vapid_key": os.environ.get("VAPID_PUBLIC_KEY", ""),
        "has_phone": PushSubscription.objects.filter(user=request.user).exists(),
    })


@require_POST
def task_reschedule(request, pk):
    """Change the date (and time) of a task.  A task that came from a lead's "Site visit by" / "Quotation by" date moves the lead's date too."""
    obj = get_object_or_404(Task, pk=pk)
    back = _safe_next(request, reverse("task_detail", args=[obj.pk]))
    if not (request.user.is_superuser or request.user.id in (obj.assigned_to_id, obj.created_by_id)):
        return redirect(back)
    try:
        due_date = datetime.date.fromisoformat((request.POST.get("due_date") or "").strip())
    except ValueError:
        messages.warning(request, "Choose a date.")
        return redirect(back)
    raw_time = (request.POST.get("due_time") or "").strip()
    try:
        due_time = datetime.time.fromisoformat(raw_time) if raw_time else None
    except ValueError:
        due_time = None
    obj.due_date, obj.due_time = due_date, due_time
    obj.save(update_fields=["due_date", "due_time"])
    try:
        from . import lead_dates
        lead, kind = lead_dates.lead_of_task(obj)
        if lead is not None:
            field = "site_visit_by" if kind == "site" else "quotation_by"
            if getattr(lead, field) != due_date:
                setattr(lead, field, due_date)
                lead.save(update_fields=[field])
                _lead_log(lead, request.user, "dates", "moved the %s date to %s (from the task)" % ("site visit" if kind == "site" else "quotation", due_date.strftime("%d %b %Y")), alert=False)
                lead_dates.sync_tasks(Lead.objects.prefetch_related("events").get(pk=lead.pk), request.user)
    except Exception:
        pass
    messages.success(request, "Date changed to %s." % due_date.strftime("%d %b %Y"))
    return redirect(back)


@require_POST
def task_done(request, pk):
    obj = get_object_or_404(Task, pk=pk)
    if not (request.user.is_superuser or request.user.id in (obj.assigned_to_id, obj.created_by_id)):
        return redirect("task_mine")
    if request.POST.get("undo"):
        obj.done, obj.done_at = False, None
    else:
        try:                                              # a lead's Site visit task can be ticked only after the site form is filled
            from . import lead_dates
            glead, gkind = lead_dates.lead_of_task(obj)
            if glead is not None and gkind == "site" and not _site_ready(glead):
                messages.warning(request, "Fill in the site details (roof size or a photo) for %s first - the task is ticked automatically when you save them." % glead.customer_name)
                return redirect(reverse("lead_site", args=[glead.pk]))
        except Exception:
            pass
        try:                                              # "WON but site visit not done": the site details form opens first; saving it ticks this task
            import re as _re
            m = _re.search(r"\[lead:(\d+):won\]", obj.details or "")
            wlead = Lead.objects.prefetch_related("events").filter(pk=int(m.group(1))).first() if m else None
            if wlead is not None and not wlead.lost and not _site_ready(wlead):
                messages.warning(request, "Fill in the site details (roof size or a photo) for %s - this task is ticked when you save them." % wlead.customer_name)
                return redirect(reverse("lead_site", args=[wlead.pk]))
        except Exception:
            pass
        obj.done, obj.done_at = True, timezone.now()
        try:                                              # a lead's Site visit task ticked here = the site visit is done on the lead too
            from . import lead_dates
            lead, kind = lead_dates.lead_of_task(obj)
            if lead is not None and kind == "site" and not lead_dates.site_done(lead):
                _lead_log(lead, request.user, "visit", "did the site visit (task marked done)")
        except Exception:
            pass
        if obj.created_by_id and obj.created_by_id != request.user.id:
            notify.send_push(obj.created_by, "Task done", "%s finished: %s" % (notify.name_of(request.user), obj.task_type.name), reverse("task"))
    obj.save(update_fields=["done", "done_at"])
    return redirect(_safe_next(request, reverse("task_mine")))


@require_POST
def push_subscribe(request):
    try:
        data = json.loads(request.body.decode("utf-8"))
        endpoint, keys = data["endpoint"], data["keys"]
        PushSubscription.objects.update_or_create(endpoint=endpoint[:500], defaults={
            "user": request.user, "p256dh": keys["p256dh"], "auth": keys["auth"]})
    except (ValueError, KeyError, TypeError):
        return JsonResponse({"ok": False}, status=400)
    return JsonResponse({"ok": True})


@require_POST
def push_test(request):
    """Sends a test alert to every phone of this person and says WHY when nothing could be sent."""
    if not notify.push_enabled():
        return JsonResponse({"sent": 0, "why": "The alert keys (VAPID) are not set on the server."})
    try:
        from pywebpush import WebPushException, webpush
    except ImportError:
        return JsonResponse({"sent": 0, "why": "The alert library (pywebpush) is not installed on the server."})
    subs = list(PushSubscription.objects.filter(user=request.user))
    if not subs:
        return JsonResponse({"sent": 0, "why": "No phone or computer is saved for you yet. Tap 'Turn on alerts' first."})
    payload = json.dumps({"title": "Dehlsen test alert", "body": "Phone alerts are working.", "url": reverse("task_mine")})
    claims = {"sub": os.environ.get("VAPID_EMAIL", "mailto:admin@example.com")}
    sent, errors = 0, []
    for sub in subs:
        try:
            webpush(subscription_info={"endpoint": sub.endpoint, "keys": {"p256dh": sub.p256dh, "auth": sub.auth}}, data=payload,
                    vapid_private_key=os.environ["VAPID_PRIVATE_KEY"], vapid_claims=dict(claims), timeout=8)
            sent += 1
        except WebPushException as error:
            status = getattr(getattr(error, "response", None), "status_code", None)
            errors.append("%s %s" % (status or "", str(error)[:160]))
        except Exception as error:
            errors.append("%s: %s" % (type(error).__name__, str(error)[:160]))
    return JsonResponse({"sent": sent, "saved": len(subs), "why": " | ".join(errors[:2])})


@require_POST
def push_unsubscribe(request):
    """Settings: this phone's alerts are switched off, so forget it."""
    try:
        endpoint = json.loads(request.body.decode("utf-8"))["endpoint"]
    except (ValueError, KeyError, TypeError):
        return JsonResponse({"ok": False}, status=400)
    PushSubscription.objects.filter(user=request.user, endpoint=endpoint[:500]).delete()
    return JsonResponse({"ok": True})


def settings_page(request):
    """Settings: light or dark look, and alerts for this phone. Both are per device."""
    return render(request, "portal/settings.html")


@login_not_required
def manifest(request):
    return JsonResponse({
        "id": "/",
        "name": "Dehlsen Energy",
        "short_name": "Dehlsen",
        "description": "Sales, Project, Service and Task",
        "start_url": "/",
        "scope": "/",
        "display": "standalone",
        "orientation": "any",
        "theme_color": "#3B73B9",
        "background_color": "#f4f7fb",
        "lang": "en-IN",
        "icons": [
            {"src": static("portal/icon-192.png"), "sizes": "192x192", "type": "image/png", "purpose": "any maskable"},
            {"src": static("portal/icon-512.png"), "sizes": "512x512", "type": "image/png", "purpose": "any maskable"},
        ],
    }, content_type="application/manifest+json")


@login_not_required
def service_worker(request):
    """Keeps only the icons and the offline page.  Pages with quotations, stock or customers are NEVER stored on the phone."""
    files = [static("portal/icon-192.png"), static("portal/icon-512.png"), "/offline/"]
    script = """
const CACHE = "dehlsen-%(version)s";
const FILES = %(files)s;
self.addEventListener("install", (e) => { e.waitUntil(caches.open(CACHE).then((c) => c.addAll(FILES)).then(() => self.skipWaiting())); });
self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((n) => Promise.all(n.filter((k) => k !== CACHE).map((k) => caches.delete(k)))).then(() => self.clients.claim()));
});
self.addEventListener("fetch", (e) => {
  const r = e.request;
  if (r.method !== "GET") { return; }
  const u = new URL(r.url);
  if (u.origin !== self.location.origin) { return; }
  if (u.pathname.startsWith("/sales/pdf/") || u.pathname.startsWith("/sales/view/") || /\\.pdf$/i.test(u.pathname) || r.headers.has("range")) { return; }   // PDFs and partial-file requests go straight to the network (iPhone Safari fails when a service worker answers them)
  if (r.mode === "navigate") { e.respondWith(fetch(r).catch(() => caches.match("/offline/"))); return; }
  if (u.pathname.startsWith("/static/")) { e.respondWith(caches.match(r).then((hit) => hit || fetch(r))); }
});
self.addEventListener("push", (e) => {
  let d = {};
  try { d = e.data.json(); } catch (err) { d = { title: "Dehlsen", body: e.data ? e.data.text() : "" }; }
  e.waitUntil(self.registration.showNotification(d.title || "Dehlsen", {
    body: d.body || "", icon: "/static/portal/icon-192.png", badge: "/static/portal/icon-192.png", data: { url: d.url || "/task/mine/" },
    requireInteraction: true, vibrate: [200, 100, 200], timestamp: Date.now() }));      // stays on screen until it is tapped or swiped away (Android / computer); the phone decides how it pops up
});
self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  const url = (e.notification.data && e.notification.data.url) || "/task/mine/";
  e.waitUntil(clients.matchAll({ type: "window", includeUncontrolled: true }).then((list) => {
    for (const c of list) { if ("focus" in c) { c.navigate(url); return c.focus(); } }
    return clients.openWindow(url);
  }));
});
""" % {"version": CACHE_VERSION, "files": json.dumps(files)}
    response = HttpResponse(script, content_type="text/javascript")
    response["Service-Worker-Allowed"] = "/"
    response["Cache-Control"] = "no-cache"
    return response


@login_not_required
def offline(request):
    return render(request, "portal/offline.html")
