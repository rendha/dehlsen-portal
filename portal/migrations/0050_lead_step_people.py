from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


def who(name):
    return models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)


class Migration(migrations.Migration):

    dependencies = [migrations.swappable_dependency(settings.AUTH_USER_MODEL), ("portal", "0049_lead_follow_up_on")]

    operations = [
        migrations.AddField(model_name="lead", name="call_by", field=models.DateField(blank=True, null=True, verbose_name="call by")),
        migrations.AddField(model_name="lead", name="call_who", field=who("call_who")),
        migrations.AddField(model_name="lead", name="site_who", field=who("site_who")),
        migrations.AddField(model_name="lead", name="quote_who", field=who("quote_who")),
        migrations.AddField(model_name="lead", name="follow_who", field=who("follow_who")),
    ]
