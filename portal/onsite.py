"""On site today: who is where, with a team photo and a site photo.  Contract crews have no login, so anybody with a login can add or
update a line for them (Fidha and Riswan usually do); everybody else updates their own line.  Everyone logged in can look."""
import datetime

from django.contrib import messages
from django.http import Http404, HttpResponse, QueryDict
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .crew import CONTRACTORS
from .gallery import MAX_BYTES, _shrink
from .models import ProjectWork, SiteUpdate
from .project_work import can_edit


def _me(user):
    return (user.first_name or user.get_username()).strip().title()


def _manager(user):
    """Fidha, Riswan, the directors and the owner can change anybody's line; everybody else only their own."""
    return bool(user.is_staff or user.is_superuser or can_edit(user))


def _may_change(user, u):
    return _manager(user) or (u.added_by_id is not None and u.added_by_id == user.pk)


def _day(s):
    try:
        return datetime.date.fromisoformat((s or "").strip())
    except ValueError:
        return timezone.localdate()


def _names(post):
    """The ticked crew names plus any other names typed in, without repeats."""
    seen, out = set(), []
    typed = (post.get("other") or "").replace("\n", ",").split(",")
    for n in list(post.getlist("who")) + typed:
        n = " ".join((n or "").split())
        if n and n.lower() not in seen:
            seen.add(n.lower())
            out.append(n)
    return ", ".join(out)[:200]


