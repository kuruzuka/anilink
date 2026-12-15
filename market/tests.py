from datetime import timedelta
from decimal import Decimal

from django.urls import reverse
from django.utils import timezone

from core.errors import SaleError
from hauling.tests import HaulingTestCase

from .finance import TripFinancials
from .models import MarketSale
from .reports import REPORT_TYPES, CropIncomeReport, MonthlyIncomeReport, Report, TripIncomeReport
from .services import record_sale

TODAY = timezone.localdate()


class SaleTestCase(HaulingTestCase):
    """A delivered trip carrying 400 kg rice A (₱10,000) and 500 kg corn B (₱7,750), hauling cost ₱2,500."""

    def setUp(self):
        super().setUp()
        self.trip = self.make_trip()
        self.trip.add_batches([self.batch_400, self.batch_500])
        self.trip.mark_delivered(Decimal("1500"), Decimal("800"), Decimal("200"))

    def sell(self, crop="RICE", grade="A", weight="400", price="30.00", day=None):
        return record_sale(self.trip, crop, grade, Decimal(weight), Decimal(price), "Mabuhay Wholesale", day or TODAY)


class SaleRuleTests(SaleTestCase):
    def test_sale_value_and_net_income(self):
        self.sell("RICE", "A", "400", "30.00")      # 12,000.00
        self.sell("CORN", "B", "450", "20.00")      #  9,000.00 (50 kg not sold)
        money = TripFinancials(self.trip)
        self.assertEqual(money.revenue, Decimal("21000.00"))
        self.assertEqual(money.buying_cost, Decimal("17750.00"))
        self.assertEqual(money.hauling_cost, Decimal("2500"))
        self.assertEqual(money.net_income, Decimal("750.00"))
        self.assertEqual(money.margin_percent, Decimal("3.6"))
        self.assertEqual(money.unsold_kg, Decimal("50"))

    def test_cannot_sell_more_than_was_hauled(self):
        self.sell("RICE", "A", "300")
        with self.assertRaisesMessage(SaleError, "Only 100.00 kg of Rice (palay) grade A is left"):
            self.sell("RICE", "A", "100.01")
        self.sell("RICE", "A", "100")              # exactly what is left is allowed
        with self.assertRaisesMessage(SaleError, "no Rice (palay) grade A left"):
            self.sell("RICE", "A", "1")

    def test_cannot_sell_a_crop_that_was_not_hauled(self):
        with self.assertRaisesMessage(SaleError, "no Tomato grade A left"):
            self.sell("TOMATO", "A", "10")

    def test_other_sale_rules(self):
        with self.assertRaisesMessage(SaleError, "greater than 0"):
            self.sell(weight="0")
        with self.assertRaisesMessage(SaleError, "selling price"):
            self.sell(price="0")
        with self.assertRaisesMessage(SaleError, "before the trip date"):
            self.sell(day=TODAY - timedelta(days=1))
        with self.assertRaisesMessage(SaleError, "in the future"):
            self.sell(day=TODAY + timedelta(days=1))

    def test_planned_trip_cannot_have_sales(self):
        planned = self.make_trip()
        planned.add_batches([self.batch_600])
        with self.assertRaisesMessage(SaleError, "has not been delivered"):
            record_sale(planned, "RICE", "B", Decimal("10"), Decimal("30"), "Buyer", TODAY)


class HaulingShareTests(SaleTestCase):
    def test_hauling_cost_is_shared_by_weight_and_adds_up(self):
        shares = TripFinancials(self.trip).hauling_cost_by_crop()
        # 2,500 x 400/900 = 1,111.11 and 2,500 x 500/900 = 1,388.89
        self.assertEqual(shares, {"RICE": Decimal("1111.11"), "CORN": Decimal("1388.89")})
        self.assertEqual(sum(shares.values()), Decimal("2500"))

    def test_rounding_difference_goes_to_the_heaviest_crop(self):
        trip = self.make_trip()
        trip.fuel_cost, trip.driver_fee, trip.other_cost = Decimal("100"), Decimal("0"), Decimal("0")
        trip.save()
        a = self.make_harvest("100", "TOMATO", "A", "40.00")
        b = self.make_harvest("100", "ONION", "A", "90.00")
        c = self.make_harvest("100", "EGGPLANT", "A", "45.00")
        trip.add_batches([a, b, c])
        shares = TripFinancials(trip).hauling_cost_by_crop()
        # 100 / 3 = 33.33 each; the extra 0.01 goes to one crop so the total is exactly 100.
        self.assertEqual(sum(shares.values()), Decimal("100"))
        self.assertEqual(sorted(shares.values()), [Decimal("33.33"), Decimal("33.33"), Decimal("33.34")])


