"""
Income reports (Subsystem 4), built as a small class hierarchy.

  Report (abstract base class)
  ├── TripIncomeReport      one row per delivered trip
  ├── CropIncomeReport      one row per crop
  └── MonthlyIncomeReport   one row per month

OOP ideas used here:
  * Abstraction: Report says WHAT every report has (a title, columns, rows,
    totals, CSV export) without saying HOW the rows are built. It cannot be
    used on its own because build_rows() is an abstract method.
  * Inheritance: every subclass gets rows(), totals(), and export_csv() from
    Report without repeating that code.
  * Polymorphism: each subclass has its own build_rows(). The views call
    report.rows() without knowing which kind of report they have.
  * Encapsulation: the trips and the cached rows are kept in private
    attributes (_trips, _rows); other code only uses the public methods.
"""

import csv
from abc import ABC, abstractmethod
from collections import namedtuple
from datetime import date
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.utils import timezone

from harvests.constants import CROP_LABELS, CROPS

from .finance import ZERO, TripFinancials, percent

# A tuple with named fields: how one column of a report looks.
Column = namedtuple("Column", ("key", "label", "kind"))

# Kinds of column, which decide how a value is shown and totalled.
TEXT, KG, PESO, PERCENT, COUNT = "text", "kg", "peso", "percent", "count"
SUMMED_KINDS = (KG, PESO, COUNT)

# The money and weight columns that all three reports share.
INCOME_COLUMNS = (
    Column("loaded_kg", "Hauled (kg)", KG),
    Column("sold_kg", "Sold (kg)", KG),
    Column("revenue", "Market sales", PESO),
    Column("buying_cost", "Paid to farmers", PESO),
    Column("hauling_cost", "Hauling cost", PESO),
    Column("net_income", "Net income", PESO),
    Column("margin", "Margin", PERCENT),
)


class Report(ABC):
    """What every income report has in common."""

    slug = ""            # used in the page address, e.g. /market/reports/by-crop/
    title = ""
    description = ""
    columns = ()         # tuple of Column

    # Django templates call anything callable. A class is callable, so without
    # this the template would try to create a report instead of reading report_class.slug.
    do_not_call_in_templates = True

    def __init__(self, trips):
        # Only delivered trips have income.
        self._trips = [trip for trip in trips if trip.is_delivered]
        self._rows = None  # built the first time rows() is called

    @abstractmethod
    def build_rows(self):
        """Return a list of dictionaries, one per row. Each subclass decides how."""

    def rows(self):
        if self._rows is None:
            self._rows = self.build_rows()
        return self._rows

    def totals(self):
        """Add up every weight, money, and count column; recompute the margin."""
        totals = {}
        for column in self.columns:
            if column.kind in SUMMED_KINDS:
                start = 0 if column.kind == COUNT else ZERO
                totals[column.key] = sum((row[column.key] for row in self.rows()), start)
        if "net_income" in totals and "revenue" in totals:
            totals["margin"] = percent(totals["net_income"], totals["revenue"])
        return totals

    def __len__(self):
        return len(self.rows())

    def cells(self, row):
        """The row's values in column order, with each column's kind (for the page)."""
        return [(row.get(column.key), column.kind) for column in self.columns]

    def total_cells(self):
        totals = self.totals()
        return [(totals.get(column.key), column.kind) for column in self.columns]

    def export_csv(self, export_dir=None):
        """Write the report, with a totals row, to a new CSV file and return its path."""
        export_dir = Path(export_dir or settings.EXPORT_DIR)
        export_dir.mkdir(parents=True, exist_ok=True)
        stamp = timezone.localtime().strftime("%Y%m%d_%H%M%S")
        path = export_dir / f"income_{self.slug}_{stamp}.csv"

        with open(path, "w", newline="", encoding="utf-8") as export_file:
            writer = csv.writer(export_file)
            writer.writerow([column.label for column in self.columns])
            for row in self.rows():
                writer.writerow([self._csv_value(row.get(column.key)) for column in self.columns])
            totals = self.totals()
            writer.writerow(
                ["TOTAL" if index == 0 else self._csv_value(totals.get(column.key))
                 for index, column in enumerate(self.columns)]
            )
        return path

    @staticmethod
    def _csv_value(value):
        return "" if value is None else value


