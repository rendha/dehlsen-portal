from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [("portal", "0039_lead_won_amount")]

    operations = [
        migrations.CreateModel(
            name="SummarySnapshot",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("day", models.DateField(unique=True)),
                ("data", models.JSONField(default=dict)),
            ],
            options={"ordering": ["-day"]},
        ),
    ]
