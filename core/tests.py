from django.urls import reverse

from .audit import log_action, read_recent
from .testing import AniLinkTestCase


class AuditLogTests(AniLinkTestCase):
    def test_actions_are_appended_not_overwritten(self):
        log_action(self.manager, "FIRST", "one")
        log_action(self.manager, "SECOND", "two")
        lines = self.read_audit_log().splitlines()
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[0].endswith("manager | FIRST | one"))

    def test_newest_entries_come_first(self):
        log_action(self.manager, "FIRST")
        log_action(self.encoder, "SECOND")
        entries = read_recent(10)
        self.assertEqual([entry["action"] for entry in entries], ["SECOND", "FIRST"])

    def test_missing_log_file_gives_an_empty_list(self):
        self.assertEqual(read_recent(), [])

    def test_damaged_line_does_not_crash(self):
        (self.temp_dir / "audit.log").write_text("this line is not in the right format\n", encoding="utf-8")
        entries = read_recent()
        self.assertEqual(entries[0]["action"], "UNREADABLE")

    def test_separator_in_details_cannot_break_the_format(self):
        log_action(self.manager, "TEST", "a | b\nc")
        entry = read_recent(1)[0]
        self.assertEqual(entry["detail"], "a / b c")


class DashboardTests(AniLinkTestCase):
    def test_dashboard_still_opens_when_price_file_is_damaged(self):
        (self.temp_dir / "prices.json").write_text("{ not json", encoding="utf-8")
        self.login(self.manager)
        response = self.client.get(reverse("core:dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "The price list needs attention")
