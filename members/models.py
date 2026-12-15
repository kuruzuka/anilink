from django.conf import settings
from django.db import models
from django.utils import timezone


class Member(models.Model):
    """A farmer who is a member of the cooperative (Subsystem 1)."""

    member_id = models.CharField("Member ID", max_length=10, unique=True)
    full_name = models.CharField("Full name", max_length=150)
    barangay = models.CharField(max_length=100)
    contact_number = models.CharField("Contact number", max_length=11)
    farm_area_ha = models.DecimalField("Farm area (ha)", max_digits=6, decimal_places=2)
    is_active = models.BooleanField("Active", default=True)
    joined_on = models.DateField(default=timezone.localdate)

    # A farmer member may have a login account to see their own records.
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="member",
    )

    class Meta:
        ordering = ["member_id"]

    def __str__(self):
        return f"{self.member_id} · {self.full_name}"

    @property
    def initials(self):
        parts = self.full_name.split()
        return "".join(part[0] for part in parts[:2]).upper()
