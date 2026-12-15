from datetime import date, timedelta
from decimal import Decimal

from django.urls import reverse
from django.utils import timezone

from core.errors import AniLinkError, HaulingError
from core.testing import AniLinkTestCase
from harvests.models import Harvest

from .models import HaulingTrip, TripLoad, Vehicle

TODAY = timezone.localdate()


class HaulingTestCase(AniLinkTestCase):
    """Adds a 1,000 kg van and three batches (400, 500, and 600 kg) to every test."""

    def setUp(self):
        super().setUp()
        self.van = Vehicle.objects.create(plate_number="MDV 6052", description="Van", capacity_kg=Decimal("1000"))
        self.batch_400 = self.make_harvest("400", "RICE", "A", "25.00")
        self.batch_500 = self.make_harvest("500", "CORN", "B", "15.50")
        self.batch_600 = self.make_harvest("600", "RICE", "B", "22.00")

    def make_harvest(self, weight, crop, grade, price, day=None):
        weight, price = Decimal(weight), Decimal(price)
        return Harvest.objects.create(
            member=self.member, crop=crop, grade=grade, weight_kg=weight, price_per_kg=price,
            value=(weight * price).quantize(Decimal("0.01")), harvest_date=day or TODAY - timedelta(days=3),
        )

    def make_trip(self, day=None, vehicle=None):
        return HaulingTrip.objects.create(
            vehicle=vehicle or self.van, driver_name="Jose Ramos", destination="Agdao Public Market",
            trip_date=day or TODAY, fuel_cost=Decimal("1500"), driver_fee=Decimal("800"), other_cost=Decimal("200"),
        )


class TripRuleTests(HaulingTestCase):
    def test_load_batches_up_to_capacity(self):
        trip = self.make_trip()
        self.assertEqual(trip.add_batches([self.batch_400, self.batch_500]), 2)
        self.assertEqual(trip.total_load_kg(), Decimal("900"))
        self.assertEqual(trip.remaining_capacity_kg(), Decimal("100"))
        self.assertEqual(trip.buying_cost(), Decimal("17750.00"))      # 400 x 25 + 500 x 15.50

    def test_exactly_full_is_allowed(self):
        trip = self.make_trip()
        exact = self.make_harvest("1000", "CORN", "A", "18.00")
        trip.add_batches([exact])
        self.assertEqual(trip.remaining_capacity_kg(), Decimal("0"))

    def test_overloading_is_refused_and_nothing_is_loaded(self):
        trip = self.make_trip()
        with self.assertRaisesMessage(HaulingError, "only 1,000.00 kg of space is left"):
            trip.add_batches([self.batch_400, self.batch_600, self.batch_500])
        self.assertEqual(trip.loads.count(), 0)

    def test_a_batch_cannot_be_on_two_trips(self):
        first, second = self.make_trip(), self.make_trip()
        first.add_batches([self.batch_400])
        with self.assertRaisesMessage(HaulingError, "already on another trip"):
            second.add_batches([self.batch_400])

    def test_batch_harvested_after_the_trip_date_is_refused(self):
        trip = self.make_trip(day=TODAY - timedelta(days=10))
        with self.assertRaisesMessage(HaulingError, "after this trip's date"):
            trip.add_batches([self.batch_400])

    def test_deliver_records_final_costs(self):
        trip = self.make_trip()
        trip.add_batches([self.batch_400])
        trip.mark_delivered(Decimal("2000"), Decimal("900"), Decimal("100"))
        trip.refresh_from_db()
        self.assertTrue(trip.is_delivered)
        self.assertEqual(trip.hauling_cost(), Decimal("3000"))

    def test_rules_for_delivering(self):
        empty = self.make_trip()
        with self.assertRaisesMessage(HaulingError, "no batches"):
            empty.mark_delivered(Decimal("0"), Decimal("0"), Decimal("0"))
        future = self.make_trip(day=TODAY + timedelta(days=2))
        future.add_batches([self.batch_400])
        with self.assertRaisesMessage(HaulingError, "before its trip date"):
            future.mark_delivered(Decimal("0"), Decimal("0"), Decimal("0"))
        with self.assertRaisesMessage(HaulingError, "cannot be negative"):
            loaded = self.make_trip()
            loaded.add_batches([self.batch_500])
            loaded.mark_delivered(Decimal("-1"), Decimal("0"), Decimal("0"))

    def test_delivered_trip_cannot_change(self):
        trip = self.make_trip()
        trip.add_batches([self.batch_400])
        trip.mark_delivered(Decimal("0"), Decimal("0"), Decimal("0"))
        with self.assertRaisesMessage(HaulingError, "is delivered"):
            trip.add_batches([self.batch_500])
        with self.assertRaises(HaulingError):
            trip.remove_batch(self.batch_400)
        with self.assertRaises(HaulingError):
            trip.cancel()

    def test_cancel_releases_batches(self):
        trip = self.make_trip()
        trip.add_batches([self.batch_400, self.batch_500])
        self.assertEqual(trip.cancel(), 2)
        self.assertEqual(TripLoad.objects.count(), 0)
        self.make_trip().add_batches([self.batch_400])     # now free again

    def test_hauling_error_is_an_anilink_error(self):
        """Inheritance: views can catch every expected problem with AniLinkError."""
        self.assertTrue(issubclass(HaulingError, AniLinkError))


