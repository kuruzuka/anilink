import json
from datetime import date, timedelta
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from core.testing import TEST_PRICES, AniLinkTestCase

from .models import Harvest
from core.errors import AniLinkError, ImportFileError, PriceListError

from .pricing import PriceList
from .services import (
    compute_value,
    grand_total,
    monthly_totals,
    parse_import_file,
    summarize_by_crop,
    summarize_by_member,
    totals_match,
    validate_harvest_values,
)

TODAY = date(2026, 11, 10)


def csv_file(text, name="harvests.csv"):
    return SimpleUploadedFile(name, text.encode("utf-8"), content_type="text/csv")


class ValueAndValidationTests(AniLinkTestCase):
    def fields(self, member=None, crop="RICE", grade="A", weight="120", day=TODAY):
        member = member or self.member
        weight = Decimal(weight) if weight is not None else None
        return [field for field, msg in validate_harvest_values(member, crop, grade, weight, day, today=TODAY)]

    def test_value_is_weight_times_price(self):
        self.assertEqual(compute_value(Decimal("120"), Decimal("25.00")), Decimal("3000.00"))

    def test_value_is_rounded_to_centavos(self):
        self.assertEqual(compute_value(Decimal("1.25"), Decimal("15.50")), Decimal("19.38"))

    def test_valid_batch(self):
        self.assertEqual(self.fields(), [])

    def test_weight_boundaries(self):
        self.assertEqual(self.fields(weight="5000"), [])          # exactly the limit is allowed
        self.assertEqual(self.fields(weight="0.01"), [])
        self.assertIn("weight_kg", self.fields(weight="5000.01"))
        self.assertIn("weight_kg", self.fields(weight="0"))
        self.assertIn("weight_kg", self.fields(weight="-1"))
        self.assertIn("weight_kg", self.fields(weight="1.234"))   # too many decimal places

    def test_date_boundaries(self):
        self.assertEqual(self.fields(day=TODAY), [])                # today is allowed
        self.assertIn("harvest_date", self.fields(day=TODAY + timedelta(days=1)))

    def test_deactivated_member_is_rejected(self):
        self.assertIn("member", self.fields(member=self.inactive_member))

    def test_unknown_crop_and_grade(self):
        self.assertIn("crop", self.fields(crop="MANGO"))
        self.assertIn("grade", self.fields(grade="D"))


class PriceFileTests(AniLinkTestCase):
    def test_load_saved_prices(self):
        prices = PriceList.load()
        self.assertEqual(prices["RICE"]["A"], Decimal("25.00"))
        self.assertEqual(prices.price_for("ONION", "C"), Decimal("60.00"))

    def test_price_list_is_read_only(self):
        """Encapsulation: the prices can be read like a dictionary but not changed."""
        prices = PriceList.load()
        with self.assertRaises(TypeError):
            prices["RICE"]["A"] = Decimal("1")
        with self.assertRaises(TypeError):
            prices["RICE"] = {}
        self.assertEqual(prices.price_for("RICE", "A"), Decimal("25.00"))

    def test_price_list_behaves_like_a_dictionary(self):
        """Inheritance from Mapping gives get(), keys(), and "in" for free."""
        prices = PriceList.load()
        self.assertIn("CORN", prices)
        self.assertEqual(len(prices), 5)
        self.assertIsNone(prices.get("MANGO"))

    def test_missing_file(self):
        (self.temp_dir / "prices.json").unlink()
        with self.assertRaisesMessage(PriceListError, "was not found"):
            PriceList.load()

    def test_malformed_file(self):
        (self.temp_dir / "prices.json").write_text('{"RICE": {"A": 25.0,', encoding="utf-8")
        with self.assertRaisesMessage(PriceListError, "damaged"):
            PriceList.load()

    def test_negative_price_in_file(self):
        (self.temp_dir / "prices.json").write_text(json.dumps({"RICE": {"A": -5}}), encoding="utf-8")
        with self.assertRaises(PriceListError):
            PriceList.load()

    def test_missing_price_for_a_grade(self):
        with self.assertRaisesMessage(PriceListError, "No buying price is set"):
            PriceList({"RICE": {"A": Decimal("25")}}).price_for("RICE", "B")

    def test_saving_keeps_a_backup_and_restore_works(self):
        new_prices = {crop: dict(grades) for crop, grades in TEST_PRICES.items()}
        new_prices["RICE"]["A"] = Decimal("30.00")
        PriceList(new_prices).save()
        self.assertEqual(PriceList.load()["RICE"]["A"], Decimal("30.00"))
        PriceList.restore_backup()
        self.assertEqual(PriceList.load()["RICE"]["A"], Decimal("25.00"))


