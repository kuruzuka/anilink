"""
Harvest Intake functions (Subsystem 2).

This module holds the program's main logic as plain Python functions:
  * validation and value computation           (functions, conditions)
  * CSV import and export                      (file handling, lists, dictionaries)
  * summaries per crop, member, and month      (loops, dictionaries, tuples)

The web views only call these functions, so each one can be tested alone.
"""

import csv
import io
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from core.errors import ImportFileError, PriceListError

from .constants import (
    CENT,
    CROP_CODES,
    CROP_LABELS,
    EXPORT_COLUMNS,
    GRADES,
    MAX_BATCH_KG,
    REQUIRED_IMPORT_COLUMNS,
    SOURCE_CSV,
)


# ------------------------------------------------------------------
# Validation and value
# ------------------------------------------------------------------

def to_decimal(value):
    """Convert text or a number to Decimal. Returns None if it is not a finite number."""
    if isinstance(value, bool):
        return None
    try:
        number = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        return None
    return number if number.is_finite() else None


def compute_value(weight_kg, price_per_kg):
    """Value of a batch = weight x price per kg, rounded to centavos."""
    return (weight_kg * price_per_kg).quantize(CENT, rounding=ROUND_HALF_UP)


def validate_harvest_values(member, crop, grade, weight_kg, harvest_date, today=None, allow_inactive=False):
    """
    Check one harvest batch. Used by both the form and the CSV import.

    allow_inactive=True is used only when the manager corrects an old record
    of a member who has since been deactivated.

    Returns a list of (field_name, message) tuples. An empty list means valid.
    """
    today = today or timezone.localdate()
    errors = []

    if member is None:
        errors.append(("member", "Choose a member."))
    elif not member.is_active and not allow_inactive:
        errors.append(("member", f"{member.full_name} ({member.member_id}) is deactivated and cannot deliver harvests."))

    if crop not in CROP_CODES:
        errors.append(("crop", "Choose a crop from the list."))

    if grade not in GRADES:
        errors.append(("grade", "Grade must be A, B, or C."))

    if weight_kg is None:
        errors.append(("weight_kg", "Enter the weight in kilograms."))
    elif weight_kg <= 0:
        errors.append(("weight_kg", "Weight must be greater than 0 kg."))
    elif weight_kg > MAX_BATCH_KG:
        errors.append(("weight_kg", "Weight cannot be more than 5,000 kg per batch. Check for an encoding error."))
    elif weight_kg != weight_kg.quantize(CENT):
        errors.append(("weight_kg", "Use at most 2 decimal places for the weight."))

    if harvest_date is None:
        errors.append(("harvest_date", "Enter the harvest date."))
    elif harvest_date > today:
        errors.append(("harvest_date", "Harvest date cannot be in the future."))

    return errors


# ------------------------------------------------------------------
# CSV import
# ------------------------------------------------------------------

def parse_import_file(uploaded_file, members_by_id, prices, today=None):
    """
    Read a CSV file of harvest records.

    members_by_id is a dictionary {'M-0001': Member, ...}; prices is a PriceList.
    Returns (valid_rows, errors):
      * valid_rows: list of dictionaries ready to be saved
      * errors:     list of (line_number, message) tuples for rejected rows
    Raises ImportFileError when the whole file cannot be used.
    """
    try:
        text = uploaded_file.read().decode("utf-8-sig")   # utf-8-sig also accepts Excel's BOM
    except UnicodeDecodeError:
        raise ImportFileError("The file is not a readable CSV text file. Save it as 'CSV UTF-8' and try again.")

    if "\x00" in text:
        raise ImportFileError("The file is not a CSV text file.")

    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise ImportFileError("The file is empty.")

    headers = [name.strip().lower() for name in reader.fieldnames if name]
    missing = [column for column in REQUIRED_IMPORT_COLUMNS if column not in headers]
    if missing:
        raise ImportFileError("Missing column(s): " + ", ".join(missing) + ". The first row must contain the column names.")

    valid_rows = []
    errors = []
    try:
        for raw_row in reader:
            line_number = reader.line_num
            # Normalize: lowercase column names, remove extra spaces, ignore extra columns.
            row = {}
            for key, value in raw_row.items():
                if isinstance(key, str):
                    row[key.strip().lower()] = (value or "").strip()

            if not any(row.get(column) for column in REQUIRED_IMPORT_COLUMNS):
                continue  # skip a blank line

            member_code = row["member_id"].upper()
            member = members_by_id.get(member_code)
            if member is None:
                errors.append((line_number, f"Unknown member ID '{row['member_id']}'."))
                continue

            weight = to_decimal(row["weight_kg"])
            if weight is None:
                errors.append((line_number, f"Weight '{row['weight_kg']}' is not a number."))
                continue

            try:
                harvest_date = date.fromisoformat(row["harvest_date"])
            except ValueError:
                errors.append((line_number, f"Date '{row['harvest_date']}' must use the format YYYY-MM-DD."))
                continue

            crop = row["crop"].upper()
            if crop not in CROP_CODES:
                errors.append((line_number, f"Unknown crop '{row['crop']}'. Use one of: {', '.join(CROP_CODES)}."))
                continue

            grade = row["grade"].upper()
            if grade not in GRADES:
                errors.append((line_number, f"Grade '{row['grade']}' must be A, B, or C."))
                continue

            problems = validate_harvest_values(member, crop, grade, weight, harvest_date, today)
            if problems:
                errors.append((line_number, " ".join(message for field, message in problems)))
                continue

            try:
                price = prices.price_for(crop, grade)
            except PriceListError as error:
                errors.append((line_number, str(error)))
                continue

            valid_rows.append({
                "member": member,
                "crop": crop,
                "grade": grade,
                "weight_kg": weight,
                "price_per_kg": price,
                "value": compute_value(weight, price),
                "harvest_date": harvest_date,
            })
    except csv.Error as error:
        raise ImportFileError(f"The CSV file is damaged near line {reader.line_num}: {error}.")

    if not valid_rows and not errors:
        raise ImportFileError("The file has column names but no records.")
    return valid_rows, errors


