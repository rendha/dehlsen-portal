"""Locate our customer (Sales): our solar installations near a new client.

Exact distances use only customers whose pin came from a Google Maps link (geo_exact).  Customers placed by guessing
from their address are listed apart as "approximate", and are never mixed into the exact list."""
import re
import time

from django.contrib import messages
from django.http import JsonResponse
from django.db.models import Q
from django.db.models.functions import Length
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from cleaning.geo import _service_available, coords_from_text, distance_km, geocode_checked, looks_like_link, text_matches
from .models import ProjectWork

BATCH = 5
RADII = [1, 2, 5, 10, 20, 50]
MIN_ADDR = 15       # only customers with a written site address of at least this many characters are checked
GAP_KM = 5          # a pin further than this from its written address is flagged


def _digits(s):
    return re.sub(r"\D", "", s or "")


def _row(w, d=None):
    return {"w": w, "km": None if d is None else round(d, 1), "exact": w.geo_exact,
            "map": "https://www.google.com/maps?q=%s,%s" % (w.lat, w.lng) if w.lat is not None else ""}


def _centre(q):
    """-> (centre or None, label, kind, found_text, warning)"""
    if looks_like_link(q) or re.match(r"^\s*-?\d{1,3}\.\d+\s*[, ]\s*-?\d{1,3}\.\d+\s*$", q):
        c = coords_from_text(q)
        if c:
            return c, "Google Maps location", "link", "", ""
        return None, "", "", "", "Couldn't read a location from that link. In Google Maps open the place, tap Share, copy the link and paste it here."
    # one of our customers: phone, or the full name exactly
    d = _digits(q)
    pins = ProjectWork.objects.filter(lat__isnull=False).order_by("-geo_exact")
    hit = (pins.filter(phone__icontains=d).first() if len(d) >= 6 else None) or pins.filter(name__iexact=q).first()
    if hit:
        return (hit.lat, hit.lng), "%s (%s)" % (hit.name, hit.location or "our customer"), "customer", "", ""
    # a place name: look it up on the map (checked, so the page can show what it found)
    g = geocode_checked(q)
    if g:
        return (g["lat"], g["lng"]), q.title(), "place", g["found"], ""
    # last: part of a customer's name
    hit = pins.filter(name__icontains=q).first()
    if hit:
        return (hit.lat, hit.lng), "%s (%s)" % (hit.name, hit.location or "our customer"), "customer", "", ""
    return None, "", "", "", "Couldn't find “%s” on the map. Paste the Google Maps link of the place instead; that is exact." % q


def _checkable():
    """Exact pins whose written address is full enough to compare against."""
    return ProjectWork.objects.annotate(_alen=Length("site_address")).filter(geo_exact=True, lat__isnull=False, _alen__gte=MIN_ADDR)


def home(request):
    q = " ".join(request.GET.get("q", "").split())
    try:
        radius = float(request.GET.get("radius", 5))
    except ValueError:
        radius = 5
    radius = min(max(radius, 0.5), 50)

    centre = None; label = kind = found = ""; warning = ""
    exact_in, approx_in, outside = [], [], []
    area = []
    if q:
        centre, label, kind, found, warning = _centre(q)
        if warning:
            messages.warning(request, warning)
    pins = ProjectWork.objects.filter(lat__isnull=False, lng__isnull=False)
    if centre:
        ranked = sorted(((distance_km(centre[0], centre[1], w.lat, w.lng), w) for w in pins), key=lambda t: t[0])
        if kind == "customer":
            ranked = [t for t in ranked if t[0] > 0.01]       # not the customer itself
        for d, w in ranked:
            if d <= radius:
                (exact_in if w.geo_exact else approx_in).append(_row(w, d))
        if not exact_in:
            outside = [_row(w, d) for d, w in ranked if w.geo_exact][:8]
        # no pin at all, but the address/area words match what was typed
        if kind in ("place", "customer"):
            words = q if kind == "place" else (label.split("(")[-1].strip(") "))
            if len(words) >= 3:
                for w in ProjectWork.objects.filter(Q(lat__isnull=True) | Q(lng__isnull=True)):
                    if text_matches(words, "%s %s" % (w.location, w.site_address)):
                        area.append(w)
                        if len(area) >= 30:
                            break

    total = ProjectWork.objects.count()
    n_exact = ProjectWork.objects.filter(geo_exact=True, lat__isnull=False).count()
    n_guess = ProjectWork.objects.filter(geo_exact=False, lat__isnull=False).count()
    missing = ProjectWork.objects.filter(Q(geo_exact=False) | Q(lat__isnull=True)).order_by("name")
    showmiss = request.GET.get("missing") == "1"
    showdiff = request.GET.get("differ") == "1"
    differ = list(ProjectWork.objects.filter(geo_exact=True, geo_gap_km__gt=GAP_KM).order_by("-geo_gap_km")[:60]) if showdiff else []
    n_differ = ProjectWork.objects.filter(geo_exact=True, geo_gap_km__gt=GAP_KM).count()
    n_checked = _checkable().filter(geo_checked=True).count()
    n_unchecked = _checkable().filter(geo_checked=False).count()
    n_noaddr = ProjectWork.objects.filter(geo_exact=True, lat__isnull=False).count() - _checkable().count()
    return render(request, "portal/locate.html", {
        "q": q, "radius": radius, "radii": RADII, "centre": centre, "label": label, "kind": kind, "found": found,
        "centre_map": "https://www.google.com/maps?q=%s,%s" % centre if centre else "",
        "exact_in": exact_in, "approx_in": approx_in, "outside": outside, "area": area,
        "total": total, "n_exact": n_exact, "n_guess": n_guess, "n_none": total - n_exact - n_guess,
        "showdiff": showdiff, "differ": differ, "n_differ": n_differ, "n_checked": n_checked, "n_unchecked": n_unchecked, "n_noaddr": n_noaddr, "gap_km": GAP_KM,
        "showmiss": showmiss, "missing": list(missing[:60]) if showmiss else [], "n_missing": missing.count(),
    })


