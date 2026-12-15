from decimal import Decimal

from django import forms
from django.utils import timezone

from core.forms import StyledFormMixin
from harvests.constants import CROP_LABELS


class SaleForm(StyledFormMixin, forms.Form):
    """Record part of a delivered trip's load as sold at the market."""

    lot = forms.ChoiceField(label="Crop and grade")
    weight_kg = forms.DecimalField(label="Weight sold (kg)", max_digits=8, decimal_places=2,
                                   widget=forms.NumberInput(attrs={"step": "0.01", "min": "0.01", "placeholder": "0.00"}))
    price_per_kg = forms.DecimalField(label="Selling price per kg", max_digits=8, decimal_places=2,
                                      widget=forms.NumberInput(attrs={"step": "0.01", "min": "0.01", "placeholder": "0.00"}))
    buyer = forms.CharField(max_length=120, widget=forms.TextInput(attrs={"placeholder": "Wholesaler or stall name"}))
    sale_date = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"))

    def __init__(self, *args, available=None, **kwargs):
        """available is the {(crop, grade): kg left} dictionary from TripFinancials."""
        super().__init__(*args, **kwargs)
        self.fields["lot"].choices = [("", "Select crop and grade")] + [
            (f"{crop}|{grade}", f"{CROP_LABELS[crop]} · grade {grade} — {left:,.2f} kg left")
            for (crop, grade), left in sorted((available or {}).items())
        ]
        self.fields["sale_date"].widget.attrs["max"] = timezone.localdate().isoformat()

    def crop_and_grade(self):
        """Split the chosen 'RICE|A' value into the tuple ('RICE', 'A')."""
        crop, grade = self.cleaned_data["lot"].split("|")
        return crop, grade