def save_import_rows(valid_rows, user):
    """Save all valid rows together. Either all are saved or none are."""
    from .models import Harvest

    records = [Harvest(recorded_by=user, source=SOURCE_CSV, **row) for row in valid_rows]
    with transaction.atomic():
        Harvest.objects.bulk_create(records)
    return len(records)


# ------------------------------------------------------------------
# CSV export
# ------------------------------------------------------------------

def write_export_file(harvests, export_dir=None):
    """Write the harvest records to a new CSV file and return its path."""
    export_dir = Path(export_dir or settings.EXPORT_DIR)
    export_dir.mkdir(parents=True, exist_ok=True)
    stamp = timezone.localtime().strftime("%Y%m%d_%H%M%S")
    path = export_dir / f"harvests_{stamp}.csv"

    with open(path, "w", newline="", encoding="utf-8") as export_file:
        writer = csv.writer(export_file)
        writer.writerow(EXPORT_COLUMNS)
        for harvest in harvests:
            writer.writerow((
                harvest.pk,
                harvest.member.member_id,
                harvest.member.full_name,
                harvest.crop,
                harvest.grade,
                harvest.weight_kg,
                harvest.price_per_kg,
                harvest.value,
                harvest.harvest_date.isoformat(),
                harvest.recorded_by.get_username() if harvest.recorded_by else "",
                harvest.source,
            ))
    return path


# ------------------------------------------------------------------
# Summaries
# ------------------------------------------------------------------

def summarize_by_crop(harvests):
    """
    Total batches, weight, and value per crop.

    Returns a list of dictionaries sorted by value (highest first).
    """
    totals = {}  # crop code -> running totals
    for harvest in harvests:
        if harvest.crop not in totals:
            totals[harvest.crop] = {
                "code": harvest.crop,
                "label": CROP_LABELS.get(harvest.crop, harvest.crop),
                "batches": 0,
                "weight": Decimal("0"),
                "value": Decimal("0"),
            }
        entry = totals[harvest.crop]
        entry["batches"] += 1
        entry["weight"] += harvest.weight_kg
        entry["value"] += harvest.value

    for entry in totals.values():
        # Average price actually paid per kg for this crop.
        entry["average_price"] = (entry["value"] / entry["weight"]).quantize(CENT) if entry["weight"] else None
    return sorted(totals.values(), key=lambda entry: entry["value"], reverse=True)


def summarize_by_member(harvests):
    """Total batches, weight, and value per member, highest value first."""
    totals = {}  # member ID -> running totals
    for harvest in harvests:
        key = harvest.member.member_id
        if key not in totals:
            totals[key] = {
                "member": harvest.member,
                "batches": 0,
                "weight": Decimal("0"),
                "value": Decimal("0"),
            }
        totals[key]["batches"] += 1
        totals[key]["weight"] += harvest.weight_kg
        totals[key]["value"] += harvest.value
    return sorted(totals.values(), key=lambda entry: entry["value"], reverse=True)


def grand_total(harvests):
    """Overall totals as a dictionary."""
    totals = {"batches": 0, "weight": Decimal("0"), "value": Decimal("0")}
    for harvest in harvests:
        totals["batches"] += 1
        totals["weight"] += harvest.weight_kg
        totals["value"] += harvest.value
    return totals


def totals_match(rows, overall):
    """True when the per-group rows add up exactly to the overall totals."""
    return (
        sum(row["batches"] for row in rows) == overall["batches"]
        and sum((row["weight"] for row in rows), Decimal("0")) == overall["weight"]
        and sum((row["value"] for row in rows), Decimal("0")) == overall["value"]
    )


def monthly_totals(harvests, months=6, today=None):
    """
    Harvest value for each of the last `months` months, oldest first.

    A (year, month) tuple is used as the dictionary key because a tuple
    cannot change and can be compared and sorted.
    """
    today = today or timezone.localdate()

    keys = []
    year, month = today.year, today.month
    for _ in range(months):
        keys.append((year, month))
        month -= 1
        if month == 0:
            year, month = year - 1, 12
    keys.reverse()

    values = {key: Decimal("0") for key in keys}
    for harvest in harvests:
        key = (harvest.harvest_date.year, harvest.harvest_date.month)
        if key in values:
            values[key] += harvest.value

    return [
        {"label": date(year, month, 1).strftime("%b %Y"), "value": values[(year, month)]}
        for (year, month) in keys
    ]