def home(request):
    today = timezone.localdate()
    day = _day(request.GET.get("d"))
    rows = SiteUpdate.objects.filter(date=day).defer("team_photo", "site_photo").select_related("added_by").order_by("-updated_at", "-id")
    items = [{"u": u, "may": _may_change(request.user, u), "by": _me(u.added_by) if u.added_by_id else "",
              "at": timezone.localtime(u.updated_at).strftime("%I:%M %p").lstrip("0")} for u in rows]
    nxt = day + datetime.timedelta(days=1)
    return render(request, "portal/onsite.html", {
        "items": items, "day": day, "is_today": day == today, "prev": day - datetime.timedelta(days=1),
        "next": nxt if nxt <= today else None, "count": len(items), "now_count": sum(1 for i in items if i["u"].status == "now"),
        "v": int(timezone.now().timestamp() // 600)})


def _job(request, raw):
    """The Service job (from My jobs) a line is about.  Only the person it is assigned to, or a manager, may update it."""
    try:
        pk = int(raw)
    except (TypeError, ValueError):
        return None
    try:
        from cleaning.models import CleaningSchedule
        s = CleaningSchedule.objects.select_related("service_type").filter(pk=pk).first()
    except Exception:
        return None
    if s is None or not (_manager(request.user) or s.assigned_to_id == request.user.pk):
        return None
    return s


def _job_start(request, job):
    """The form, filled in from the job: the customer, the kind of work and who is there."""
    q = QueryDict(mutable=True)
    q["place"] = (job.get_customer_name() or "")[:150]
    q["work_type"] = "Cleaning" if (job.service_name or "").lower() == "cleaning" else "Service"
    q["status"] = "now"
    q["note"] = ""
    if _manager(request.user):
        who = job.assigned_to
        q["other"] = _me(who) if who is not None else ""
    else:
        q.setlist("who", [_me(request.user)])
    return q


def _form_ctx(request, u, vals=None, error="", job=None):
    people = []
    if not _manager(request.user):
        people.append(("Me", [_me(request.user)]))
    people += CONTRACTORS
    chosen = set()
    other = ""
    if vals is not None:
        chosen = set(x.lower() for x in vals.getlist("who"))
        other = vals.get("other", "")
    elif u is not None:
        known = {n.lower() for _g, ns in people for n in ns}
        names = [n.strip() for n in u.team.split(",") if n.strip()]
        chosen = {n.lower() for n in names if n.lower() in known}
        other = ", ".join(n for n in names if n.lower() not in known)
    elif not _manager(request.user):
        chosen = {_me(request.user).lower()}
    places = list(ProjectWork.objects.order_by("name").values_list("name", flat=True)[:1500])
    return {"u": u, "people": people, "chosen": chosen, "other": other, "places": places, "works": SiteUpdate.WORK, "statuses": SiteUpdate.STATUS,
            "v": vals, "error": error, "job": job}


def form(request, pk=None):
    u = get_object_or_404(SiteUpdate, pk=pk) if pk else None
    if u is not None and not _may_change(request.user, u):
        messages.warning(request, "Only the person who added this line, Fidha, Riswan or the directors can change it.")
        return redirect("onsite")
    job = _job(request, request.POST.get("job") if request.method == "POST" else request.GET.get("job"))
    if job is None and u is not None and u.schedule_id and request.method != "POST":
        job = _job(request, u.schedule_id)
    if request.method != "POST":
        if u is None and job is not None:                       # a line for this job already exists today: open it instead of making a second one
            old = SiteUpdate.objects.filter(schedule_id=job.pk, date=timezone.localdate()).first()
            if old is not None:
                return redirect("onsite_edit", pk=old.pk)
            return render(request, "portal/onsite_form.html", _form_ctx(request, None, _job_start(request, job), "", job))
        return render(request, "portal/onsite_form.html", _form_ctx(request, u, None, "", job))
    post = request.POST
    team, place = _names(post), " ".join((post.get("place") or "").split())[:150]
    work = post.get("work_type") if post.get("work_type") in dict(SiteUpdate.WORK) else "Other"
    status = post.get("status") if post.get("status") in dict(SiteUpdate.STATUS) else "now"
    if not team or not place:
        return render(request, "portal/onsite_form.html", _form_ctx(request, u, post, "Pick who is there and write the customer or place.", job))
    photos = {}
    for key in ("team_photo", "site_photo"):
        f = request.FILES.get(key)
        if f:
            if f.size > MAX_BYTES:
                return render(request, "portal/onsite_form.html", _form_ctx(request, u, post, "That photo is too big (more than 20 MB).", job))
            try:
                photos[key] = _shrink(f.read(), 1280, 78)
            except Exception:
                return render(request, "portal/onsite_form.html", _form_ctx(request, u, post, "That file is not a picture. Choose a photo.", job))
    if u is None:
        u = SiteUpdate(added_by=request.user, date=_day(post.get("date")) if post.get("date") else timezone.localdate())
    if job is not None and not u.schedule_id:
        u.schedule_id = job.pk
    u.team, u.place, u.work_type, u.status = team, place, work, status
    u.note = " ".join((post.get("note") or "").split())[:200]
    u.project = ProjectWork.objects.filter(name__iexact=place).first()
    for key, flag in (("team_photo", "has_team_photo"), ("site_photo", "has_site_photo")):
        if key in photos:
            setattr(u, key, photos[key])
            setattr(u, flag, True)
        elif post.get("remove_" + key):
            setattr(u, key, None)
            setattr(u, flag, False)
    u.updated_at = timezone.now()
    u.save()
    messages.success(request, "Saved. It now shows on On site today too." if u.schedule_id else "Saved.")
    if u.schedule_id and not _manager(request.user):
        return redirect("my_schedule")
    return redirect(reverse("onsite") + "?d=" + u.date.isoformat())


@require_POST
def finish(request, pk):
    u = get_object_or_404(SiteUpdate, pk=pk)
    if _may_change(request.user, u):
        u.status = "now" if u.status == "done" else "done"
        u.updated_at = timezone.now()
        u.save(update_fields=["status", "updated_at"])
    return redirect(reverse("onsite") + "?d=" + u.date.isoformat())


@require_POST
def delete(request, pk):
    u = get_object_or_404(SiteUpdate, pk=pk)
    day = u.date
    if _may_change(request.user, u):
        u.delete()
        messages.success(request, "Removed.")
    return redirect(reverse("onsite") + "?d=" + day.isoformat())


def photo(request, pk, which):
    if which not in ("team", "site"):
        raise Http404
    u = get_object_or_404(SiteUpdate.objects.only("id", "team_photo", "site_photo"), pk=pk)
    data = u.team_photo if which == "team" else u.site_photo
    if not data:
        raise Http404
    resp = HttpResponse(bytes(data), content_type="image/jpeg")
    resp["Cache-Control"] = "private, max-age=3600"
    resp["X-Content-Type-Options"] = "nosniff"
    return resp
