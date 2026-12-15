from decimal import Decimal

from django.test import SimpleTestCase
from django.urls import reverse

from core.testing import AniLinkTestCase

from .models import Member
from .services import count_by_status, suggest_next_member_id, validate_member_values


class MemberServiceTests(SimpleTestCase):
    def fields_with_errors(self, *values):
        return [field for field, message in validate_member_values(*values)]

    def test_valid_member(self):
        self.assertEqual(self.fields_with_errors("M-0010", "Juana Cruz", "Poblacion", "09171234567", "1.25"), [])

    def test_contact_number_with_spaces_and_dashes_is_accepted(self):
        self.assertEqual(self.fields_with_errors("M-0010", "Juana Cruz", "Poblacion", "0917-123 4567", "1"), [])

    def test_invalid_values(self):
        cases = (
            (("X-10", "Juana Cruz", "Poblacion", "09171234567", "1"), "member_id"),
            (("M-0010", "", "Poblacion", "09171234567", "1"), "full_name"),
            (("M-0010", "Juana Cruz", "", "09171234567", "1"), "barangay"),
            (("M-0010", "Juana Cruz", "Poblacion", "12345", "1"), "contact_number"),
            (("M-0010", "Juana Cruz", "Poblacion", "09171234567", "0"), "farm_area_ha"),
            (("M-0010", "Juana Cruz", "Poblacion", "09171234567", "-2"), "farm_area_ha"),
            (("M-0010", "Juana Cruz", "Poblacion", "09171234567", "abc"), "farm_area_ha"),
            (("M-0010", "Juana Cruz", "Poblacion", "09171234567", "501"), "farm_area_ha"),
        )
        for values, field in cases:
            with self.subTest(values=values):
                self.assertIn(field, self.fields_with_errors(*values))

    def test_suggest_next_member_id(self):
        self.assertEqual(suggest_next_member_id([]), "M-0001")
        self.assertEqual(suggest_next_member_id(["M-0001", "M-0004", "bad"]), "M-0005")


class MemberViewTests(AniLinkTestCase):
    def test_manager_can_add_a_member(self):
        self.login(self.manager)
        response = self.client.post(reverse("members:create"), {
            "member_id": "m-0010", "full_name": "Dina Santos", "barangay": "Poblacion",
            "contact_number": "0917 555 1234", "farm_area_ha": "2.5",
        })
        member = Member.objects.get(member_id="M-0010")
        self.assertRedirects(response, reverse("members:detail", args=[member.pk]))
        self.assertEqual(member.contact_number, "09175551234")
        self.assertIn("MEMBER_CREATED", self.read_audit_log())

    def test_duplicate_member_id_is_rejected(self):
        self.login(self.manager)
        response = self.client.post(reverse("members:create"), {
            "member_id": "M-0001", "full_name": "Someone Else", "barangay": "Poblacion",
            "contact_number": "09175551234", "farm_area_ha": "1",
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "already used by another member")
        self.assertEqual(Member.objects.filter(member_id="M-0001").count(), 1)

    def test_count_by_status(self):
        counts = count_by_status(Member.objects.all())
        self.assertEqual(counts, {"active": 2, "inactive": 1, "total": 3})

    def test_live_search_returns_only_the_rows(self):
        self.login(self.encoder)
        response = self.client.get(reverse("members:list"), {"q": "Ben"}, HTTP_HX_REQUEST="true")
        self.assertContains(response, "Ben Cruz")
        self.assertNotContains(response, "Ana Reyes")
        self.assertNotContains(response, "<html")
