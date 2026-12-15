from decimal import Decimal

from django import forms

from core.forms import StyledFormMixin

from .models import HaulingTrip, Vehicle

MAX_CAPACITY_KG = Decimal("20000")
MONEY_WIDGET = {"step": "0.01", "min": "0", "placeholder": "0.00"}


class VehicleForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Vehicle
        fields = ("plate_number", "description", "capacity_kg")
        widgets = {
            "plate_number": forms.TextInput(attrs={"placeholder": "LAB 1234"}),
            "description": forms.TextInput(attrs={"placeholder": "Isuzu Elf truck"}),
            "capacity_kg": forms.NumberInput(attrs={"step": "0.01", "min": "1"}),
        }
        error_messages = {"plate_number": {"unique": "A vehicle with this plate number is already registered."}}

    def clean_plate_number(self):
        return " ".join(self.cleaned_data["plate_number"].upper().split())

    def clean_capacity_kg(self):
        capacity = self.cleaned_data["capacity_kg"]
        if capacity <= 0:
            raise forms.ValidationError("Capacity must be greater than 0 kg.")
        if capacity > MAX_CAPACITY_KG:
            raise forms.ValidationError("Capacity cannot be more than 20,000 kg.")
        return capacity


class TripForm(StyledFormMixin, forms.ModelForm):
    """Plan a trip, or change a trip that is still planned."""

    class Meta:
        model = HaulingTrip
        fields = ("vehicle", "driver_name", "destination", "trip_date", "fuel_cost", "driver_fee", "other_cost")
        widgets = {
            "driver_name": forms.TextInput(attrs={"placeholder": "Jose Ramos"}),
            "destination": forms.TextInput(attrs={"placeholder": "Bankerohan Public Market"}),
            "trip_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "fuel_cost": forms.NumberInput(attrs=MONEY_WIDGET),
            "driver_fee": forms.NumberInput(attrs=MONEY_WIDGET),
            "other_cost": forms.NumberInput(attrs=MONEY_WIDGET),
        }
        help_texts = {"fuel_cost": "Estimates are fine; you confirm the final costs when the trip is delivered."}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["vehicle"].queryset = Vehicle.objects.filter(is_active=True)
        self.fields["vehicle"].empty_label = "Select a vehicle"

    def clean(self):
        cleaned = super().clean()
        for name in ("fuel_cost", "driver_fee", "other_cost"):
            if cleaned.get(name) is not None and cleaned[name] < 0:
                self.add_error(name, "Costs cannot be negative.")
        vehicle = cleaned.get("vehicle")
        if self.instance.pk and vehicle and vehicle.capacity_kg < self.instance.total_load_kg():
            self.add_error(
                "vehicle",
                f"This trip already carries {self.instance.total_load_kg():,.2f} kg, "
                f"more than {vehicle.plate_number} can hold.",
            )
        if self.instance.pk and cleaned.get("trip_date"):
            latest = max((h.harvest_date for h in self.instance.loaded_batches()), default=None)
            if latest and cleaned["trip_date"] < latest:
                self.add_error("trip_date", f"A loaded batch was harvested on {latest:%b %d, %Y}; the trip cannot be earlier.")
        return cleaned


class DeliverForm(StyledFormMixin, forms.Form):
    """Final hauling costs, confirmed when the trip is marked delivered."""

    fuel_cost = forms.DecimalField(label="Fuel", min_value=Decimal("0"), max_digits=10, decimal_places=2,
                                   widget=forms.NumberInput(attrs=MONEY_WIDGET))
    driver_fee = forms.DecimalField(label="Driver fee", min_value=Decimal("0"), max_digits=10, decimal_places=2,
                                    widget=forms.NumberInput(attrs=MONEY_WIDGET))
    other_cost = forms.DecimalField(label="Tolls and other fees", min_value=Decimal("0"), max_digits=10, decimal_places=2,
                                    widget=forms.NumberInput(attrs=MONEY_WIDGET))
