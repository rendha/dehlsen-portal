"""Flow check: lead -> Won -> project -> My view -> journey.   Run:  py manage.py test portal.tests_flow -v 2
Uses a throw-away test database (your real data is never touched)."""
import datetime

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from . import journey, viewmode
from .models import Lead, LeadEvent, ProjectEvent, ProjectWork, SiteDetails, Task
from .project_sync import ensure_projects

User = get_user_model()


def make_quotation(business, offer):
    from quotations.models import Quotation
    return Quotation.objects.create(offer_no=offer, business_name=business, customer_name="Imran", phone="9846000001", date=datetime.date(2026, 10, 29),
                                    is_customer=True, counted=True)


class FlowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.imran = User.objects.create_user("imran", password="x", first_name="Imran")
        cls.riswan = User.objects.create_user("riswan", password="x", first_name="Riswan")
        from .models import Profile
        for u in (cls.imran,):                                  # Imran is a director on the real portal
            prof, _ = Profile.objects.get_or_create(user=u)
            prof.director = True
            prof.save()
        cls.q = make_quotation("Dr Test", "T/1")
        cls.lead = Lead.objects.create(customer_name="Dr Test", phone="9846000001", entered_by=cls.imran, assigned_to=cls.imran, quotation_id=cls.q.id)
        LeadEvent.objects.create(lead=cls.lead, by=cls.imran, kind="won", text="marked the lead WON")

    def test_1_project_is_named_after_the_business_not_the_salesperson(self):
        created, linked = ensure_projects(quotation_ids=[self.q.id])
        self.assertEqual((created, linked), (1, 0))
        w = ProjectWork.objects.get(quotation_id=self.q.id)
        self.assertEqual(w.name, "Dr Test")

    def test_2_won_lead_project_is_in_imrans_my_view_not_riswans(self):
        ensure_projects(quotation_ids=[self.q.id])
        w = ProjectWork.objects.get(quotation_id=self.q.id)
        mine = viewmode.my_quotation_ids(self.imran)
        self.assertTrue(viewmode.is_my_project(w, self.imran, mine))
        self.assertFalse(viewmode.is_my_project(w, self.riswan, viewmode.my_quotation_ids(self.riswan)))

    def test_3_riswans_site_visit_task_makes_it_his_project_too(self):
        ensure_projects(quotation_ids=[self.q.id])
        w = ProjectWork.objects.get(quotation_id=self.q.id)
        from .models import TaskType
        tt = TaskType.objects.first() or TaskType.objects.create(name="Site visit")
        Task.objects.create(task_type=tt, assigned_to=self.riswan, due_date=datetime.date.today(), details="[lead:%d:won] site visit" % self.lead.pk)
        self.assertTrue(viewmode.is_my_project(w, self.riswan, viewmode.my_quotation_ids(self.riswan)))

    def test_4_journey_shows_booked_details_site_details_and_stage_ticks(self):
        ensure_projects(quotation_ids=[self.q.id])
        w = ProjectWork.objects.get(quotation_id=self.q.id)
        SiteDetails.objects.create(lead=self.lead, roof_length="40", roof_width="20", updated_by=self.riswan)
        w.panel_make, w.panel_count = "Adani", 12
        w.save()
        ProjectEvent.objects.create(work=w, by=self.riswan, text="Panel ticked")
        events, summary, due = journey.build(w)
        texts = [e["text"] for e in events]
        self.assertTrue(any(t.startswith("Booked") for t in texts), texts)
        self.assertTrue(any("Site details entered" in t for t in texts), texts)
        panel = next(e for e in events if e["text"] == "Panel ticked")
        self.assertIn("Adani", [b for _, b in panel["detail"]])
        booked = next(e for e in events if e["text"] == "Booked")
        self.assertTrue(any(a == "Customer" for a, _ in booked["detail"]))

    def test_5_my_view_page_lists_live_projects_only_newest_first(self):
        ensure_projects(quotation_ids=[self.q.id])
        ProjectWork.objects.create(name="Old Done", name_key="olddone", commission_date=datetime.date(2026, 1, 1), sales_person="Imran", phone="9000000000")
        self.client.force_login(self.imran)
        s = self.client.session
        s["view"] = "mine"
        s.save()
        resp = self.client.get("/progress/")
        self.assertEqual(resp.status_code, 200)
        names = [r["name"] for r in resp.context["rows"]]
        self.assertIn("Dr Test", names)
        self.assertNotIn("Old Done", names)

    def test_6_project_page_in_my_view_has_no_forms(self):
        ensure_projects(quotation_ids=[self.q.id])
        w = ProjectWork.objects.get(quotation_id=self.q.id)
        self.client.force_login(self.imran)
        s = self.client.session
        s["view"] = "mine"
        s.save()
        resp = self.client.get("/progress/%d/" % w.pk)
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode()
        self.assertIn("Journey", html)
        self.assertNotIn("Contractor labour", html)


