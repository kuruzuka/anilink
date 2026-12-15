from decimal import Decimal
from pathlib import Path

from django import forms
from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from core.errors import PriceListError
from core.forms import StyledFormMixin
from members.models import Member

from .constants import CROPS, GRADE_CHOICES, GRADES, MAX_PRICE_PER_KG
from .models import Harvest
from .services import compute_value, validate_harvest_values


class HarvestForm(StyledFormMixin, forms.ModelForm):
    """Record or correct one harvest batch."""

    class Meta:
        model = Harvest
        fields = ("member", "crop", "grade", "weight_kg", "harvest_date")
        widgets = {
            "weight_kg": forms.NumberInput(attrs={"step": "0.01", "min": "0.01", "max": "5000", "placeholder": "0.00"}),
            "harvest_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        }

    def __init__(self, *args, prices=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.prices = prices  # None when the price list could not be loaded
        self.fields["harvest_date"].widget.attrs["max"] = timezone.localdate().isoformat()

        # Only active members can deliver. When editing, keep the current member in the list.
        members = Member.objects.filter(is_active=True)
        if self.instance.pk:
            members = Member.objects.filter(Q(is_active=True) | Q(pk=self.instance.member_id))
        self.fields["member"].queryset = members
        self.fields["member"].empty_label = "Select a member"

        # Alpine.js bindings for the live value preview in the browser.
        self.fields["crop"].widget.attrs["x-model"] = "crop"
        self.fields["grade"].widget.attrs["x-model"] = "grade"
        self.fields["weight_kg"].widget.attrs["x-model"] = "weight"
        self.fields["crop"].choices = [("", "Select a crop")] + list(CROPS)
        self.fields["grade"].choices = [("", "Select a grade")] + list(GRADE_CHOICES)

    def initial_for_js(self):
        """Current field values, so the browser preview starts from them."""
        data = {
            "crop": self["crop"].value() or "",
            "grade": self["grade"].value() or "",
            "weight": str(self["weight_kg"].value() or ""),
        }
        if self.instance.pk:
            data["original_crop"] = self.instance.crop
            data["original_grade"] = self.instance.grade
            data["original_price"] = float(self.instance.price_per_kg)
        return data

    def clean(self):
        cleaned = super().clean()
        member = cleaned.get("member")
        editing_same_member = bool(self.instance.pk) and member is not None and member.pk == self.instance.member_id

        problems = validate_harvest_values(
            member,
            cleaned.get("crop"),
            cleaned.get("grade"),
            cleaned.get("weight_kg"),
            cleaned.get("harvest_date"),
            allow_inactive=editing_same_member,
        )
        for field, message in problems:
            if field not in self.errors:          # do not repeat Django's own message
                self.add_error(field, message)

        if not self.errors:
            self.price_for_batch = self._choose_price(cleaned)
        return cleaned

    def _choose_price(self, cleaned):
        """Keep the original price when crop and grade are unchanged; otherwise use the current list."""
        if self.instance.pk and cleaned["crop"] == self.instance.crop and cleaned["grade"] == self.instance.grade:
            return self.instance.price_per_kg
        if self.prices is None:
            self.add_error(None, "The price list could not be loaded, so this batch cannot be valued.")
            return None
        try:
            return self.prices.price_for(cleaned["crop"], cleaned["grade"])
        except PriceListError as error:
            self.add_error(None, str(error))
            return None

    def save(self, commit=True, user=None):
        harvest = super().save(commit=False)
        harvest.price_per_kg = self.price_for_batch
        harvest.value = compute_value(harvest.weight_kg, harvest.price_per_kg)
        if user is not None and not harvest.recorded_by_id:
            harvest.recorded_by = user
        if commit:
            harvest.save()
        return harvest


class ImportForm(StyledFormMixin, forms.Form):
    file = forms.FileField(
        label="CSV file",
        widget=forms.ClearableFileInput(attrs={"accept": ".csv,text/csv"}),
    )

    def clean_file(self):
        uploaded = self.cleaned_data["file"]
        if Path(uploaded.name).suffix.lower() != ".csv":
            raise forms.ValidationError("Choose a file that ends in .csv.")
        if uploaded.size > settings.MAX_IMPORT_SIZE_BYTES:
            raise forms.ValidationError("The file is larger than 1 MB. Split it into smaller files.")
        return uploaded


class PriceListForm(StyledFormMixin, forms.Form):
    """One price field for every crop and grade, named like 'RICE_A'."""

    def __init__(self, *args, prices=None, **kwargs):
        super().__init__(*args, **kwargs)
        prices = prices or {}
        for code, label in CROPS:
            for grade in GRADES:
                self.fields[f"{code}_{grade}"] = forms.DecimalField(
                    label=f"{label} grade {grade}",
                    min_value=Decimal("0.01"),
                    max_value=MAX_PRICE_PER_KG,
                    decimal_places=2,
                    max_digits=7,
                    initial=prices.get(code, {}).get(grade),
                    widget=forms.NumberInput(attrs={"step": "0.01", "min": "0.01", "class": "input pl-7 tabular-nums"}),
                )

    def rows(self):
        """Group the fields into one row per crop, for the template table."""
        return [
            {"label": label, "fields": [self[f"{code}_{grade}"] for grade in GRADES]}
            for code, label in CROPS
        ]

    def to_prices(self):
        """Return the cleaned values as {crop: {grade: price}}."""
        return {
            code: {grade: self.cleaned_data[f"{code}_{grade}"] for grade in GRADES}
            for code, label in CROPS
        }
