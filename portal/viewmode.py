"""Admin view / My view: a switch (top left of every page) for four directors.
Admin view = they see everybody's leads and tasks, as before.  My view = only the leads and tasks that are theirs, like every other user sees.
The choice is kept for the login session (it is My view when a director signs in); everybody else has no switch and nothing changes for them."""
from urllib.parse import quote

from django.shortcuts import redirect

SWITCHERS = {"imran", "rijul", "fousan", "siraj"}       # username or first name, any capitals


def can_switch(user):
    if not getattr(user, "is_authenticated", False):
        return False
    return bool({(user.get_username() or "").lower(), (user.first_name or "").lower()} & SWITCHERS)


def mine_mode(request):
    """True when this person has the switch and it is on My view (the default)."""
    user = getattr(request, "user", None)
    return bool(user is not None and can_switch(user) and request.session.get("view", "mine") == "mine")


def switch(request):
    if can_switch(request.user):
        request.session["view"] = "admin" if request.GET.get("set") == "admin" else "mine"
    nxt = request.GET.get("next") or "/"
    return redirect(nxt if nxt.startswith("/") and not nxt.startswith("//") else "/")


def bar_html(request):
    """The small two-part switch put at the top left of the page (see middleware.py)."""
    here = quote(request.get_full_path(), safe="/")
    mine = mine_mode(request)

    def seg(label, to, on):
        style = ("display:inline-block;padding:5px 13px;font:600 12px/1.2 system-ui,sans-serif;text-decoration:none;" +
                 ("background:#3B73B9;color:#fff" if on else "background:#fff;color:#3B73B9"))
        return '<a href="/mode/?set=%s&next=%s" style="%s" title="%s">%s</a>' % (to, here, style, "You are in this view" if on else "Switch to " + label, label)
    return ('<div id="mode-bar" style="padding:8px 12px 0;background:transparent"><span style="display:inline-flex;border:1px solid #3B73B9;border-radius:999px;overflow:hidden">'
            + seg("Admin view", "admin", not mine) + seg("My view", "mine", mine) + '</span></div>'
            '<style>@media print{#mode-bar{display:none!important}}</style>')