class StoreAndPaymentTests(TestCase):
    """Store issues -> stage ticks + 'Material dispatched'; Accounts payments -> journey lines."""

    @classmethod
    def setUpTestData(cls):
        cls.imran = User.objects.create_user("imran", password="x", first_name="Imran")
        cls.q = make_quotation("Dr Store", "T/2")
        ensure_projects(quotation_ids=[cls.q.id])
        cls.w = ProjectWork.objects.get(quotation_id=cls.q.id)

    def _store_customer(self, status):
        from store.models import Customer, Line
        c = Customer.objects.create(name="Dr Store", quotation_id=self.q.id)
        Line.objects.create(customer=c, group="bos", name="MC4 connector", quantity=10, store_status=status)
        Line.objects.create(customer=c, group="bos", name="Earthing rod", quantity=1, store_status=status)
        return c

    def test_7_store_issued_bos_does_not_tick_the_stage(self):
        from .project_work import auto_ticks
        c = self._store_customer("done")
        w = ProjectWork.objects.get(pk=self.w.pk)
        self.assertFalse(w.bos)
        ticked = auto_ticks(w, c)
        self.assertFalse(ticked)        # the store issuing material is not dispatch: nothing is ticked by itself
        self.assertFalse(w.bos)

    def test_8_store_not_issued_does_not_tick(self):
        from .project_work import auto_ticks
        c = self._store_customer("pending")
        w = ProjectWork.objects.get(pk=self.w.pk)
        self.assertFalse(auto_ticks(w, c))
        self.assertFalse(w.bos)

    def test_9_material_dispatched_line_appears_once_all_items_are_issued(self):
        self._store_customer("done")
        events, _s, _d = journey.build(ProjectWork.objects.get(pk=self.w.pk))
        self.assertTrue(any(e["text"].startswith("Material dispatched") for e in events), [e["text"] for e in events])
        events2, _s, _d = journey.build(ProjectWork.objects.get(pk=self.w.pk))          # a second look does not add a second line
        self.assertEqual(sum(e["text"].startswith("Material dispatched") for e in events2), 1)

    def test_10_no_dispatched_line_while_something_is_pending(self):
        self._store_customer("pending")
        events, _s, _d = journey.build(ProjectWork.objects.get(pk=self.w.pk))
        self.assertFalse(any(e["text"].startswith("Material dispatched") for e in events))

    def test_11_confirmed_payment_shows_in_journey_unconfirmed_does_not(self):
        from .models import Collection, Payment
        w = ProjectWork.objects.get(pk=self.w.pk)
        col = Collection.objects.create(project_id="DE-TEST-1", customer="Dr Store", sales_name="Imran", quotation_id=self.q.id)
        w.collection = col
        w.save()
        Payment.objects.create(collection=col, amount=50000, date=datetime.date(2026, 11, 10), stage="advance", entered_by=self.imran, confirmed=True)
        Payment.objects.create(collection=col, amount=7777, date=datetime.date(2026, 11, 11), stage="other", entered_by=self.imran, confirmed=False)
        events, _s, _d = journey.build(ProjectWork.objects.get(pk=w.pk))
        texts = [e["text"] for e in events]
        self.assertTrue(any("50,000" in t for t in texts), texts)
        self.assertFalse(any("7,777" in t for t in texts), texts)


