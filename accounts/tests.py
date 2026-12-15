"""
RBAC tests: every page is checked against every role.

Expected status codes:
  200 = page opens   403 = access denied   302 = redirected
"""

from datetime import date
from decimal import Decimal

from django.urls import reverse

from core.testing import AniLinkTestCase
from harvests.models import Harvest
from hauling.models import HaulingTrip, Vehicle


class RoleAccessTests(AniLinkTestCase):
    def setUp(self):
        super().setUp()
        self.own_harvest = Harvest.objects.create(
            member=self.member, crop="RICE", grade="A", weight_kg=Decimal("120"),
            price_per_kg=Decimal("25.00"), value=Decimal("3000.00"), harvest_date=date(2026, 11, 3),
        )
        self.other_harvest = Harvest.objects.create(
            member=self.other_member, crop="CORN", grade="B", weight_kg=Decimal("100"),
            price_per_kg=Decimal("15.50"), value=Decimal("1550.00"), harvest_date=date(2026, 11, 3),
        )
        vehicle = Vehicle.objects.create(plate_number="KAB 2741", description="Truck", capacity_kg=Decimal("3500"))
        self.trip = HaulingTrip.objects.create(vehicle=vehicle, driver_name="Jose Ramos",
                                               destination="Agdao Public Market", trip_date=date(2026, 11, 5))

    def access_table(self):
        """(page name, url, expected status for Manager, Encoder, Farmer)"""
        m = self.member.pk
        own, other = self.own_harvest.pk, self.other_harvest.pk
        return (
            ("dashboard", reverse("core:dashboard"), (200, 200, 302)),
            ("member list", reverse("members:list"), (200, 200, 403)),
            ("add member", reverse("members:create"), (200, 403, 403)),
            ("member detail", reverse("members:detail", args=[m]), (200, 200, 403)),
            ("edit member", reverse("members:edit", args=[m]), (200, 403, 403)),
            ("harvest list", reverse("harvests:list"), (200, 200, 403)),
            ("record harvest", reverse("harvests:create"), (200, 200, 403)),
            ("own harvest detail", reverse("harvests:detail", args=[own]), (200, 200, 200)),
            ("other member's harvest", reverse("harvests:detail", args=[other]), (200, 200, 403)),
            ("edit harvest", reverse("harvests:edit", args=[own]), (200, 403, 403)),
            ("import CSV", reverse("harvests:import"), (200, 200, 403)),
            ("export CSV", reverse("harvests:export"), (200, 403, 403)),
            ("summary", reverse("harvests:summary"), (200, 200, 403)),
            ("my harvests", reverse("harvests:mine"), (403, 403, 200)),
            ("price list", reverse("harvests:prices"), (200, 200, 403)),
            ("user list", reverse("accounts:users"), (200, 403, 403)),
            ("create user", reverse("accounts:user_create"), (200, 403, 403)),
            ("audit log", reverse("core:audit_log"), (200, 403, 403)),
            ("trip list", reverse("hauling:list"), (200, 200, 403)),
            ("plan a trip", reverse("hauling:create"), (200, 200, 403)),
            ("trip detail", reverse("hauling:detail", args=[self.trip.pk]), (200, 200, 403)),
            ("edit trip", reverse("hauling:edit", args=[self.trip.pk]), (200, 200, 403)),
            ("vehicles", reverse("hauling:vehicles"), (200, 403, 403)),
            ("income overview", reverse("market:overview"), (200, 403, 403)),
            ("income report", reverse("market:report", args=["by-crop"]), (200, 403, 403)),
            ("export income report", reverse("market:report_export", args=["by-trip"]), (200, 403, 403)),
        )

    def test_every_page_for_every_role(self):
        users = (self.manager, self.encoder, self.farmer)
        for name, url, expected_codes in self.access_table():
            for user, expected in zip(users, expected_codes):
                with self.subTest(page=name, user=user.username):
                    self.client.force_login(user)
                    response = self.client.get(url)
                    self.assertEqual(response.status_code, expected)

    def test_visitor_who_is_not_logged_in_is_sent_to_login(self):
        for name, url, _ in self.access_table():
            with self.subTest(page=name):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 302)
                self.assertIn(reverse("accounts:login"), response["Location"])

    def test_encoder_cannot_delete_a_harvest(self):
        self.login(self.encoder)
        response = self.client.post(reverse("harvests:delete", args=[self.own_harvest.pk]))
        self.assertEqual(response.status_code, 403)
        self.assertTrue(Harvest.objects.filter(pk=self.own_harvest.pk).exists())

    def test_encoder_cannot_change_prices(self):
        self.login(self.encoder)
        data = {f"{crop}_{grade}": "1.00" for crop in ("RICE", "CORN", "EGGPLANT", "TOMATO", "ONION") for grade in "ABC"}
        response = self.client.post(reverse("harvests:prices"), data)
        self.assertEqual(response.status_code, 403)

    def test_encoder_cannot_deactivate_a_member(self):
        self.login(self.encoder)
        response = self.client.post(reverse("members:toggle", args=[self.member.pk]))
        self.assertEqual(response.status_code, 403)
        self.member.refresh_from_db()
        self.assertTrue(self.member.is_active)

    def test_denied_access_is_written_to_the_audit_log(self):
        self.login(self.farmer)
        self.client.get(reverse("harvests:detail", args=[self.other_harvest.pk]))
        log = self.read_audit_log()
        self.assertIn("farmer | ACCESS_DENIED", log)


class LoginTests(AniLinkTestCase):
    def test_wrong_password_is_refused_and_logged(self):
        response = self.client.post(reverse("accounts:login"), {"username": "manager", "password": "wrong"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Incorrect username or password")
        self.assertIn("manager | LOGIN_FAILED", self.read_audit_log())

    def test_correct_password_logs_in(self):
        from core.testing import PASSWORD

        response = self.client.post(reverse("accounts:login"), {"username": "encoder", "password": PASSWORD})
        self.assertRedirects(response, reverse("core:dashboard"))

    def test_farmer_account_must_be_linked_to_a_member(self):
        self.login(self.manager)
        response = self.client.post(reverse("accounts:user_create"), {
            "first_name": "New Farmer", "username": "newfarmer", "role": "Farmer",
            "password1": "a-strong-pass-2026", "password2": "a-strong-pass-2026",
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "must be linked to a member record")
