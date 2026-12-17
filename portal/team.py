"""The Team tile: everybody's name and phone number, with Call and WhatsApp buttons.  Everyone who is logged in can look."""
import re

from django.shortcuts import render

from .models import TeamContact


def _digits(s):
    d = re.sub(r"\D", "", s or "")
    return d[-10:] if len(d) >= 10 else d


def _row(n):
    d = _digits(n)
    return {"shown": ("%s %s" % (d[:5], d[5:])) if len(d) == 10 else (n or ""), "tel": "+91" + d if len(d) == 10 else d,
            "wa": "91" + d if len(d) == 10 else d}


def home(request):
    q = (request.GET.get("q") or "").strip()
    rows = TeamContact.objects.filter(active=True)
    if q:
        rows = rows.filter(name__icontains=q) | rows.filter(phone__contains=q) | rows.filter(phone2__contains=q)
    people = [{"name": p.name, "numbers": [_row(n) for n in (p.phone, p.phone2) if n]} for p in rows.order_by("sort", "name")]
    return render(request, "portal/team.html", {"people": people, "q": q, "count": len(people)})
