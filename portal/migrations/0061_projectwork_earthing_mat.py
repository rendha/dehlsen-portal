from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("portal", "0060_projectwork_fit_subsidy"),
    ]

    operations = [
        migrations.AddField(model_name="projectwork", name="earthing_mat", field=models.BooleanField(default=False, verbose_name="earthing material dispatched")),
    ]
