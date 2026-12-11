from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion
import django.utils.timezone


class Migration(migrations.Migration):

    dependencies = [
        ("portal", "0053_payroll"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="SiteUpdate",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("date", models.DateField(db_index=True, default=django.utils.timezone.localdate)),
                ("team", models.CharField(help_text="the names of the people, separated by commas", max_length=200)),
                ("place", models.CharField(help_text="the customer or place", max_length=150)),
                ("work_type", models.CharField(choices=[("Solar installation", "Solar installation"), ("Service", "Service"), ("Cleaning", "Cleaning"), ("Site visit", "Site visit"), ("Meeting", "Meeting"), ("Other", "Other")], default="Solar installation", max_length=30)),
                ("status", models.CharField(choices=[("now", "On site now"), ("done", "Finished")], default="now", max_length=8)),
                ("note", models.CharField(blank=True, max_length=200)),
                ("team_photo", models.BinaryField(blank=True, null=True)),
                ("site_photo", models.BinaryField(blank=True, null=True)),
                ("has_team_photo", models.BooleanField(default=False)),
                ("has_site_photo", models.BooleanField(default=False)),
                ("created_at", models.DateTimeField(default=django.utils.timezone.now)),
                ("updated_at", models.DateTimeField(default=django.utils.timezone.now)),
                ("added_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
                ("project", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to="portal.projectwork")),
            ],
            options={"ordering": ["-date", "-updated_at", "-id"]},
        ),
    ]
