"""Check a list of people and give a login to the ones who have none.  The password is typed on the command line, never stored in the code.
   python manage.py add_users --password 'THE-PASSWORD' --names "Sahla K, Fidha, Mishab"            -> DRY RUN: only shows what it would do
   python manage.py add_users --password 'THE-PASSWORD' --names "Sahla K, Fidha, Mishab" --apply    -> really creates the missing logins
A person who already has a login is NOT changed (their password stays as it is; it cannot be read back, only reset with add_user --reset).
A person is found by username, or by first name (spaces ignored, capitals ignored), or by a name that starts with what you typed."""
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand


def norm(s):
    return "".join(ch for ch in (s or "").lower() if ch.isalnum())


class Command(BaseCommand):
    help = "Create logins for people who have none (dry run unless --apply)."

    def add_arguments(self, p):
        p.add_argument("--names", required=True, help="comma separated")
        p.add_argument("--password", required=True)
        p.add_argument("--apply", action="store_true")

    def handle(self, *a, **o):
        User = get_user_model()
        users = list(User.objects.all())
        self.stdout.write("%s\n" % ("CREATING" if o["apply"] else "DRY RUN (nothing is saved; add --apply to create)"))
        self.stdout.write("%-16s %-14s %-12s %s" % ("NAME", "USERNAME", "PASSWORD", "RESULT"))
        for raw in [x.strip() for x in o["names"].split(",") if x.strip()]:
            key = norm(raw)
            hit = [u for u in users if key and key in (norm(u.username), norm(u.first_name), norm(u.first_name + u.last_name), norm(u.get_full_name()))]
            if not hit:
                hit = [u for u in users if key and (norm(u.username).startswith(key) or norm(u.first_name).startswith(key))]
            if len(hit) > 1:
                self.stdout.write("%-16s %-14s %-12s %s" % (raw, "?", "-", "MORE THAN ONE MATCH: " + ", ".join(u.username for u in hit) + " - choose by hand"))
                continue
            if hit:
                u = hit[0]
                state = "" if u.is_active else " (login is switched OFF)"
                self.stdout.write("%-16s %-14s %-12s %s" % (raw, u.username, "unchanged", "ALREADY HAS A LOGIN" + state))
                continue
            uname = key
            if not uname:
                continue
            if o["apply"]:
                u = User(username=uname, first_name=raw.strip(), is_staff=False, is_superuser=False, is_active=True)
                u.set_password(o["password"])
                u.save()
                users.append(u)
            self.stdout.write("%-16s %-14s %-12s %s" % (raw, uname, o["password"], "CREATED" if o["apply"] else "would be created"))
