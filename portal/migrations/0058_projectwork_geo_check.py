from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("portal", "0057_projectwork_geo"),
    ]

    operations = [
        migrations.AddField(model_name="projectwork", name="geo_checked", field=models.BooleanField(default=False, help_text="The pin has been compared with the written address")),
        migrations.AddField(model_name="projectwork", name="geo_gap_km", field=models.FloatField(blank=True, help_text="How far the pin is from where the written address falls on the map", null=True)),
    ]
