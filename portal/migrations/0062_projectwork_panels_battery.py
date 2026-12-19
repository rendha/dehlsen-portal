from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("portal", "0061_projectwork_earthing_mat"),
    ]

    operations = [
        migrations.AddField(model_name="projectwork", name="ac_cable_mat", field=models.BooleanField(default=False, verbose_name="AC cable dispatched")),
        migrations.AddField(model_name="projectwork", name="ac_cable_fit", field=models.BooleanField(default=False, verbose_name="AC cable work")),
        migrations.AddField(model_name="projectwork", name="battery_mat", field=models.BooleanField(default=False, verbose_name="battery dispatched")),
        migrations.AddField(model_name="projectwork", name="battery_fit", field=models.BooleanField(default=False, verbose_name="battery work")),
        migrations.AddField(model_name="projectwork", name="is_hybrid", field=models.BooleanField(default=False, verbose_name="hybrid system")),
        migrations.AddField(model_name="projectwork", name="panel_sent", field=models.PositiveIntegerField(default=0, verbose_name="panels dispatched")),
        migrations.AddField(model_name="projectwork", name="panel_mounted", field=models.PositiveIntegerField(default=0, verbose_name="panels mounted")),
        migrations.AddField(model_name="projectwork", name="panel_total", field=models.PositiveIntegerField(default=0, verbose_name="number of panels (when the quotation has none)")),
        migrations.AddField(model_name="projectwork", name="item_pct", field=models.JSONField(blank=True, default=dict, verbose_name="part done of each material / work block (percent)")),
    ]
