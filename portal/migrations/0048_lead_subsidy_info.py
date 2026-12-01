from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [("portal", "0047_lead_subsidy_docs")]

    operations = [
        migrations.RemoveField(model_name="lead", name="subsidy_docs"),
        migrations.AddField(model_name="lead", name="subsidy_info", field=models.TextField(blank=True, default="", help_text="JSON: the typed details, and a mark for each document photo that is saved", verbose_name="subsidy details")),
    ]