class CsvImportTests(AniLinkTestCase):
    def members(self):
        return {m.member_id: m for m in (self.member, self.other_member, self.inactive_member)}

    def test_valid_and_invalid_rows(self):
        text = (
            "member_id,crop,grade,weight_kg,harvest_date\n"
            "M-0001,RICE,A,120,2026-11-03\n"          # line 2: valid
            "m-0002,corn,b,100.5,2026-11-04\n"        # line 3: valid (lowercase accepted)
            "M-0099,RICE,A,50,2026-11-04\n"           # line 4: unknown member
            "M-0001,RICE,A,abc,2026-11-04\n"          # line 5: not a number
            "M-0001,RICE,A,10,11/04/2026\n"           # line 6: wrong date format
            "M-0003,RICE,A,10,2026-11-04\n"           # line 7: deactivated member
            "M-0001,MANGO,A,10,2026-11-04\n"          # line 8: unknown crop
        )
        valid, errors = parse_import_file(csv_file(text), self.members(), PriceList.load(), today=TODAY)
        self.assertEqual(len(valid), 2)
        self.assertEqual(valid[0]["value"], Decimal("3000.00"))
        self.assertEqual(valid[1]["value"], Decimal("1557.75"))
        self.assertEqual([line for line, message in errors], [4, 5, 6, 7, 8])

    def test_missing_columns(self):
        with self.assertRaisesMessage(ImportFileError, "Missing column(s): grade, harvest_date"):
            parse_import_file(csv_file("member_id,crop,weight_kg\nM-0001,RICE,1\n"), self.members(), PriceList.load(), TODAY)

    def test_binary_file(self):
        with self.assertRaises(ImportFileError):
            parse_import_file(SimpleUploadedFile("x.csv", b"\x89PNG\r\n\x1a\n\x00\x00"), self.members(), PriceList.load(), TODAY)

    def test_empty_file_and_header_only(self):
        with self.assertRaisesMessage(ImportFileError, "empty"):
            parse_import_file(csv_file(""), self.members(), PriceList.load(), TODAY)
        with self.assertRaisesMessage(ImportFileError, "no records"):
            parse_import_file(csv_file("member_id,crop,grade,weight_kg,harvest_date\n"), self.members(), PriceList.load(), TODAY)

    def test_import_page_saves_valid_rows_and_reports_the_rest(self):
        self.login(self.encoder)
        yesterday = (timezone.localdate() - timedelta(days=1)).isoformat()
        text = f"member_id,crop,grade,weight_kg,harvest_date\nM-0001,RICE,A,120,{yesterday}\nM-0001,RICE,A,-5,{yesterday}\n"
        response = self.client.post(reverse("harvests:import"), {"file": csv_file(text)})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["result"]["saved"], 1)
        self.assertEqual(response.context["result"]["rejected"], [(3, "Weight must be greater than 0 kg.")])
        self.assertEqual(Harvest.objects.get().source, "CSV")
        self.assertIn("CSV_IMPORT", self.read_audit_log())

    def test_import_page_refuses_non_csv_file_name(self):
        self.login(self.encoder)
        response = self.client.post(reverse("harvests:import"), {"file": csv_file("x", name="data.xlsx")})
        self.assertContains(response, "Choose a file that ends in .csv.")