class TripPageTests(HaulingTestCase):
    def test_encoder_plans_and_loads_a_trip(self):
        self.login(self.encoder)
        response = self.client.post(reverse("hauling:create"), {
            "vehicle": self.van.pk, "driver_name": "Jose Ramos", "destination": "Agdao Public Market",
            "trip_date": TODAY.isoformat(), "fuel_cost": "1500", "driver_fee": "800", "other_cost": "0",
        })
        trip = HaulingTrip.objects.get()
        self.assertRedirects(response, reverse("hauling:detail", args=[trip.pk]))
        self.client.post(reverse("hauling:load", args=[trip.pk]), {"batches": [self.batch_400.pk, self.batch_500.pk]})
        self.assertEqual(trip.loads.count(), 2)
        log = self.read_audit_log()
        self.assertIn("encoder | TRIP_CREATED", log)
        self.assertIn("encoder | TRIP_LOADED", log)

    def test_negative_cost_is_rejected_on_the_form(self):
        self.login(self.manager)
        response = self.client.post(reverse("hauling:create"), {
            "vehicle": self.van.pk, "driver_name": "Jose Ramos", "destination": "Agdao Public Market",
            "trip_date": TODAY.isoformat(), "fuel_cost": "-5", "driver_fee": "0", "other_cost": "0",
        })
        self.assertContains(response, "Costs cannot be negative.")
        self.assertEqual(HaulingTrip.objects.count(), 0)

    def test_overload_through_the_page_shows_a_message(self):
        self.login(self.encoder)
        trip = self.make_trip()
        response = self.client.post(reverse("hauling:load", args=[trip.pk]),
                                    {"batches": [self.batch_400.pk, self.batch_500.pk, self.batch_600.pk]}, follow=True)
        self.assertContains(response, "only 1,000.00 kg of space is left")
        self.assertEqual(trip.loads.count(), 0)

    def test_encoder_cannot_deliver_or_cancel(self):
        self.login(self.encoder)
        trip = self.make_trip()
        trip.add_batches([self.batch_400])
        self.assertEqual(self.client.post(reverse("hauling:deliver", args=[trip.pk]),
                                          {"fuel_cost": "0", "driver_fee": "0", "other_cost": "0"}).status_code, 403)
        self.assertEqual(self.client.post(reverse("hauling:cancel", args=[trip.pk])).status_code, 403)

    def test_loaded_batch_cannot_be_deleted(self):
        trip = self.make_trip()
        trip.add_batches([self.batch_400])
        self.login(self.manager)
        response = self.client.post(reverse("harvests:delete", args=[self.batch_400.pk]), follow=True)
        self.assertContains(response, "is on hauling trip")
        self.assertTrue(Harvest.objects.filter(pk=self.batch_400.pk).exists())

    def test_duplicate_plate_number_is_rejected(self):
        self.login(self.manager)
        response = self.client.post(reverse("hauling:vehicles"),
                                    {"plate_number": "mdv 6052", "description": "Another", "capacity_kg": "900"})
        self.assertContains(response, "already registered")
