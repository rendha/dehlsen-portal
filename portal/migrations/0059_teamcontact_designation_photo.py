from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("portal", "0058_projectwork_geo_check"),
    ]

    operations = [
        migrations.AddField(model_name="teamcontact", name="designation", field=models.CharField(blank=True, help_text="Job title, e.g. Sales Manager", max_length=100)),
        migrations.AddField(model_name="teamcontact", name="photo", field=models.BinaryField(blank=True, null=True)),
        migrations.AddField(model_name="teamcontact", name="has_photo", field=models.BooleanField(default=False)),
    ]
