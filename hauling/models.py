"""
Subsystem 3: Hauling and Delivery.

The cooperative loads members' harvest batches onto a vehicle and hauls them
to a market. A HaulingTrip object enforces its own rules through its methods
(encapsulation): other code asks the trip to add a batch or to be marked as
delivered, and the trip refuses with a HaulingError if a rule would be broken.
"""

from decimal import Decimal

from django.conf import settings
from django.db import models, transaction
from django.utils import timezone

from core.errors import HaulingError
from harvests.models import Harvest

ZERO = Decimal("0")


class Vehicle(models.Model):
    """A truck or van the cooperative uses for hauling."""

    plate_number = models.CharField("Plate number", max_length=10, unique=True)
    description = models.CharField(max_length=60)
    capacity_kg = models.DecimalField("Capacity (kg)", max_digits=8, decimal_places=2)
    is_active = models.BooleanField("Active", default=True)

    class Meta:
        ordering = ["plate_number"]

    def __str__(self):
        return f"{self.plate_number} · {self.description}"


class HaulingTrip(models.Model):
    """One trip that hauls a load of harvest batches to a market."""

    class Status(models.TextChoices):
        PLANNED = "PLANNED", "Planned"
        DELIVERED = "DELIVERED", "Delivered"
        CANCELLED = "CANCELLED", "Cancelled"

    vehicle = models.ForeignKey(Vehicle, on_delete=models.PROTECT, related_name="trips")
    driver_name = models.CharField("Driver", max_length=100)
    destination = models.CharField("Destination market", max_length=120)
    trip_date = models.DateField("Trip date")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PLANNED)

    # Hauling costs in pesos. They can be corrected when the trip is delivered.
    fuel_cost = models.DecimalField("Fuel", max_digits=10, decimal_places=2, default=ZERO)
    driver_fee = models.DecimalField("Driver fee", max_digits=10, decimal_places=2, default=ZERO)
    other_cost = models.DecimalField("Tolls and other fees", max_digits=10, decimal_places=2, default=ZERO)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    delivered_on = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["-trip_date", "-id"]

    def __str__(self):
        return f"{self.code} to {self.destination}"

    # ----- read-only information (properties) -----

    @property
    def code(self):
        """Trip number shown on screen, for example T-0007."""
        return f"T-{self.pk:04d}" if self.pk else "T-new"

    @property
    def is_planned(self):
        return self.status == self.Status.PLANNED

    @property
    def is_delivered(self):
        return self.status == self.Status.DELIVERED

    def loaded_batches(self):
        """The harvest batches on this trip."""
        return [load.harvest for load in self.loads.select_related("harvest__member")]

    def total_load_kg(self):
        return sum((load.harvest.weight_kg for load in self.loads.select_related("harvest")), ZERO)

    def remaining_capacity_kg(self):
        return self.vehicle.capacity_kg - self.total_load_kg()

    def load_percent(self):
        """How full the vehicle is, from 0 to 100."""
        if not self.vehicle.capacity_kg:
            return 0
        return min(100, round(self.total_load_kg() / self.vehicle.capacity_kg * 100))

    def hauling_cost(self):
        return self.fuel_cost + self.driver_fee + self.other_cost

    def buying_cost(self):
        """What the cooperative paid the farmers for everything on this trip."""
        return sum((load.harvest.value for load in self.loads.select_related("harvest")), ZERO)

    # ----- actions that change the trip (each one checks its rules) -----

    def _require_planned(self, action):
        if not self.is_planned:
            raise HaulingError(f"{self.code} is {self.get_status_display().lower()}, so you cannot {action}.")

    @transaction.atomic
    def add_batches(self, harvests):
        """
        Load harvest batches onto this trip. Either all of them are loaded or
        none are. Returns the number of batches loaded.
        """
        self._require_planned("add batches")
        harvests = list(harvests)
        if not harvests:
            raise HaulingError("Select at least one batch to load.")

        new_weight = ZERO
        for harvest in harvests:
            if TripLoad.objects.filter(harvest=harvest).exists():
                raise HaulingError(f"Batch #{harvest.pk} is already on another trip.")
            if harvest.harvest_date > self.trip_date:
                raise HaulingError(
                    f"Batch #{harvest.pk} was harvested on {harvest.harvest_date:%b %d, %Y}, after this trip's date."
                )
            new_weight += harvest.weight_kg

        if new_weight > self.remaining_capacity_kg():
            raise HaulingError(
                f"The selected batches weigh {new_weight:,.2f} kg, but only "
                f"{self.remaining_capacity_kg():,.2f} kg of space is left on {self.vehicle.plate_number}."
            )

        TripLoad.objects.bulk_create([TripLoad(trip=self, harvest=harvest) for harvest in harvests])
        return len(harvests)

    def remove_batch(self, harvest):
        """Take one batch off the trip so it can be loaded on another trip."""
        self._require_planned("remove batches")
        deleted, _ = TripLoad.objects.filter(trip=self, harvest=harvest).delete()
        if not deleted:
            raise HaulingError(f"Batch #{harvest.pk} is not on {self.code}.")

    def mark_delivered(self, fuel_cost, driver_fee, other_cost, today=None):
        """Record that the load reached the market, with the final hauling costs."""
        today = today or timezone.localdate()
        self._require_planned("mark it as delivered")
        if not self.loads.exists():
            raise HaulingError("A trip with no batches cannot be delivered.")
        if self.trip_date > today:
            raise HaulingError("A trip cannot be delivered before its trip date.")
        for amount in (fuel_cost, driver_fee, other_cost):
            if amount < 0:
                raise HaulingError("Costs cannot be negative.")
        self.fuel_cost, self.driver_fee, self.other_cost = fuel_cost, driver_fee, other_cost
        self.status = self.Status.DELIVERED
        self.delivered_on = today
        self.save()

    @transaction.atomic
    def cancel(self):
        """Cancel a planned trip. Its batches are released for other trips."""
        self._require_planned("cancel it")
        released = self.loads.count()
        self.loads.all().delete()
        self.status = self.Status.CANCELLED
        self.save(update_fields=["status"])
        return released


class TripLoad(models.Model):
    """Links one harvest batch to the trip that carries it."""

    trip = models.ForeignKey(HaulingTrip, on_delete=models.CASCADE, related_name="loads")
    # OneToOneField: the database itself makes sure a batch is on at most one trip.
    harvest = models.OneToOneField(Harvest, on_delete=models.PROTECT, related_name="trip_load")
    loaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["harvest__crop", "harvest__grade", "harvest_id"]

    def __str__(self):
        return f"{self.trip.code} · batch #{self.harvest_id}"
