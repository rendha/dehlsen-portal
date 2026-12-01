import django.db.models.deletion
import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [("portal", "0045_alter_galleryproject_kind")]

    operations = [
        migrations.CreateModel(
            name="Campaign",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=120, unique=True)),
                ("channel", models.CharField(choices=[("instagram", "Instagram"), ("facebook", "Facebook"), ("google", "Google ads"), ("whatsapp", "WhatsApp"), ("newspaper", "Newspaper"), ("hoarding", "Hoarding / flex"), ("pamphlet", "Pamphlet / notice"), ("exhibition", "Exhibition / event"), ("radio_tv", "Radio / TV"), ("other", "Other")], default="other", max_length=15)),
                ("place", models.CharField(blank=True, help_text="The town or area, or Online", max_length=150, verbose_name="where it ran")),
                ("start_date", models.DateField(blank=True, null=True)),
                ("end_date", models.DateField(blank=True, null=True)),
                ("spent", models.DecimalField(decimal_places=2, default=0, max_digits=12, verbose_name="money spent (Rs)")),
                ("notes", models.CharField(blank=True, max_length=300)),
                ("active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(default=django.utils.timezone.now)),
            ],
            options={"ordering": ["-active", "-created_at"]},
        ),
        migrations.AddField(
            model_name="lead",
            name="campaign",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="leads", to="portal.campaign", verbose_name="campaign"),
        ),
    ]
