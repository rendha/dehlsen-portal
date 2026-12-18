from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("portal", "0059_teamcontact_designation_photo"),
    ]

    operations = [
        migrations.AddField(model_name="projectwork", name="bos_fit", field=models.BooleanField(default=False, verbose_name="BOS fitting")),
        migrations.AddField(model_name="projectwork", name="inverter_fit", field=models.BooleanField(default=False, verbose_name="inverter fitting")),
        migrations.AddField(model_name="projectwork", name="has_subsidy", field=models.BooleanField(default=False, verbose_name="project has subsidy")),
        migrations.AddField(model_name="projectwork", name="subsidy_reg", field=models.BooleanField(default=False, verbose_name="MNRE registration")),
        migrations.AddField(model_name="projectwork", name="subsidy_docs", field=models.BooleanField(default=False, verbose_name="all subsidy documents uploaded")),
        migrations.AddField(model_name="projectwork", name="subsidy_redeem", field=models.BooleanField(default=False, verbose_name="redeem subsidy")),
        migrations.AddField(model_name="projectwork", name="subsidy_paid", field=models.BooleanField(default=False, verbose_name="subsidy disbursed")),
    ]
