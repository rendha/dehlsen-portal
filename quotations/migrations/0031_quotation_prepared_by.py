from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("quotations", "0030_quotation_lost")]
    operations = [migrations.AddField("quotation", "prepared_by", models.CharField(blank=True, max_length=120))]
