from django.db import migrations, models

PEOPLE = [
    ('Rijul', '8129736458', '9778424532'),
    ('Imran', '8714545286', '9778424534'),
    ('Fouzan', '9778284280', ''),
    ('Siraj', '6282128952', ''),
    ('Anupama', '9778424535', ''),
    ('Huda', '9778698478', ''),
    ('Riswan', '9778424537', ''),
    ('Harikrishnan', '9778424536', ''),
    ('Junaid', '9778424539', ''),
    ('Anoop', '9778698477', ''),
    ('Satheesh', '9778698476', ''),
    ('Robins', '9778600520', ''),
    ('Sajith', '9249096370', ''),
    ('Sameer', '9778600521', ''),
]


def add_people(apps, schema_editor):
    TeamContact = apps.get_model("portal", "TeamContact")
    if TeamContact.objects.exists():
        return
    for i, (name, phone, phone2) in enumerate(PEOPLE, 1):
        TeamContact.objects.create(name=name, phone=phone, phone2=phone2, sort=i * 10)


class Migration(migrations.Migration):

    dependencies = [
        ("portal", "0054_siteupdate"),
    ]

    operations = [
        migrations.CreateModel(
            name="TeamContact",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=100)),
                ("phone", models.CharField(max_length=30)),
                ("phone2", models.CharField(blank=True, max_length=30, verbose_name="second number")),
                ("active", models.BooleanField(default=True)),
                ("sort", models.PositiveIntegerField(default=0, help_text="Smaller numbers come first.")),
            ],
            options={"ordering": ["sort", "name"]},
        ),
        migrations.RunPython(add_people, migrations.RunPython.noop),
    ]
