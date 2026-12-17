from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("portal", "0056_siteupdate_schedule_id"),
    ]

    operations = [
        migrations.AddField(model_name="projectwork", name="lat", field=models.FloatField(blank=True, help_text="Map position, for Locate our customer", null=True)),
        migrations.AddField(model_name="projectwork", name="lng", field=models.FloatField(blank=True, null=True)),
        migrations.AddField(model_name="projectwork", name="geo_exact", field=models.BooleanField(default=False, help_text="True = from a Google Maps link / pin; False = guessed from the address")),
    ]
