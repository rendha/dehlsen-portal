from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("portal", "0055_teamcontact"),
    ]

    operations = [
        migrations.AddField(
            model_name="siteupdate",
            name="schedule_id",
            field=models.PositiveIntegerField(blank=True, db_index=True, help_text="the Service job (My jobs) this line came from", null=True),
        ),
    ]
