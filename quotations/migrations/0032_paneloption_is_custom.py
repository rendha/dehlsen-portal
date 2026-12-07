from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("quotations", "0031_quotation_prepared_by")]
    operations = [migrations.AddField("paneloption", "is_custom", models.BooleanField(default=False))]
