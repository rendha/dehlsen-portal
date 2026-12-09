from django.utils import timezone


def portal(request):
    """The red numbers on the Task and Meetings buttons: tasks and meeting action items waiting for this person."""
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return {"task_badge": 0, "meeting_badge": 0, "finance_access": False}
    out = {"task_badge": 0, "meeting_badge": 0, "finance_access": False, "attendance_badge": 0, "payroll_access": False, "push_key": ""}
    try:
        import os
        from . import notify
        if notify.push_enabled():
            out["push_key"] = os.environ.get("VAPID_PUBLIC_KEY", "")           # lets every page ask "Allow notifications?" once
    except Exception:
        pass
    try:
        from .models import Task
        out["task_badge"] = Task.objects.filter(assigned_to=user, done=False).count()
    except Exception:                       # e.g. the tables do not exist yet (before migrate): never break a page for a badge
        pass
    try:
        from .meetings import open_actions_of
        out["meeting_badge"] = open_actions_of(user).count()      # meeting action items waiting for this person
    except Exception:
        pass
    try:
        from . import attendance as _att
        from .models import Attendance, LeaveRequest
        if _att.is_admin(user):
            out["attendance_badge"] = LeaveRequest.objects.filter(status="pending").count()      # leave requests waiting for a decision
        elif not Attendance.objects.filter(user=user, date=timezone.localdate(), check_in__isnull=False).exists():
            out["attendance_badge"] = "!"
    except Exception:
        pass
    try:
        from .payroll import payroll_access
        out["payroll_access"] = payroll_access(user)
    except Exception:
        pass
    try:
        from finance.views import can_view
        out["finance_access"] = can_view(user)      # who sees the Accounts button
    except Exception:
        pass
    return out
