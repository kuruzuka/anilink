"""Recording market sales (Subsystem 4)."""

from decimal import Decimal

from django.utils import timezone

from core.errors import SaleError
from harvests.constants import CROP_LABELS, MAX_PRICE_PER_KG
from harvests.services import compute_value

from .finance import TripFinancials
from .models import MarketSale


def record_sale(trip, crop, grade, weight_kg, price_per_kg, buyer, sale_date, user=None, today=None):
    """
    Check one sale against the trip's load and save it.

    Rules: the trip must be delivered; the crop and grade must be on the trip;
    the weight cannot be more than what is left unsold; the sale date must be
    between the trip date and today. Raises SaleError if a rule is broken.
    """
    today = today or timezone.localdate()
    if not trip.is_delivered:
        raise SaleError(f"{trip.code} has not been delivered yet, so nothing from it can be sold.")

    label = f"{CROP_LABELS.get(crop, crop)} grade {grade}"
    left = TripFinancials(trip).available_to_sell().get((crop, grade), Decimal("0"))
    if left <= 0:
        raise SaleError(f"There is no {label} left to sell on {trip.code}.")
    if weight_kg <= 0:
        raise SaleError("Weight sold must be greater than 0 kg.")
    if weight_kg > left:
        raise SaleError(f"Only {left:,.2f} kg of {label} is left to sell on {trip.code}.")
    if price_per_kg <= 0 or price_per_kg > MAX_PRICE_PER_KG:
        raise SaleError("The selling price must be between ₱0.01 and ₱1,000.00 per kg.")
    if sale_date < trip.trip_date:
        raise SaleError("The sale date cannot be before the trip date.")
    if sale_date > today:
        raise SaleError("The sale date cannot be in the future.")
    if not buyer.strip():
        raise SaleError("Enter the buyer's name.")

    return MarketSale.objects.create(
        trip=trip, crop=crop, grade=grade, weight_kg=weight_kg, price_per_kg=price_per_kg,
        value=compute_value(weight_kg, price_per_kg), buyer=buyer.strip(), sale_date=sale_date, recorded_by=user,
    )