class HarvestRecordTests(AniLinkTestCase):
    def post_harvest(self, **overrides):
        data = {"member": self.member.pk, "crop": "RICE", "grade": "A", "weight_kg": "120",
                "harvest_date": timezone.localdate().isoformat()}
        data.update(overrides)
        return self.client.post(reverse("harvests:create"), data)

    def test_recording_a_harvest_saves_price_and_value(self):
        self.login(self.encoder)
        response = self.post_harvest()
        self.assertRedirects(response, reverse("harvests:list"))
        harvest = Harvest.objects.get()
        self.assertEqual((harvest.price_per_kg, harvest.value), (Decimal("25.00"), Decimal("3000.00")))
        self.assertEqual(harvest.recorded_by, self.encoder)
        self.assertIn("encoder | HARVEST_CREATED", self.read_audit_log())

    def test_invalid_harvest_is_not_saved(self):
        self.login(self.encoder)
        response = self.post_harvest(weight_kg="6000")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Weight cannot be more than 5,000 kg")
        self.assertEqual(Harvest.objects.count(), 0)

    def test_price_change_does_not_change_old_records(self):
        self.login(self.manager)
        self.post_harvest()
        new_prices = {crop: dict(grades) for crop, grades in TEST_PRICES.items()}
        new_prices["RICE"]["A"] = Decimal("30.00")
        PriceList(new_prices).save()
        self.assertEqual(Harvest.objects.get().value, Decimal("3000.00"))

    def test_editing_keeps_original_price_unless_grade_changes(self):
        self.login(self.manager)
        self.post_harvest()
        harvest = Harvest.objects.get()
        new_prices = {crop: dict(grades) for crop, grades in TEST_PRICES.items()}
        new_prices["RICE"]["A"] = Decimal("30.00")
        PriceList(new_prices).save()

        edit_url = reverse("harvests:edit", args=[harvest.pk])
        base = {"member": self.member.pk, "crop": "RICE", "harvest_date": harvest.harvest_date.isoformat()}
        self.client.post(edit_url, {**base, "grade": "A", "weight_kg": "100"})
        harvest.refresh_from_db()
        self.assertEqual((harvest.price_per_kg, harvest.value), (Decimal("25.00"), Decimal("2500.00")))

        self.client.post(edit_url, {**base, "grade": "B", "weight_kg": "100"})
        harvest.refresh_from_db()
        self.assertEqual((harvest.price_per_kg, harvest.value), (Decimal("22.00"), Decimal("2200.00")))

    def test_export_writes_a_csv_file(self):
        self.login(self.manager)
        self.post_harvest()
        response = self.client.get(reverse("harvests:export"))
        content = b"".join(response.streaming_content).decode("utf-8").splitlines()
        self.assertEqual(content[0].split(",")[:3], ["record_no", "member_id", "member_name"])
        self.assertEqual(len(content), 2)
        self.assertEqual(len(list((self.temp_dir / "exports").glob("*.csv"))), 1)


class SummaryTests(AniLinkTestCase):
    def setUp(self):
        super().setUp()
        rows = (
            (self.member, "RICE", "A", "120", "25.00", date(2026, 11, 3)),
            (self.member, "CORN", "B", "100", "15.50", date(2026, 10, 15)),
            (self.other_member, "RICE", "C", "50", "18.00", date(2026, 6, 1)),
        )
        for member, crop, grade, weight, price, day in rows:
            Harvest.objects.create(member=member, crop=crop, grade=grade, weight_kg=Decimal(weight),
                                   price_per_kg=Decimal(price), value=compute_value(Decimal(weight), Decimal(price)),
                                   harvest_date=day)
        self.harvests = list(Harvest.objects.select_related("member"))

    def test_totals(self):
        overall = grand_total(self.harvests)
        self.assertEqual(overall, {"batches": 3, "weight": Decimal("270.00"), "value": Decimal("5450.00")})

    def test_by_crop_and_by_member_add_up(self):
        overall = grand_total(self.harvests)
        by_crop = summarize_by_crop(self.harvests)
        by_member = summarize_by_member(self.harvests)
        self.assertEqual(by_crop[0]["code"], "RICE")
        self.assertEqual(by_crop[0]["value"], Decimal("3900.00"))
        self.assertTrue(totals_match(by_crop, overall))
        self.assertTrue(totals_match(by_member, overall))

    def test_monthly_totals_cover_six_months(self):
        trend = monthly_totals(self.harvests, months=6, today=TODAY)
        self.assertEqual([point["label"] for point in trend][0], "Jun 2026")
        self.assertEqual(trend[-1]["value"], Decimal("3000.00"))   # November
        self.assertEqual(trend[0]["value"], Decimal("900.00"))     # June

    def test_monthly_totals_cross_the_new_year(self):
        trend = monthly_totals([], months=3, today=date(2027, 1, 20))
        self.assertEqual([point["label"] for point in trend], ["Nov 2026", "Dec 2026", "Jan 2027"])

    def test_empty_summary_page(self):
        Harvest.objects.all().delete()
        self.login(self.manager)
        response = self.client.get(reverse("harvests:summary"))
        self.assertContains(response, "There are no harvest records yet.")
