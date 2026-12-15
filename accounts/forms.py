from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.contrib.auth.models import Group, User

from core.forms import StyledFormMixin
from members.models import Member

from .roles import FARMER, ROLE_LABELS, ROLES


class LoginForm(StyledFormMixin, AuthenticationForm):
    error_messages = {
        "invalid_login": "Incorrect username or password. Please try again.",
        "inactive": "This account has been deactivated. Contact the cooperative manager.",
    }


class UserCreateForm(StyledFormMixin, UserCreationForm):
    """Create a login account and give it exactly one role."""

    first_name = forms.CharField(label="Full name", max_length=150)
    role = forms.ChoiceField(choices=[(role, ROLE_LABELS[role]) for role in ROLES])
    member = forms.ModelChoiceField(
        queryset=Member.objects.none(),
        required=False,
        label="Linked member (farmers only)",
        empty_label="Not linked",
    )

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "first_name")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Only members who do not have an account yet can be linked.
        self.fields["member"].queryset = Member.objects.filter(user__isnull=True, is_active=True)

    def clean(self):
        cleaned = super().clean()
        role = cleaned.get("role")
        member = cleaned.get("member")
        if role == FARMER and member is None:
            self.add_error("member", "A farmer account must be linked to a member record.")
        if role != FARMER and member is not None:
            self.add_error("member", "Only farmer accounts can be linked to a member record.")
        return cleaned

    def save(self, commit=True):
        user = super().save(commit=True)
        user.groups.set([Group.objects.get(name=self.cleaned_data["role"])])
        member = self.cleaned_data.get("member")
        if member is not None:
            member.user = user
            member.save(update_fields=["user"])
        return user