@require_POST
def fill(request):
    """Places customers until about 7 seconds are used (a slow step must stay well under the server's limit), then stops.
    Map link -> exact; else address text -> approximate.  Press again for the next ones."""
    t0 = time.time()
    todo = ProjectWork.objects.filter(geo_exact=False).filter(
        Q(lat__isnull=True) | (~Q(map_link="") & Q(map_link__isnull=False))).order_by("id")
    skip = set(request.session.get("locate_failed", []))
    ex = ap = 0; failed = []; done = 0
    for w in todo.exclude(id__in=skip)[:60]:
        if time.time() - t0 > 7:
            break
        done += 1
        c = coords_from_text(w.map_link) if w.map_link else None
        if c:
            w.lat, w.lng, w.geo_exact = c[0], c[1], True
            ex += 1
        elif w.lat is None:
            text = " ".join(filter(None, [w.location, w.site_address]))
            g = geocode_checked(text, max_tries=1) if text else None     # one lookup each keeps it quick
            time.sleep(1.1)
            if g:
                w.lat, w.lng, w.geo_exact = g["lat"], g["lng"], False
                ap += 1
            else:
                failed.append(w.id); continue
        else:
            failed.append(w.id); continue
        w.save(update_fields=["lat", "lng", "geo_exact"])
    request.session["locate_failed"] = list(skip | set(failed))
    left = todo.exclude(id__in=request.session["locate_failed"]).count()
    if request.POST.get("ajax"):
        return JsonResponse({"done": done, "left": left, "ok": ex + ap, "failed": len(failed)})
    messages.success(request, "Did %d: %d exact from map links, %d approximate from address, %d could not be placed. %s" % (
        done, ex, ap, len(failed), ("%d still to do: press again." % left) if left else "All done."))
    return redirect("locate")


@require_POST
def check(request):
    """Compares each exact pin with where its written address falls on the map (~7 s per press)."""
    t0 = time.time()
    todo = _checkable().filter(geo_checked=False).order_by("id")
    done = flagged = 0
    for w in todo[:60]:
        if time.time() - t0 > 7 or not _service_available():
            break
        text = " ".join(filter(None, [w.location, w.site_address]))
        gap = None
        if text:
            g = geocode_checked(text, max_tries=1)
            time.sleep(1.1)
            if g:
                gap = round(distance_km(w.lat, w.lng, g["lat"], g["lng"]), 1)
        w.geo_checked, w.geo_gap_km = True, gap          # gap None = address could not be found on the map
        w.save(update_fields=["geo_checked", "geo_gap_km"])
        done += 1
        flagged += 1 if gap is not None and gap > GAP_KM else 0
    left = _checkable().filter(geo_checked=False).count()
    if request.POST.get("ajax"):
        return JsonResponse({"done": done, "left": left, "ok": done, "failed": 0, "flagged": flagged})
    messages.success(request, "Checked %d: %d look different. %s" % (done, flagged, ("%d still to check: press again." % left) if left else "All checked."))
    return redirect(reverse_url("locate") + "?differ=1")


def reverse_url(name):
    from django.urls import reverse
    return reverse(name)


@require_POST
def pin(request, pk):
    w = get_object_or_404(ProjectWork, pk=pk)
    link = (request.POST.get("link") or "").strip()
    c = coords_from_text(link)
    if not c:
        messages.warning(request, "Couldn't read a location from that. Paste the Google Maps share link, or latitude, longitude.")
    else:
        w.lat, w.lng, w.geo_exact = c[0], c[1], True
        w.geo_checked, w.geo_gap_km = False, None          # compare again with the new pin
        if looks_like_link(link):
            w.map_link = link[:500]
        w.save(update_fields=["lat", "lng", "geo_exact", "map_link", "geo_checked", "geo_gap_km"])
        messages.success(request, "%s now has an exact pin." % w.name)
    return redirect(reverse_url("locate") + ("?differ=1" if request.POST.get("back") == "differ" else "?missing=1"))


def reverse_missing():
    from django.urls import reverse
    return reverse("locate") + "?missing=1"