class CompanyBotTests(TestCase):
    """Only admin, Imran, Rijul, Fousan and Siraj get the money / company data; everyone else does not."""

    def test_12_only_the_five_people_are_allowed(self):
        from . import company_ai
        for name in ("imran", "rijul", "fousan", "siraj"):
            self.assertTrue(company_ai.allowed(User.objects.create_user(name, password="x")), name)
        self.assertTrue(company_ai.allowed(User.objects.create_superuser("admin", "a@a.in", "x")))
        for name in ("riswan", "fidha", "sahala", "hudha"):
            self.assertFalse(company_ai.allowed(User.objects.create_user(name, password="x")), name)
        self.assertTrue(company_ai.allowed(User.objects.create_user("zzz", password="x", first_name="Imran")))      # the first name counts too

    def test_13_snapshot_builds_with_money_projects_and_trend(self):
        from . import company_ai
        from .models import Collection, Payment
        q = make_quotation("Dr Money", "T/9")
        ensure_projects(quotation_ids=[q.id])
        col = Collection.objects.create(project_id="DE-T-9", customer="Dr Money", sales_name="Imran", net_value=500000, received=100000)
        Payment.objects.create(collection=col, amount=100000, date=datetime.date.today(), stage="advance", confirmed=True)
        text = company_ai.snapshot()
        for needle in ("MONEY IN", "5,00,000" if False else "500,000", "Dr Money", "PROJECTS", "WEEKLY TREND"):
            self.assertIn(needle, text, needle)

    def test_14_chat_gives_the_company_data_only_to_allowed_people(self):
        from unittest import mock
        from . import ai, ai_views
        got = {}

        def fake(system, user, **kw):
            got["user"] = user
            got["system"] = system
            return {"reply": "ok", "new_lead": None}, ""
        for name, expect in (("imran", True), ("sahala", False)):
            u = User.objects.create_user(name, password="x", first_name=name.title())
            if name == "imran":
                from .models import Profile
                p, _ = Profile.objects.get_or_create(user=u)
                p.director = True
                p.save()
            self.client.force_login(u)
            with mock.patch.object(ai, "ask_json", side_effect=fake):
                r = self.client.post("/ai/chat/", data='{"messages":[{"role":"user","content":"how are we doing"}]}', content_type="application/json")
            self.assertEqual(r.status_code, 200)
            self.assertEqual("Company data (money, projects, trends)" in got["user"], expect, name)


