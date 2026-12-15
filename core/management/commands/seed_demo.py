"""
Fill the database with demo data for a classroom demonstration.

    python manage.py seed_demo           # add demo data (keeps existing data)
    python manage.py seed_demo --reset   # delete members and harvests first

All names below are made up. The prices are illustrative, not market data.
"""

import random
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.auth.models import Group, User
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from accounts.roles import ENCODER, FARMER, MANAGER
from harvests.constants import GRADES
from harvests.models import Harvest
from core.errors import PriceListError
from harvests.pricing import PriceList
from harvests.services import compute_value
from hauling.models import HaulingTrip, TripLoad, Vehicle
from market.models import MarketSale
from market.services import record_sale
from members.models import Member

DEMO_PASSWORD = "harvest-demo-2026"

# Illustrative buying prices in pesos per kg: {crop: {grade: price}}
DEFAULT_PRICES = {
    "RICE": {"A": Decimal("25.00"), "B": Decimal("22.00"), "C": Decimal("18.00")},
    "CORN": {"A": Decimal("18.00"), "B": Decimal("15.50"), "C": Decimal("13.00")},
    "EGGPLANT": {"A": Decimal("45.00"), "B": Decimal("38.00"), "C": Decimal("30.00")},
    "TOMATO": {"A": Decimal("40.00"), "B": Decimal("32.00"), "C": Decimal("25.00")},
    "ONION": {"A": Decimal("90.00"), "B": Decimal("75.00"), "C": Decimal("60.00")},
}

# (member ID, full name, barangay, contact number, farm area in hectares)
DEMO_MEMBERS = (
    ("M-0001", "Rosalinda Dumaguing", "San Isidro", "09171234501", "1.50"),
    ("M-0002", "Ernesto Lacsamana", "Poblacion", "09181234502", "2.75"),
    ("M-0003", "Teresita Manalastas", "Bagong Silang", "09191234503", "0.80"),
    ("M-0004", "Ramil Ocampo", "San Isidro", "09201234504", "3.20"),
    ("M-0005", "Marites Villaflor", "Santa Cruz", "09211234505", "1.10"),
    ("M-0006", "Danilo Pangilinan", "Poblacion", "09221234506", "4.00"),
    ("M-0007", "Liza Macaraeg", "Bagong Silang", "09231234507", "0.95"),
    ("M-0008", "Gregorio Salonga", "Santa Cruz", "09241234508", "2.10"),
)

# Demo vehicles (plate, description, capacity in kg), drivers, markets, and buyers. All fictional.
DEMO_VEHICLES = (
    ("KAB 2741", "Isuzu Elf truck", "3500"),
    ("MDV 6052", "Mitsubishi L300 van", "1500"),
)
DEMO_DRIVERS = ("Jose Ramos", "Arnel Bautista", "Rodel Cabahug")
DEMO_MARKETS = ("Bankerohan Public Market", "Agdao Public Market", "Toril Public Market")
DEMO_BUYERS = ("Tindahan ni Aling Nena", "Sunrise Produce Trading", "Mabuhay Wholesale", "Lim Grains Supply", "Ka Ben's Stall")

# Typical batch sizes in kg for each crop: (smallest, largest)
BATCH_SIZES = {
    "RICE": (300, 1800),
    "CORN": (250, 1500),
    "EGGPLANT": (40, 260),
    "TOMATO": (40, 220),
    "ONION": (60, 400),
}


