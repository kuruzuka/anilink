"""Shared helpers for the automated tests."""

import shutil
import tempfile
from decimal import Decimal
from pathlib import Path

from django.contrib.auth.models import Group, User
from django.test import TestCase, override_settings

from accounts.roles import ENCODER, FARMER, MANAGER
from harvests.pricing import PriceList
from members.models import Member

PASSWORD = "test-pass-2026"

TEST_PRICES = {
    "RICE": {"A": Decimal("25.00"), "B": Decimal("22.00"), "C": Decimal("18.00")},
    "CORN": {"A": Decimal("18.00"), "B": Decimal("15.50"), "C": Decimal("13.00")},
    "EGGPLANT": {"A": Decimal("45.00"), "B": Decimal("38.00"), "C": Decimal("30.00")},
    "TOMATO": {"A": Decimal("40.00"), "B": Decimal("32.00"), "C": Decimal("25.00")},
    "ONION": {"A": Decimal("90.00"), "B": Decimal("75.00"), "C": Decimal("60.00")},
}


class AniLinkTestCase(TestCase):
    """
    Every test gets its own temporary folder for prices.json, audit.log, and
    exports, so the tests never touch the real files.
    """

    def setUp(self):
        self.temp_dir = Path(tempfile.mkdtemp())
        self.settings_override = override_settings(
            PRICE_FILE=self.temp_dir / "prices.json",
            PRICE_BACKUP_FILE=self.temp_dir / "prices.backup.json",
            AUDIT_LOG_FILE=self.temp_dir / "audit.log",
            EXPORT_DIR=self.temp_dir / "exports",
        )
        self.settings_override.enable()
        PriceList(TEST_PRICES).save()

        self.member = Member.objects.create(
            member_id="M-0001", full_name="Ana Reyes", barangay="San Isidro",
            contact_number="09171234567", farm_area_ha=Decimal("1.50"),
        )
        self.other_member = Member.objects.create(
            member_id="M-0002", full_name="Ben Cruz", barangay="Poblacion",
            contact_number="09181234567", farm_area_ha=Decimal("2.00"),
        )
        self.inactive_member = Member.objects.create(
            member_id="M-0003", full_name="Cora Lim", barangay="Santa Cruz",
            contact_number="09191234567", farm_area_ha=Decimal("0.80"), is_active=False,
        )

        self.manager = self.make_user("manager", MANAGER)
        self.encoder = self.make_user("encoder", ENCODER)
        self.farmer = self.make_user("farmer", FARMER)
        self.member.user = self.farmer
        self.member.save()

    def tearDown(self):
        self.settings_override.disable()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def make_user(self, username, role):
        user = User.objects.create_user(username=username, password=PASSWORD, first_name=username.title())
        user.groups.set([Group.objects.get(name=role)])
        return user

    def login(self, user):
        self.client.force_login(user)

    def read_audit_log(self):
        try:
            return (self.temp_dir / "audit.log").read_text(encoding="utf-8")
        except FileNotFoundError:
            return ""