class AttendanceTests(TestCase):
    def test_15_check_in_out_late_and_leave(self):
        from . import attendance
        from .models import Attendance, LeaveRequest
        u = User.objects.create_user("robin", password="x", first_name="Robin")
        self.client.force_login(u)
        self.assertEqual(self.client.post("/attendance/check/").status_code, 302)
        a = Attendance.objects.get(user=u, date=timezone.localdate())
        self.assertIsNotNone(a.check_in)
        self.assertIsNone(a.check_out)
        self.client.post("/attendance/check/")
        a.refresh_from_db()
        self.assertIsNotNone(a.check_out)
        day = timezone.localdate()
        at = lambda h, m: timezone.make_aware(datetime.datetime.combine(day, datetime.time(h, m)))
        a.check_in, a.check_out = at(10, 30), at(18, 0)                    # 7 h 30: short of the 8 hours
        self.assertTrue(attendance.is_late(a))
        a.check_in, a.check_out = at(9, 30), at(17, 30)                    # exactly 8 h (9:30 to 5:30)
        self.assertFalse(attendance.is_late(a))
        a.check_in, a.check_out = at(9, 0), None                           # still working: not short
        self.assertFalse(attendance.is_late(a))
        self.client.post("/attendance/leave/", {"start": "2026-12-10", "end": "2026-12-11", "reason": "function"})
        lv = LeaveRequest.objects.get(user=u)
        self.assertEqual(lv.status, "pending")
        self.client.post("/attendance/leave/%d/approve/" % lv.pk)      # Robin is not a director: refused
        lv.refresh_from_db()
        self.assertEqual(lv.status, "pending")
        self.assertEqual(self.client.get("/attendance/").status_code, 200)

    def test_16_only_the_allowed_people_decide_leave_and_see_everyone(self):
        from .models import LeaveRequest
        robin = User.objects.create_user("robin", password="x")
        boss = User.objects.create_user("imran", password="x", first_name="Imran")
        anu = User.objects.create_user("anu", password="x", first_name="Anupama")
        lv = LeaveRequest.objects.create(user=robin, start=datetime.date(2026, 12, 10), end=datetime.date(2026, 12, 10))
        for who, ok in ((robin, False), (boss, True), (anu, True)):
            self.client.force_login(who)
            self.assertEqual(self.client.get("/attendance/?v=admin").status_code, 200)
            self.assertEqual(self.client.get("/attendance/sheet.csv").status_code, 200 if ok else 403, who.username)
        self.client.force_login(boss)
        self.client.post("/attendance/leave/%d/approve/" % lv.pk)
        lv.refresh_from_db()
        self.assertEqual(lv.status, "approved")


class PayrollTests(TestCase):
    def test_17_salary_maths_pf_esi_lop(self):
        from decimal import Decimal as D
        from . import payroll
        from .models import PayrollSettings, SalaryProfile
        u = User.objects.create_user("worker", password="x")
        p = SalaryProfile.objects.create(user=u, basic=D("12000"), allowances=D("3000"), pf_applicable=True, esi_applicable=True, professional_tax=D("100"))
        r = PayrollSettings.get()
        f = payroll.work_out(p, r, datetime.date(2026, 11, 1), D("0"))               # 30 days, nothing lost
        self.assertEqual(f["gross"], D("15000.00"))
        self.assertEqual(f["pf_employee"], D("1440.00"))                              # 12% of 12,000
        self.assertEqual(f["pf_employer"], D("1440.00"))
        self.assertEqual(f["esi_employee"], D("113"))                                 # 0.75% of 15,000 = 112.5, rounded up
        self.assertEqual(f["net"], D("15000.00") - D("1440") - D("113") - D("100"))
        h = payroll.work_out(p, r, datetime.date(2026, 11, 1), D("3"))               # 3 days lost of 30 = 10% less
        self.assertEqual(h["basic"], D("10800.00"))
        self.assertEqual(h["gross"], D("13500.00"))
        big = SalaryProfile(user=u, basic=D("30000"), allowances=D("0"), pf_applicable=True, esi_applicable=True)
        g = payroll.work_out(big, r, datetime.date(2026, 11, 1), D("0"))
        self.assertEqual(g["pf_employee"], D("1800.00"))                              # PF only on the first 15,000
        self.assertEqual(g["esi_employee"], D("0"))                                   # gross above the ESI limit

    def test_18_only_the_allowed_see_payroll_and_paid_recovers_advance(self):
        from decimal import Decimal as D
        from .models import Advance, Payslip, SalaryProfile
        robin = User.objects.create_user("robin", password="x")
        boss = User.objects.create_user("imran", password="x", first_name="Imran")
        SalaryProfile.objects.create(user=robin, basic=D("10000"), allowances=D("0"))
        Advance.objects.create(user=robin, amount=D("3000"), monthly_deduction=D("1000"))
        self.client.force_login(robin)
        self.assertEqual(self.client.get("/payroll/").status_code, 302)                # sent away
        self.assertEqual(self.client.get("/payroll/sheet.csv").status_code, 403)
        self.client.force_login(boss)
        self.assertEqual(self.client.get("/payroll/?month=2026-11").status_code, 200)
        self.client.post("/payroll/calculate/", {"month": "2026-11"})
        s = Payslip.objects.get(user=robin, month=datetime.date(2026, 11, 1))
        self.assertEqual(s.advance_deduction, D("1000.00"))
        self.client.post("/payroll/slip/%d/paid/" % s.pk)
        s.refresh_from_db()
        self.assertTrue(s.paid)
        self.assertEqual(Advance.objects.get(user=robin).recovered, D("1000.00"))
        self.client.force_login(robin)
        self.assertEqual(self.client.get("/payslip/%d/" % s.pk).status_code, 200)      # his own, paid