class ReportClassTests(SaleTestCase):
    def setUp(self):
        super().setUp()
        self.sell("RICE", "A", "400", "30.00")
        self.sell("CORN", "B", "450", "20.00")

    def test_report_is_abstract(self):
        """Abstraction: the base class cannot be used on its own."""
        with self.assertRaises(TypeError):
            Report([self.trip])

    def test_every_report_gives_the_same_grand_total(self):
        """Polymorphism: three different build_rows(), one shared totals()."""
        for report_class in REPORT_TYPES.values():
            with self.subTest(report=report_class.__name__):
                totals = report_class([self.trip]).totals()
                self.assertEqual(totals["revenue"], Decimal("21000.00"))
                self.assertEqual(totals["net_income"], Decimal("750.00"))
                self.assertEqual(totals["margin"], Decimal("3.6"))

    def test_crop_report_rows(self):
        rows = {row["code"]: row for row in CropIncomeReport([self.trip]).rows()}
        self.assertEqual(rows["RICE"]["net_income"], Decimal("888.89"))     # 12,000 - 10,000 - 1,111.11
        self.assertEqual(rows["CORN"]["net_income"], Decimal("-138.89"))    #  9,000 - 7,750 - 1,388.89
        self.assertEqual(CropIncomeReport([self.trip]).totals()["trips"], 1)

    def test_planned_and_cancelled_trips_are_left_out(self):
        planned = self.make_trip()
        planned.add_batches([self.batch_600])
        self.assertEqual(len(TripIncomeReport([self.trip, planned])), 1)
        self.assertEqual(len(MonthlyIncomeReport([planned])), 0)

    def test_export_writes_rows_and_a_total(self):
        path = TripIncomeReport([self.trip]).export_csv()
        lines = path.read_text(encoding="utf-8").splitlines()
        self.assertEqual(lines[0].split(",")[:3], ["Trip", "Date", "Market"])
        self.assertEqual(len(lines), 3)                 # header, one trip, total
        self.assertTrue(lines[-1].startswith("TOTAL"))


class MarketPageTests(SaleTestCase):
    def test_manager_records_a_sale_on_the_trip_page(self):
        self.login(self.manager)
        response = self.client.post(reverse("market:sale_create", args=[self.trip.pk]), {
            "lot": "RICE|A", "weight_kg": "400", "price_per_kg": "30", "buyer": "Mabuhay Wholesale",
            "sale_date": TODAY.isoformat(),
        })
        self.assertRedirects(response, reverse("hauling:detail", args=[self.trip.pk]))
        self.assertEqual(MarketSale.objects.get().value, Decimal("12000.00"))
        self.assertIn("manager | SALE_RECORDED", self.read_audit_log())

    def test_overselling_on_the_page_shows_an_error(self):
        self.login(self.manager)
        response = self.client.post(reverse("market:sale_create", args=[self.trip.pk]), {
            "lot": "CORN|B", "weight_kg": "600", "price_per_kg": "20", "buyer": "Mabuhay Wholesale",
            "sale_date": TODAY.isoformat(),
        })
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "Only 500.00 kg of Corn grade B is left", status_code=400)
        self.assertEqual(MarketSale.objects.count(), 0)

    def test_every_report_page_opens(self):
        self.login(self.manager)
        for slug in REPORT_TYPES:
            with self.subTest(slug=slug):
                self.assertEqual(self.client.get(reverse("market:report", args=[slug])).status_code, 200)
        self.assertEqual(self.client.get(reverse("market:report", args=["nope"])).status_code, 404)
