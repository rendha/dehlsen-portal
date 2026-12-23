"""Quotations list on a lead.  Run:  py manage.py test portal.tests_quotelist -v 2   (throw-away test database)"""
import datetime
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase

from .models import Lead, Profile

User = get_user_model()


def mk(offer, phone="9846000001", name="Dr Test", **kw):
    from quotations.models import PanelOption, Quotation
    po, _ = PanelOption.objects.get_or_create(company="Waaree", dcr_status="dcr", wattage=Decimal("540"), defaults={"rate_per_watt": Decimal("30")})
    return Quotation.objects.create(panel_option=po, panel_quantity=10, offer_no=offer, customer_name=name, phone=phone, date=datetime.date(2026, 10, 29), system_size=Decimal("5"),
                                    inverter_make="Growatt", inverter_model="5kW", final_quotation_price=Decimal("345000"), **kw)


class QuoteListTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.u = User.objects.create_user("imran", password="x", first_name="Imran")
        p, _ = Profile.objects.get_or_create(user=cls.u)
        p.director = True
        p.save()
        cls.q1, cls.q2, cls.q3 = mk("A/1"), mk("A/2"), mk("B/9", phone="9000000009", name="Someone Else")
        cls.lead = Lead.objects.create(customer_name="Dr Test", phone="9846000001", entered_by=cls.u, assigned_to=cls.u, quotation_id=cls.q1.id)

    def setUp(self):
        self.client.force_login(self.u)

    def test_list_shows_only_this_customers_quotations_with_details(self):
        r = self.client.get("/leads/%d/link/" % self.lead.id)
        self.assertEqual(r.status_code, 200)
        html = r.content.decode()
        self.assertIn("A/1", html); self.assertIn("A/2", html); self.assertNotIn("B/9", html)
        self.assertIn("Growatt 5kW", html); self.assertIn("5 kW", html); self.assertIn("Waaree 540W x 10", html); self.assertNotIn("&#8377; ₹", html); self.assertIn("/sales/view/%d/Dr_Test_5kW.pdf" % self.q1.id, html); self.assertIn("Delete", html); self.assertIn("Use this quotation", html); self.assertIn("View PDF", html)

    def test_ok_makes_it_the_leads_quotation(self):
        self.client.post("/leads/%d/link/save/" % self.lead.id, {"quotation": self.q2.id})
        self.lead.refresh_from_db()
        self.assertEqual(self.lead.quotation_id, self.q2.id)

    def test_delete_removes_it_and_unlinks_if_it_was_the_leads(self):
        self.client.post("/leads/%d/link/%d/delete/" % (self.lead.id, self.q1.id))
        from quotations.models import Quotation
        self.assertFalse(Quotation.objects.filter(pk=self.q1.id).exists())
        self.lead.refresh_from_db()
        self.assertIsNone(self.lead.quotation_id)

    def test_delete_refused_for_a_confirmed_customer(self):
        self.q2.is_customer = True; self.q2.save()
        self.client.post("/leads/%d/link/%d/delete/" % (self.lead.id, self.q2.id))
        from quotations.models import Quotation
        self.assertTrue(Quotation.objects.filter(pk=self.q2.id).exists())

    def test_delete_refused_when_another_lead_holds_it(self):
        Lead.objects.create(customer_name="Other", phone="9111111111", entered_by=self.u, assigned_to=self.u, quotation_id=self.q2.id)
        self.client.post("/leads/%d/link/%d/delete/" % (self.lead.id, self.q2.id))
        from quotations.models import Quotation
        self.assertTrue(Quotation.objects.filter(pk=self.q2.id).exists())

    def test_leads_button_says_quotations(self):
        r = self.client.get("/leads/")
        self.assertIn("Quotations</a>", r.content.decode())