class TripIncomeReport(Report):
    slug = "by-trip"
    title = "Income by trip"
    description = "Each delivered trip: what was sold, what the farmers were paid, hauling costs, and net income."
    columns = (
        Column("code", "Trip", TEXT),
        Column("trip_date", "Date", TEXT),
        Column("destination", "Market", TEXT),
    ) + INCOME_COLUMNS

    def build_rows(self):
        rows = []
        for trip in self._trips:
            money = TripFinancials(trip)
            rows.append({
                "trip": trip,
                "code": trip.code,
                "trip_date": trip.trip_date.isoformat(),
                "destination": trip.destination,
                "loaded_kg": money.loaded_kg,
                "sold_kg": money.sold_kg,
                "revenue": money.revenue,
                "buying_cost": money.buying_cost,
                "hauling_cost": money.hauling_cost,
                "net_income": money.net_income,
                "margin": money.margin_percent,
            })
        return sorted(rows, key=lambda row: (row["trip_date"], row["code"]), reverse=True)


class CropIncomeReport(Report):
    slug = "by-crop"
    title = "Income by crop"
    description = "Each crop across all delivered trips. Hauling costs are shared among the crops on a trip by weight."
    columns = (Column("label", "Crop", TEXT), Column("trips", "Trips", COUNT)) + INCOME_COLUMNS

    def build_rows(self):
        totals = {}  # crop code -> running totals
        for trip in self._trips:
            money = TripFinancials(trip)
            hauling_shares = money.hauling_cost_by_crop()
            crops_on_trip = set()
            for lot in money.lots():
                entry = totals.setdefault(lot["crop"], {
                    "code": lot["crop"], "label": CROP_LABELS[lot["crop"]], "trips": 0,
                    "loaded_kg": ZERO, "sold_kg": ZERO, "revenue": ZERO, "buying_cost": ZERO, "hauling_cost": ZERO,
                })
                entry["loaded_kg"] += lot["loaded_kg"]
                entry["sold_kg"] += lot["sold_kg"]
                entry["revenue"] += lot["revenue"]
                entry["buying_cost"] += lot["buying_cost"]
                crops_on_trip.add(lot["crop"])
            for crop in crops_on_trip:
                totals[crop]["trips"] += 1
                totals[crop]["hauling_cost"] += hauling_shares.get(crop, ZERO)

        rows = []
        for code, label in CROPS:            # keep the usual crop order
            if code in totals:
                entry = totals[code]
                entry["net_income"] = entry["revenue"] - entry["buying_cost"] - entry["hauling_cost"]
                entry["margin"] = percent(entry["net_income"], entry["revenue"])
                rows.append(entry)
        return sorted(rows, key=lambda row: row["net_income"], reverse=True)

    def totals(self):
        """
        Overrides Report.totals(). One trip can carry several crops, so adding
        up the Trips column would count a trip more than once; the total is
        the number of delivered trips instead.
        """
        totals = super().totals()
        totals["trips"] = len(self._trips)
        return totals


class MonthlyIncomeReport(Report):
    slug = "by-month"
    title = "Income by month"
    description = "Delivered trips grouped by the month of the trip."
    columns = (Column("label", "Month", TEXT), Column("trips", "Trips", COUNT)) + INCOME_COLUMNS

    def build_rows(self):
        months = {}  # (year, month) tuple -> running totals
        for trip in self._trips:
            key = (trip.trip_date.year, trip.trip_date.month)
            money = TripFinancials(trip)
            entry = months.setdefault(key, {
                "label": date(key[0], key[1], 1).strftime("%B %Y"), "trips": 0,
                "loaded_kg": ZERO, "sold_kg": ZERO, "revenue": ZERO, "buying_cost": ZERO, "hauling_cost": ZERO,
            })
            entry["trips"] += 1
            entry["loaded_kg"] += money.loaded_kg
            entry["sold_kg"] += money.sold_kg
            entry["revenue"] += money.revenue
            entry["buying_cost"] += money.buying_cost
            entry["hauling_cost"] += money.hauling_cost

        rows = []
        for key in sorted(months, reverse=True):    # tuples sort by year, then month
            entry = months[key]
            entry["net_income"] = entry["revenue"] - entry["buying_cost"] - entry["hauling_cost"]
            entry["margin"] = percent(entry["net_income"], entry["revenue"])
            rows.append(entry)
        return rows


# Dictionary of the report classes, by the slug in the page address.
REPORT_TYPES = {report_class.slug: report_class for report_class in (TripIncomeReport, CropIncomeReport, MonthlyIncomeReport)}
