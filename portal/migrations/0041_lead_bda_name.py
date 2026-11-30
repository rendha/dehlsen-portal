from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [("portal", "0040_summarysnapshot")]

    operations = [
        migrations.AddField(
            model_name="lead",
            name="bda_name",
            field=models.CharField(blank=True, help_text="Filled when the lead came through a BDA: the quotation is then made 'for' this name", max_length=120, verbose_name="BDA (business development associate)"),
        ),
    ]
