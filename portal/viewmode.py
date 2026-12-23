"""Admin view / My view: a switch (top left of every page) for the directors and Hudha.
Admin view = they see everybody's leads and tasks, as before.  My view = only the leads and tasks that are theirs, like every other user sees.
The choice is kept for the login session (it is My view when a director signs in); everybody else has no switch and nothing changes for them."""
from urllib.parse import quote

from django.shortcuts import redirect

SWITCHERS = {"imran", "rijul", "fousan", "hudha", "siraj", "riswan", "fidha"}       # username or first name, any capitals
PROJECT_PEOPLE = {"riswan", "fidha"}       # these two open on Admin view (all projects, to update them); My view = only their own projects


def can_switch(user):
    if not getattr(user, "is_authenticated", False):
        return False
    return bool({(user.get_username() or "").lower(), (user.first_name or "").lower()} & SWITCHERS) or bool(user.is_superuser)       # the admin login has the switch too


def _default_view(user):
    """Riswan, Fidha and the admin login open on Admin view (nothing is hidden until they choose My view); the four directors open on My view."""
    named = {(user.get_username() or "").lower(), (user.first_name or "").lower()}
    if is_project_person(user) or not (named & SWITCHERS):
        return "admin"
    return "mine"


def _raw_mine(request):
    user = getattr(request, "user", None)
    if user is None or not can_switch(user):
        return False
    return request.session.get("view", _default_view(user)) == "mine"


def mine_mode(request):
    """True when this person has the switch and it is on My view (the default).  Riswan and Fidha use the switch for the project pages only,
    so everything else (leads, tasks, quotations ...) is never narrowed for them."""
    user = getattr(request, "user", None)
    if user is not None and is_project_person(user):
        return False
    return _raw_mine(request)


def bar_wanted(request):
    """The switch is shown on every page for the others, and on the project pages only for Riswan and Fidha."""
    user = getattr(request, "user", None)
    if user is None or not can_switch(user):
        return False
    if is_project_person(user):
        return request.path.startswith("/progress")
    return True


def is_project_person(user):
    return bool({(user.get_username() or "").lower(), (user.first_name or "").lower()} & PROJECT_PEOPLE)


def project_mine(request):
    """True while the switch (Imran, Rijul, Fousan, Siraj, Riswan, Fidha) is on My view: the project pages then show only the projects that are theirs."""
    user = getattr(request, "user", None)
    return bool(user is not None and getattr(user, "is_authenticated", False) and _raw_mine(request))


def my_quotation_ids(user):
    """The quotations of the leads this person entered, was given, or was told to do the site visit for: their projects, whatever name is typed on the project."""
    from django.db.models import Q
    from .models import Lead, Task
    ids = set(Lead.objects.filter(quotation_id__isnull=False).filter(Q(entered_by=user) | Q(assigned_to=user) | Q(assigned_to2=user)
                                                                       | Q(site_who=user) | Q(quote_who=user) | Q(call_who=user) | Q(follow_who=user)).values_list("quotation_id", flat=True))
    lead_ids = set()
    for d in Task.objects.filter(assigned_to=user, details__contains="[lead:").values_list("details", flat=True):
        import re
        m = re.search(r"\[lead:(\d+):", d or "")
        if m:
            lead_ids.add(int(m.group(1)))
    if lead_ids:
        ids |= set(Lead.objects.filter(pk__in=lead_ids, quotation_id__isnull=False).values_list("quotation_id", flat=True))
    # Won leads of this person (with or without a quotation): matched to the project by phone or name
    from .project_sync import _compact, _last10
    cond = (Q(entered_by=user) | Q(assigned_to=user) | Q(assigned_to2=user) | Q(site_who=user) | Q(quote_who=user) | Q(call_who=user) | Q(follow_who=user))
    if lead_ids:
        cond |= Q(pk__in=lead_ids)
    mine = Lead.objects.filter(events__kind="won").filter(cond)
    for l in mine.distinct():
        if _last10(l.phone):
            ids.add("p:" + _last10(l.phone))
        if _compact(l.customer_name):
            ids.add("n:" + _compact(l.customer_name))
    return ids


def is_my_project(w, user, my_qids=()):
    """Theirs when their name is the sales person or the site in-charge / engineer of the project (or of its payment record)."""
    names = [n for n in {(user.get_username() or "").lower(), (user.first_name or "").lower()} if n]
    fields = [w.sales_person, w.engineer, w.estimator]
    if getattr(w, "collection_id", None):
        fields.append(w.collection.sales_name)
    text = " ".join((f or "").lower() for f in fields)
    qid = w.quotation_id or (w.collection.quotation_id if getattr(w, "collection_id", None) else None)
    if any(n in text for n in names) or bool(qid and qid in my_qids):
        return True
    try:                                                    # a close spelling counts too (Huda / Hudha), the same rule the payment sheet uses
        from . import payments, sales
        keys = getattr(user, "_sales_keys", None)
        if keys is None:
            keys = user._sales_keys = sales.keys_of(user)
        if any(f and payments.is_mine(keys, f) for f in fields):
            return True
    except Exception:
        pass
    from .project_sync import _compact, _last10
    return bool((_last10(w.phone) and "p:" + _last10(w.phone) in my_qids) or (_compact(w.name) and "n:" + _compact(w.name) in my_qids))


def switch(request):
    if can_switch(request.user):
        request.session["view"] = "admin" if request.GET.get("set") == "admin" else "mine"
    nxt = request.GET.get("next") or "/"
    return redirect(nxt if nxt.startswith("/") and not nxt.startswith("//") else "/")


def bar_html(request):
    """The small two-part switch put at the top left of the page (see middleware.py)."""
    here = quote(request.get_full_path(), safe="/")
    mine = _raw_mine(request)

    def seg(label, to, on):
        style = ("display:inline-block;padding:5px 13px;font:600 12px/1.2 system-ui,sans-serif;text-decoration:none;" +
                 ("background:#3B73B9;color:#fff" if on else "background:#fff;color:#3B73B9"))
        return '<a href="/mode/?set=%s&next=%s" style="%s" title="%s">%s</a>' % (to, here, style, "You are in this view" if on else "Switch to " + label, label)
    return ('<div id="mode-bar" style="padding:8px 12px 0;background:transparent"><span style="display:inline-flex;border:1px solid #3B73B9;border-radius:999px;overflow:hidden">'
            + seg("Admin view", "admin", not mine) + seg("My view", "mine", mine) + '</span></div>'
            '<style>@media print{#mode-bar{display:none!important}}</style>')
