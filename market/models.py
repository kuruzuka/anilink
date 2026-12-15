"""Subsystem 4: Market and Income Reports – what each trip's load sold for."""

from django.conf import settings
from django.db import models

from harvests.constants import CROP_LABELS, CROPS, GRADE_CHOICES
from hauling.models import HaulingTrip


class MarketSale(models.Model):
    """Part of a delivered trip's load sold to one buyer at the market."""

    trip = models.ForeignKey(HaulingTrip, on_delete=models.CASCADE, related_name="sales")
    crop = models.CharField(max_length=20, choices=CROPS)
    grade = models.CharField(max_length=1, choices=GRADE_CHOICES)
    weight_kg = models.DecimalField("Weight sold (kg)", max_digits=8, decimal_places=2)
    price_per_kg = models.DecimalField("Selling price per kg", max_digits=8, decimal_places=2)
    value = models.DecimalField(max_digits=12, decimal_places=2)
    buyer = models.CharField(max_length=120)
    sale_date = models.DateField("Sale date")
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-sale_date", "-id"]

    def __str__(self):
        return f"Sale #{self.pk} {self.trip.code} {self.crop} {self.grade} {self.weight_kg} kg"

    @property
    def crop_label(self):
        return CROP_LABELS.get(self.crop, self.crop)
