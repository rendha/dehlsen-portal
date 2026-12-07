from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion
import django.utils.timezone

D = lambda **kw: models.DecimalField(max_digits=10, decimal_places=2, **kw)


class Migration(migrations.Migration):

    dependencies = [migrations.swappable_dependency(settings.AUTH_USER_MODEL), ("portal", "0052_attendance")]

    operations = [
        migrations.CreateModel(
            name="PayrollSettings",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("pf_employee_pct", models.DecimalField(decimal_places=2, default=12, max_digits=5)),
                ("pf_employer_pct", models.DecimalField(decimal_places=2, default=12, max_digits=5)),
                ("pf_wage_ceiling", D(default=15000, help_text="PF is worked out on basic pay up to this amount.")),
                ("esi_employee_pct", models.DecimalField(decimal_places=2, default=0.75, max_digits=5)),
                ("esi_employer_pct", models.DecimalField(decimal_places=2, default=3.25, max_digits=5)),
                ("esi_gross_limit", D(default=21000, help_text="ESI applies only when the monthly gross is not more than this.")),
            ],
        ),
        migrations.CreateModel(
            name="SalaryProfile",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("basic", D(default=0)),
                ("allowances", D(default=0, help_text="HRA, travel and other fixed allowances together.")),
                ("pf_applicable", models.BooleanField(default=False, verbose_name="PF")),
                ("esi_applicable", models.BooleanField(default=False, verbose_name="ESI")),
                ("professional_tax", models.DecimalField(decimal_places=2, default=0, help_text="Taken every month (a half-yearly amount divided by 6).", max_digits=8)),
                ("joined_on", models.DateField(blank=True, null=True)),
                ("active", models.BooleanField(default=True)),
                ("user", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="salary_profile", to=settings.AUTH_USER_MODEL)),
            ],
        ),
        migrations.CreateModel(
            name="Advance",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("date", models.DateField(default=django.utils.timezone.localdate)),
                ("amount", D()),
                ("monthly_deduction", D(default=0)),
                ("recovered", D(default=0)),
                ("note", models.CharField(blank=True, max_length=200)),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="salary_advances", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-date", "-id"]},
        ),
        migrations.CreateModel(
            name="Payslip",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("month", models.DateField(help_text="First day of the month.")),
                ("days_in_month", models.PositiveSmallIntegerField(default=30)),
                ("lop_days", models.DecimalField(decimal_places=1, default=0, max_digits=4, verbose_name="Loss of pay days")),
                ("basic", D(default=0)),
                ("allowances", D(default=0)),
                ("bonus", D(default=0)),
                ("gross", D(default=0)),
                ("pf_employee", D(default=0)),
                ("pf_employer", D(default=0)),
                ("esi_employee", D(default=0)),
                ("esi_employer", D(default=0)),
                ("professional_tax", D(default=0)),
                ("advance_deduction", D(default=0)),
                ("other_deduction", D(default=0)),
                ("net", D(default=0)),
                ("note", models.CharField(blank=True, max_length=200)),
                ("paid", models.BooleanField(default=False)),
                ("paid_on", models.DateField(blank=True, null=True)),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="payslips", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-month", "user_id"], "unique_together": {("user", "month")}},
        ),
    ]
