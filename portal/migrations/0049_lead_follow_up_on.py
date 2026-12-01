from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [("portal", "0048_lead_subsidy_info")]

    operations = [
        migrations.AddField(model_name="lead", name="follow_up_on", field=models.DateField(blank=True, null=True, help_text="The date to follow this lead up again (cleared when a call, visit or quotation is logged)", verbose_name="follow up on")),
    ]
