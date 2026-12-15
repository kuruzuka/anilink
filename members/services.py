"""
Member Registry functions (Subsystem 1).

These are plain Python functions with no web code, so they can be reused
by the forms and the CSV import, and tested on their own.
"""

import re
from decimal import Decimal, InvalidOperation

MEMBER_ID_PATTERN = re.compile(r"^M-\d{4}$")   # example: M-0007
CONTACT_PATTERN = re.compile(r"^09\d{9}$")     # example: 09171234567
MAX_FARM_AREA_HA = Decimal("500")


def normalize_contact(text):
    """Remove spaces and dashes: '0917-123 4567' -> '09171234567'."""
    return text.replace(" ", "").replace("-", "").strip()


def validate_member_values(member_id, full_name, barangay, contact_number, farm_area_ha):
    """
    Check the member fields.

    Returns a list of (field_name, message) tuples. An empty list means
    every field is valid.
    """
    errors = []

    if not MEMBER_ID_PATTERN.match(member_id or ""):
        errors.append(("member_id", "Use the format M-0000, for example M-0007."))

    if len((full_name or "").strip()) < 2:
        errors.append(("full_name", "Enter the member's full name."))

    if not (barangay or "").strip():
        errors.append(("barangay", "Enter the barangay."))

    if not CONTACT_PATTERN.match(normalize_contact(contact_number or "")):
        errors.append(("contact_number", "Use an 11-digit mobile number that starts with 09."))

    try:
        area = Decimal(str(farm_area_ha))
        if not area.is_finite() or area <= 0:
            errors.append(("farm_area_ha", "Farm area must be greater than 0 hectares."))
        elif area > MAX_FARM_AREA_HA:
            errors.append(("farm_area_ha", "Farm area cannot be more than 500 hectares."))
    except (InvalidOperation, TypeError):
        errors.append(("farm_area_ha", "Farm area must be a number."))

    return errors


def suggest_next_member_id(existing_ids):
    """Given ['M-0001', 'M-0004'], return the next free ID 'M-0005'."""
    numbers = [int(member_id[2:]) for member_id in existing_ids if MEMBER_ID_PATTERN.match(member_id)]
    next_number = max(numbers, default=0) + 1
    return f"M-{next_number:04d}"


def count_by_status(members):
    """Return a dictionary such as {'active': 7, 'inactive': 1, 'total': 8}."""
    counts = {"active": 0, "inactive": 0, "total": 0}
    for member in members:
        counts["total"] += 1
        if member.is_active:
            counts["active"] += 1
        else:
            counts["inactive"] += 1
    return counts
