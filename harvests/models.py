from django.conf import settings
from django.db import models

from members.models import Member

from .constants import CROP_LABELS, CROPS, GRADE_CHOICES, SOURCE_FORM, SOURCES


class Harvest(models.Model):
    """One harvest batch delivered by a member (Subsystem 2)."""

    member = models.ForeignKey(Member, on_delete=models.PROTECT, related_name="harvests")
    crop = models.CharField(max_length=20, choices=CROPS)
    grade = models.CharField(max_length=1, choices=GRADE_CHOICES)
    weight_kg = models.DecimalField("Weight (kg)", max_digits=8, decimal_places=2)

    # The price is copied from the price list when the batch is recorded,
    # so later price changes do not change old records.
    price_per_kg = models.DecimalField("Price per kg", max_digits=8, decimal_places=2)
    value = models.DecimalField(max_digits=12, decimal_places=2)

    harvest_date = models.DateField()
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="recorded_harvests",
    )
    source = models.CharField(max_length=4, choices=SOURCES, default=SOURCE_FORM)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-harvest_date", "-id"]

    def __str__(self):
        return f"#{self.pk} {self.member.member_id} {self.crop} {self.grade} {self.weight_kg} kg"

    @property
    def crop_label(self):
        return CROP_LABELS.get(self.crop, self.crop)
