from django import forms

from core.forms import StyledFormMixin

from .models import Member
from .services import normalize_contact, validate_member_values


class MemberForm(StyledFormMixin, forms.ModelForm):
    # Accept up to 15 characters so "0917-123 4567" can be typed; spaces and
    # dashes are removed in clean_contact_number before the 11-digit check.
    contact_number = forms.CharField(
        label="Contact number",
        max_length=15,
        widget=forms.TextInput(attrs={"placeholder": "09171234567", "inputmode": "numeric"}),
    )

    class Meta:
        model = Member
        fields = ("member_id", "full_name", "barangay", "contact_number", "farm_area_ha")
        widgets = {
            "member_id": forms.TextInput(attrs={"placeholder": "M-0001"}),
            "full_name": forms.TextInput(attrs={"placeholder": "Juana Dela Cruz"}),
            "barangay": forms.TextInput(attrs={"placeholder": "San Isidro"}),
            "contact_number": forms.TextInput(attrs={"placeholder": "09171234567", "inputmode": "numeric"}),
            "farm_area_ha": forms.NumberInput(attrs={"step": "0.01", "min": "0.01"}),
        }
        error_messages = {
            "member_id": {"unique": "This member ID is already used by another member."},
        }

    def clean_member_id(self):
        return self.cleaned_data["member_id"].strip().upper()

    def clean_contact_number(self):
        return normalize_contact(self.cleaned_data["contact_number"])

    def clean(self):
        cleaned = super().clean()
        # Only run the shared checks when Django could read every field.
        fields = ("member_id", "full_name", "barangay", "contact_number", "farm_area_ha")
        if all(name in cleaned for name in fields):
            for field, message in validate_member_values(*(cleaned[name] for name in fields)):
                self.add_error(field, message)
        return cleaned
