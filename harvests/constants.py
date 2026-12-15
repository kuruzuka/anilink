"""
Fixed values for the Harvest Intake subsystem.

Tuples are used because these values must not change while the program runs.
"""

from decimal import Decimal

# Each crop is a (code, label) pair.
CROPS = (
    ("RICE", "Rice (palay)"),
    ("CORN", "Corn"),
    ("EGGPLANT", "Eggplant"),
    ("TOMATO", "Tomato"),
    ("ONION", "Red onion"),
)
CROP_CODES = tuple(code for code, label in CROPS)
CROP_LABELS = dict(CROPS)  # dictionary: code -> label

# Quality grades, from best to lowest.
GRADES = ("A", "B", "C")
GRADE_CHOICES = tuple((grade, f"Grade {grade}") for grade in GRADES)

# Largest weight accepted for one harvest batch (kilograms).
MAX_BATCH_KG = Decimal("5000")

# Highest buying price accepted in the price list (pesos per kilogram).
MAX_PRICE_PER_KG = Decimal("1000")

# Two decimal places, used when rounding money and weights.
CENT = Decimal("0.01")

# Columns that a CSV import file must contain (any order).
REQUIRED_IMPORT_COLUMNS = ("member_id", "crop", "grade", "weight_kg", "harvest_date")

# Columns written by the CSV export, in this order.
EXPORT_COLUMNS = (
    "record_no", "member_id", "member_name", "crop", "grade", "weight_kg",
    "price_per_kg", "value", "harvest_date", "recorded_by", "source",
)

# Where a record came from.
SOURCE_FORM = "FORM"
SOURCE_CSV = "CSV"
SOURCES = ((SOURCE_FORM, "Form"), (SOURCE_CSV, "CSV import"))
