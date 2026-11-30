from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [("portal", "0043_alter_galleryphoto_options")]

    operations = [
        migrations.AddField(model_name="lead", name="feas_status", field=models.CharField(blank=True, choices=[("", "Not checked"), ("ok", "Feasible"), ("issue", "Not feasible / problem")], default="", max_length=10, verbose_name="feasibility")),
        migrations.AddField(model_name="lead", name="feas_note", field=models.CharField(blank=True, max_length=300, verbose_name="feasibility note")),
        migrations.AddField(model_name="lead", name="feas_on", field=models.DateField(blank=True, null=True, verbose_name="feasibility checked on")),
        migrations.AddField(model_name="lead", name="consumer_no", field=models.CharField(blank=True, max_length=30, verbose_name="KSEB consumer number")),
    ]