class Command(BaseCommand):
    help = "Create demo accounts, members, a price list, and harvest records."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Delete existing members and harvests first.")

    @transaction.atomic
    def handle(self, *args, **options):
        if options["reset"]:
            MarketSale.objects.all().delete()
            TripLoad.objects.all().delete()
            HaulingTrip.objects.all().delete()
            Vehicle.objects.all().delete()
            Harvest.objects.all().delete()
            Member.objects.all().delete()
            User.objects.filter(username__in=("manager", "encoder", "farmer")).delete()
            self.stdout.write("Removed existing demo data.")

        prices = self._ensure_prices()
        members = self._create_members()
        manager, encoder = self._create_accounts(members[0])
        created = self._create_harvests(members, prices, (manager, encoder))
        trips = self._create_trips(prices, manager, encoder)

        self.stdout.write(self.style.SUCCESS(
            f"Demo data ready: {len(members)} members, {created} new harvest records, {trips} new hauling trips."
        ))
        self.stdout.write(f"Sign in as manager, encoder, or farmer with the password: {DEMO_PASSWORD}")

    def _ensure_prices(self):
        try:
            return PriceList.load()
        except PriceListError:
            PriceList(DEFAULT_PRICES).save()
            self.stdout.write(f"Created {settings.PRICE_FILE.name} with illustrative prices.")
            return PriceList.load()

    def _create_members(self):
        today = timezone.localdate()
        members = []
        for index, (member_id, name, barangay, contact, area) in enumerate(DEMO_MEMBERS):
            member, _ = Member.objects.get_or_create(
                member_id=member_id,
                defaults={
                    "full_name": name,
                    "barangay": barangay,
                    "contact_number": contact,
                    "farm_area_ha": Decimal(area),
                    "joined_on": today - timedelta(days=400 - index * 20),
                },
            )
            members.append(member)
        # One deactivated member, to show that rule in the demo.
        Member.objects.filter(member_id="M-0008").update(is_active=False)
        return members

    def _create_user(self, username, full_name, role):
        user, created = User.objects.get_or_create(username=username, defaults={"first_name": full_name})
        if created:
            user.set_password(DEMO_PASSWORD)
            user.save()
        user.groups.set([Group.objects.get(name=role)])
        return user

    def _create_accounts(self, farmer_member):
        manager = self._create_user("manager", "Carmela Reyes", MANAGER)
        encoder = self._create_user("encoder", "Paolo Mendoza", ENCODER)
        farmer = self._create_user("farmer", farmer_member.full_name, FARMER)
        if farmer_member.user_id != farmer.id:
            farmer_member.user = farmer
            farmer_member.save(update_fields=["user"])
        return manager, encoder

    def _create_harvests(self, members, prices, recorders):
        if Harvest.objects.exists():
            return 0
        rng = random.Random(26)            # fixed seed: the same demo data every time
        today = timezone.localdate()
        active_members = [m for m in members if m.member_id != "M-0008"]
        records = []
        for _ in range(72):
            member = rng.choice(members if rng.random() < 0.08 else active_members)
            crop = rng.choice(tuple(BATCH_SIZES))
            grade = rng.choices(GRADES, weights=(5, 3, 2))[0]
            low, high = BATCH_SIZES[crop]
            weight = Decimal(rng.randint(low * 4, high * 4)) / 4          # quarter-kg steps
            price = prices.price_for(crop, grade)
            records.append(Harvest(
                member=member, crop=crop, grade=grade, weight_kg=weight,
                price_per_kg=price, value=compute_value(weight, price),
                harvest_date=today - timedelta(days=rng.randint(0, 175)),
                recorded_by=rng.choice(recorders),
            ))
        Harvest.objects.bulk_create(records)
        return len(records)

    def _create_trips(self, prices, manager, encoder):
        """Group older batches into delivered trips with market sales, plus one planned and one cancelled trip."""
        if HaulingTrip.objects.exists():
            return 0
        rng = random.Random(9)
        today = timezone.localdate()
        trucks = [Vehicle.objects.create(plate_number=plate, description=text, capacity_kg=Decimal(capacity))
                  for plate, text, capacity in DEMO_VEHICLES]
        Vehicle.objects.create(plate_number="LGT 1890", description="Hino 300 truck (under repair)",
                               capacity_kg=Decimal("4000"), is_active=False)

        def plan(trip_date, user):
            return HaulingTrip.objects.create(
                vehicle=rng.choice(trucks), driver_name=rng.choice(DEMO_DRIVERS),
                destination=rng.choice(DEMO_MARKETS), trip_date=trip_date, created_by=user,
                fuel_cost=Decimal(rng.randint(15, 32) * 100), driver_fee=Decimal(rng.choice((800, 1000, 1200))),
                other_cost=Decimal(rng.randint(3, 10) * 50),
            )

        def fill(trip):
            """Load the oldest free batches until the vehicle is nearly full."""
            space = trip.vehicle.capacity_kg
            chosen = []
            free = Harvest.objects.filter(trip_load__isnull=True, harvest_date__lte=trip.trip_date).order_by("harvest_date", "id")
            for harvest in free:
                if harvest.weight_kg <= space:
                    chosen.append(harvest)
                    space -= harvest.weight_kg
            if chosen:
                trip.add_batches(chosen)
            return chosen

        count = 0
        trip_date = Harvest.objects.order_by("harvest_date").first().harvest_date + timedelta(days=6)
        while trip_date <= today - timedelta(days=12):
            trip = plan(trip_date, rng.choice((manager, encoder)))
            if not fill(trip):
                trip.delete()
            else:
                count += 1
                trip.mark_delivered(trip.fuel_cost, trip.driver_fee, trip.other_cost, today=today)
                self._sell(trip, prices, rng, today)
            trip_date += timedelta(days=rng.randint(9, 14))

        # One cancelled trip (its batches are released) and one planned trip being loaded.
        cancelled = plan(today - timedelta(days=5), manager)
        fill(cancelled)
        cancelled.cancel()
        planned = plan(today, encoder)
        free = list(Harvest.objects.filter(trip_load__isnull=True, harvest_date__lte=today).order_by("harvest_date")[:3])
        if free:
            planned.add_batches(free)
        return count + 2

    def _sell(self, trip, prices, rng, today):
        """Sell most of each crop and grade at a markup over the buying price."""
        for lot in trip_lots(trip):
            sell_kg = (lot["loaded_kg"] * Decimal(rng.randint(88, 100)) / 100).quantize(Decimal("0.01"))
            price = (prices.price_for(lot["crop"], lot["grade"]) * Decimal(rng.randint(108, 140)) / 100).quantize(Decimal("0.01"))
            buyers = rng.sample(DEMO_BUYERS, 2)
            first = (sell_kg * Decimal(rng.randint(40, 70)) / 100).quantize(Decimal("0.01"))
            sale_date = min(trip.trip_date + timedelta(days=rng.randint(0, 1)), today)
            for buyer, weight in ((buyers[0], first), (buyers[1], sell_kg - first)):
                if weight > 0:
                    record_sale(trip, lot["crop"], lot["grade"], weight, price, buyer, sale_date, today=today)


def trip_lots(trip):
    from market.finance import TripFinancials

    return TripFinancials(trip).lots()