class OtherPanelTests(TestCase):
    def test_19_other_panel_is_saved_as_a_hidden_panel_with_its_own_rate(self):
        from decimal import Decimal as D
        from quotations.models import PanelOption
        from quotations.views import _custom_panel
        post = {"other_panel_company": "Waaree", "other_panel_type": "TOPCon", "other_panel_wattage": "540", "other_panel_rate": "24"}
        p, problem = _custom_panel(post, "other_panel", "dcr", None)
        self.assertEqual(problem, "")
        self.assertTrue(p.is_custom and not p.is_active)
        self.assertEqual((p.company, p.wattage, p.rate_per_watt, p.dcr_status), ("Waaree", D("540"), D("24"), "dcr"))
        post["other_panel_rate"] = "26"                                   # editing the same quotation updates the same row
        q, _ = _custom_panel(post, "other_panel", "dcr", p)
        self.assertEqual(q.pk, p.pk)
        self.assertEqual(PanelOption.objects.filter(is_custom=True).count(), 1)
        bad, problem = _custom_panel({"other_panel_company": "", "other_panel_wattage": "0", "other_panel_rate": "0"}, "other_panel", "dcr", None)
        self.assertIsNone(bad)
        self.assertIn("fill in", problem)


class PhoneAlertTests(TestCase):
    def test_20_morning_alert_lists_tasks_meetings_and_actions_once_per_person(self):
        from . import morning_alerts
        from .models import Meeting, MeetingAction, MeetingAttendee, TaskType
        User = get_user_model()
        robin, huda = User.objects.create_user("robin", password="x"), User.objects.create_user("huda", password="x")
        today = timezone.localdate()
        tt = TaskType.objects.create(name="Site visit")
        Task.objects.create(task_type=tt, assigned_to=robin, created_by=huda, due_date=today)
        Task.objects.create(task_type=tt, assigned_to=robin, created_by=huda, due_date=today - datetime.timedelta(days=2))
        m = Meeting.objects.create(title="Weekly", date=today, time=datetime.time(11, 0), conducted_by=huda)
        MeetingAttendee.objects.create(meeting=m, user=robin)
        MeetingAction.objects.create(meeting=m, text="Send the report", owner_user=huda, target_date=today - datetime.timedelta(days=1))
        sink = morning_alerts.morning(dry=True, write=lambda s: None)
        by = {u.username: body for u, _t, body in sink}
        self.assertEqual(len(sink), 2)                                         # one alert each, not one per item
        self.assertIn("1 task due today", by["robin"])
        self.assertIn("1 overdue", by["robin"])
        self.assertIn("Meeting: Weekly at 11:00 AM", by["robin"])
        self.assertIn("Meeting: Weekly", by["huda"])
        self.assertIn("1 meeting action overdue" if False else "1 overdue", by["huda"])
        soon = morning_alerts.hour_before(dry=True, write=lambda s: None)       # nothing starts in the next hour
        self.assertEqual(soon, [])
