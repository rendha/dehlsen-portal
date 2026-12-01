from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [("portal", "0046_campaign")]

    operations = [
        migrations.AddField(model_name="lead", name="subsidy_docs", field=models.CharField(blank=True, help_text="Keys of the subsidy checklist items that are collected", max_length=120, verbose_name="subsidy documents collected")),
    ]
