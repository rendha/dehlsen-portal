from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("portal", "0038_galleryphoto_project_required"),
    ]

    operations = [
        migrations.AddField(
            model_name="lead",
            name="won_amount",
            field=models.DecimalField(blank=True, decimal_places=2, help_text="What the customer finally agreed to pay; below the quotation = a discount", max_digits=12, null=True, verbose_name="won for (Rs)"),
        ),
    ]
