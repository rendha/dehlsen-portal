from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("portal", "0042_bda"),
    ]

    operations = [
        migrations.AlterModelOptions(
            name="galleryphoto",
            options={"ordering": ["id"]},
        ),
    ]
