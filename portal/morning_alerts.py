"""Phone alerts for tasks and meetings, so people are told on their phone and not only inside the app.

  morning(dry, write)   one alert per person at about 8:30 AM: tasks due today / overdue, meetings today, meeting action items due / overdue
  hour_before(dry, write)  an alert to the attendees about an hour before a meeting that has a time (run it every 15 minutes)
  tell_meeting(...)     the alert sent at once when a meeting is scheduled / moved, or an action item is given to someone
Nothing here needs a new table.  A person who has not switched phone alerts on simply gets nothing (notify.send_push is silent then)."""
import datetime

from django.urls import reverse
from django.utils import timezone

from . import notify
from .models import Meeting, MeetingAction, Task


def _when(m):
    return "%s%s%s" % (m.date.strftime("%d %b"), (" " + _hm(m.time)) if m.time else "", (", " + m.venue) if m.venue else "")


def _hm(t):
    h = t.hour % 12 or 12
    return "%d:%02d %s" % (h, t.minute, "AM" if t.hour < 12 else "PM")


def _push(user, title, body, url, dry, write, sink):
    sink.append((user, title, body))
    write("   alert -> %s: %s - %s" % (user.get_username(), title, body))
    if not dry:
        try:
            notify.send_push(user, title, body, url)
        except Exception:
            pass


def tell_meeting(m, users, title, skip=None):
    """At once: a meeting was scheduled or moved.  `users` are portal users; `skip` is the person who did it."""
    for u in users:
        if u is None or (skip is not None and u.pk == skip.pk):
            continue
        try:
            notify.send_push(u, title, "%s - %s" % (m.title, _when(m)), reverse("meeting", args=[m.pk]))
        except Exception:
            pass


def tell_action(action, by=None):
    """At once: an action item was given to a person with a login."""
    u = action.owner_user
    if u is None or (by is not None and u.pk == by.pk):
        return
    try:
        due = (" - by %s" % action.target_date.strftime("%d %b")) if action.target_date else ""
        notify.send_push(u, "Action for you: %s" % action.meeting.title, "%s%s" % (action.text[:120], due), reverse("meeting", args=[action.meeting_id]))
    except Exception:
        pass


def morning(dry=False, write=print):
    """One combined alert per person.  Returns the list of (user, title, body) it made (for the test and the dry run)."""
    today = timezone.localdate()
    parts, sink = {}, []

    def add(user, text, link):
        if user is not None and user.is_active:
            entry = parts.setdefault(user.pk, {"user": user, "lines": [], "url": link})
            entry["lines"].append(text)

    due, late = {}, {}
    for t in Task.objects.filter(done=False, due_date__lte=today).select_related("assigned_to"):
        (due if t.due_date == today else late).setdefault(t.assigned_to, []).append(t)
    for u in set(due) | set(late):
        bits = []
        if due.get(u):
            bits.append("%d task%s due today" % (len(due[u]), "" if len(due[u]) == 1 else "s"))
        if late.get(u):
            bits.append("%d overdue" % len(late[u]))
        add(u, ", ".join(bits), "/task/mine/")

    for m in Meeting.objects.filter(date=today, status="scheduled").prefetch_related("attendees__user"):
        users = {a.user for a in m.attendees.all() if a.user_id}
        if m.conducted_by_id:
            users.add(m.conducted_by)
        for u in users:
            add(u, "Meeting: %s%s" % (m.title, (" at " + _hm(m.time)) if m.time else ""), reverse("meeting", args=[m.pk]))

    ad, al = {}, {}
    acts = MeetingAction.objects.filter(status__in=("open", "progress"), owner_user__isnull=False, target_date__isnull=False,
                                        target_date__lte=today).exclude(meeting__status="cancelled").select_related("owner_user")
    for a in acts:
        (ad if a.target_date == today else al).setdefault(a.owner_user, []).append(a)
    for u in set(ad) | set(al):
        bits = []
        if ad.get(u):
            bits.append("%d meeting action%s due today" % (len(ad[u]), "" if len(ad[u]) == 1 else "s"))
        if al.get(u):
            bits.append("%d overdue" % len(al[u]))
        add(u, ", ".join(bits), reverse("meetings"))

    for entry in parts.values():
        _push(entry["user"], "Today - Dehlsen", ". ".join(entry["lines"]) + ".", entry["url"] if len(entry["lines"]) == 1 else "/task/mine/", dry, write, sink)
    return sink


def hour_before(dry=False, write=print, minutes=(45, 60)):
    """Attendees of a meeting that starts in 45 to 60 minutes.  Run every 15 minutes, so each meeting is announced once."""
    now = timezone.localtime()
    sink = []
    for m in Meeting.objects.filter(date=now.date(), status="scheduled", time__isnull=False).prefetch_related("attendees__user"):
        start = timezone.make_aware(datetime.datetime.combine(m.date, m.time))
        ahead = (start - now).total_seconds() / 60
        if not (minutes[0] <= ahead < minutes[1]):
            continue
        users = {a.user for a in m.attendees.all() if a.user_id}
        if m.conducted_by_id:
            users.add(m.conducted_by)
        for u in users:
            _push(u, "Meeting soon", "%s at %s%s" % (m.title, _hm(m.time), (", " + m.venue) if m.venue else ""), reverse("meeting", args=[m.pk]), dry, write, sink)
    return sink
