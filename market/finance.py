"""
Money for one delivered trip (Subsystem 4).

TripFinancials gathers everything about one trip's income in one object:
what was loaded, what the farmers were paid (buying cost), what was sold,
the hauling cost, and the net income for the cooperative.

    net income = market sales - buying cost - hauling cost
"""

from decimal import ROUND_HALF_UP, Decimal

from harvests.constants import CENT, CROP_LABELS

ZERO = Decimal("0")


def to_cents(amount):
    return amount.quantize(CENT, rounding=ROUND_HALF_UP)


def percent(part, whole):
    """part / whole as a percentage with 1 decimal place, or None when whole is 0."""
    if not whole:
        return None
    return (part / whole * 100).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)


class TripFinancials:
    """The income figures of one hauling trip."""

    def __init__(self, trip):
        self.trip = trip
        # Dictionary keyed by a (crop, grade) tuple: one "lot" per crop and grade.
        self._lots = {}
        for load in trip.loads.all():
            harvest = load.harvest
            lot = self._lot(harvest.crop, harvest.grade)
            lot["loaded_kg"] += harvest.weight_kg
            lot["buying_cost"] += harvest.value
        for sale in trip.sales.all():
            lot = self._lot(sale.crop, sale.grade)
            lot["sold_kg"] += sale.weight_kg
            lot["revenue"] += sale.value

    def _lot(self, crop, grade):
        key = (crop, grade)
        if key not in self._lots:
            self._lots[key] = {"loaded_kg": ZERO, "buying_cost": ZERO, "sold_kg": ZERO, "revenue": ZERO}
        return self._lots[key]

    # ----- totals for the whole trip -----

    @property
    def loaded_kg(self):
        return sum((lot["loaded_kg"] for lot in self._lots.values()), ZERO)

    @property
    def sold_kg(self):
        return sum((lot["sold_kg"] for lot in self._lots.values()), ZERO)

    @property
    def unsold_kg(self):
        return self.loaded_kg - self.sold_kg

    @property
    def buying_cost(self):
        return sum((lot["buying_cost"] for lot in self._lots.values()), ZERO)

    @property
    def revenue(self):
        return sum((lot["revenue"] for lot in self._lots.values()), ZERO)

    @property
    def hauling_cost(self):
        return self.trip.hauling_cost()

    @property
    def net_income(self):
        return self.revenue - self.buying_cost - self.hauling_cost

    @property
    def margin_percent(self):
        return percent(self.net_income, self.revenue)

    # ----- per crop and grade -----

    def lots(self):
        """One dictionary per (crop, grade) lot, with the weight still left to sell."""
        rows = []
        for (crop, grade), lot in sorted(self._lots.items()):
            rows.append({"crop": crop, "label": CROP_LABELS.get(crop, crop), "grade": grade, **lot, "unsold_kg": lot["loaded_kg"] - lot["sold_kg"]})
        return rows

    def available_to_sell(self):
        """{(crop, grade): kilograms loaded but not sold yet}, only lots with something left."""
        available = {}
        for key, lot in self._lots.items():
            left = lot["loaded_kg"] - lot["sold_kg"]
            if left > 0:
                available[key] = left
        return available

    def hauling_cost_by_crop(self):
        """
        Share the trip's hauling cost among its crops by weight.

        Each crop pays cost x (crop weight / total weight), rounded to centavos.
        Rounding can leave a centavo or two unassigned, so the difference is
        added to the heaviest crop. That way the shares always add up exactly
        to the trip's hauling cost.
        """
        weights = {}
        for (crop, grade), lot in self._lots.items():
            weights[crop] = weights.get(crop, ZERO) + lot["loaded_kg"]
        total_weight = sum(weights.values(), ZERO)
        if not total_weight:
            return {}

        shares = {crop: to_cents(self.hauling_cost * weight / total_weight) for crop, weight in weights.items()}
        difference = self.hauling_cost - sum(shares.values(), ZERO)
        if difference:
            heaviest = max(weights, key=weights.get)
            shares[heaviest] += difference
        return shares
