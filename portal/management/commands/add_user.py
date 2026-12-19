"""Make a login for a new employee (an ordinary user: not staff, not admin).  The password is typed on the command line, never stored in the code.
   python manage.py add_user --username rajeesh --name Rajeesh --password 'THE-PASSWORD'
   python manage.py add_user --username rajeesh --password 'NEW-PASSWORD' --reset      -> changes the password of a login that already exists
If the username already exists, nothing is changed unless --reset is given."""
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Create a normal employee login."

    def add_arguments(self, p):
        p.add_argument("--username", required=True)
        p.add_argument("--password", required=True)
        p.add_argument("--name", default="", help="first name as shown in the portal")
        p.add_argument("--reset", action="store_true", help="set the password of an existing login")

    def handle(self, *a, **o):
        User = get_user_model()
        uname = o["username"].strip().lower()
        if not uname:
            raise CommandError("Give a username.")
        existing = User.objects.filter(username__iexact=uname).first()
        if existing:
            if not o["reset"]:
                self.stdout.write("The login '%s' already exists (%s). Nothing changed. Add --reset to set a new password." % (existing.username, existing.first_name or "no name"))
                return
            existing.set_password(o["password"])
            existing.is_active = True
            existing.save()
            self.stdout.write("Password changed for '%s'." % existing.username)
            return
        u = User(username=uname, first_name=(o["name"] or uname.capitalize()).strip(), is_staff=False, is_superuser=False, is_active=True)
        u.set_password(o["password"])
        u.save()
        self.stdout.write("Created the login '%s' (%s). He is in the employee list, attendance and task lists like everyone else." % (u.username, u.first_name))
