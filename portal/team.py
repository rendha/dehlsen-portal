"""The Team tile: everybody's name, job title, photo and phone number, with Call and WhatsApp buttons.
Everyone who is logged in can look; only the directors and admins can add people and change them."""
import re

from django.contrib import messages
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .gallery import _shrink
from .models import TeamContact

PHOTO_SIDE = 480
MAX_UPLOAD = 15 * 1024 * 1024


def _digits(s):
    d = re.sub(r"\D", "", s or "")
    return d[-10:] if len(d) >= 10 else d


def _row(n):
    d = _digits(n)
    return {"shown": ("%s %s" % (d[:5], d[5:])) if len(d) == 10 else (n or ""), "tel": "+91" + d if len(d) == 10 else d,
            "wa": "91" + d if len(d) == 10 else d}


def _initials(name):
    parts = [w for w in re.findall(r"[A-Za-z]+", name or "")]
    return ("".join(w[0] for w in parts[:2]) or "?").upper()


def can_manage(user):
    from .views import _is_director          # directors and admins only
    return bool(user.is_authenticated and _is_director(user))


def home(request):
    q = (request.GET.get("q") or "").strip()
    rows = TeamContact.objects.filter(active=True).defer("photo")
    if q:
        rows = rows.filter(name__icontains=q) | rows.filter(phone__contains=q) | rows.filter(phone2__contains=q) | rows.filter(designation__icontains=q)
    people = [{"pk": p.pk, "name": p.name, "designation": p.designation, "has_photo": p.has_photo, "initials": _initials(p.name),
               "numbers": [_row(n) for n in (p.phone, p.phone2) if n]} for p in rows.order_by("sort", "name")]
    return render(request, "portal/team.html", {"people": people, "q": q, "count": len(people), "editor": can_manage(request.user)})


def photo(request, pk):
    p = get_object_or_404(TeamContact.objects.only("id", "photo", "has_photo"), pk=pk)
    if not p.has_photo or not p.photo:
        raise Http404
    resp = HttpResponse(bytes(p.photo), content_type="image/jpeg")
    resp["Cache-Control"] = "private, max-age=600"
    resp["X-Content-Type-Options"] = "nosniff"
    return resp


def edit(request, pk=None):
    if not can_manage(request.user):
        messages.warning(request, "Only the admins can change the team list.")
        return redirect("team")
    person = get_object_or_404(TeamContact.objects.defer("photo"), pk=pk) if pk else None
    if request.method == "POST":
        name = (request.POST.get("name") or "").strip()[:100]
        phone = (request.POST.get("phone") or "").strip()[:30]
        if not name or not phone:
            messages.warning(request, "A name and a phone number are needed.")
            return render(request, "portal/team_edit.html", {"p": person, "v": request.POST})
        p = person or TeamContact()
        p.name, p.phone = name, phone
        p.phone2 = (request.POST.get("phone2") or "").strip()[:30]
        p.designation = (request.POST.get("designation") or "").strip()[:100]
        try:
            p.sort = int(request.POST.get("sort") or p.sort or 0)
        except ValueError:
            pass
        up = request.FILES.get("photo")
        if up:
            if up.size > MAX_UPLOAD:
                messages.warning(request, "That picture is too big (15 MB at most).")
                return render(request, "portal/team_edit.html", {"p": person, "v": request.POST})
            try:
                p.photo, p.has_photo = _shrink(up.read(), PHOTO_SIDE, 82), True
            except Exception:
                messages.warning(request, "Couldn't read that picture. Use a JPG or PNG.")
                return render(request, "portal/team_edit.html", {"p": person, "v": request.POST})
        elif request.POST.get("remove_photo") and person:
            p.photo, p.has_photo = None, False
        if person and not up and not request.POST.get("remove_photo"):
            p.save(update_fields=["name", "phone", "phone2", "designation", "sort"])
        else:
            p.save()
        messages.success(request, "Saved %s." % p.name)
        return redirect("team")
    return render(request, "portal/team_edit.html", {"p": person, "v": None})
