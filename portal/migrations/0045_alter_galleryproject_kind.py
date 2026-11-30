from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("portal", "0044_lead_feasibility"),
    ]

    operations = [
        migrations.AlterField(
            model_name="galleryproject",
            name="kind",
            field=models.CharField(choices=[("home", "Residential"), ("flat", "Flat / Apartment"), ("commercial", "Commercial"), ("industrial", "Industrial"), ("other", "Other")], default="home", max_length=12),
        ),
    ]
