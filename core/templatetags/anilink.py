"""Template filters for showing money and weights."""

from decimal import Decimal

from django import template

register = template.Library()


@register.filter
def peso(value, decimals=2):
    """1234.5 -> '₱1,234.50'; -80 -> '−₱80.00'; None -> '—'."""
    if value is None or value == "":
        return "—"
    amount = Decimal(str(value))
    text = f"₱{abs(amount):,.{int(decimals)}f}"
    return f"−{text}" if amount < 0 else text


@register.filter
def kg(value):
    """1234.5 -> '1,234.50 kg'."""
    if value is None or value == "":
        return "—"
    return f"{Decimal(str(value)):,.2f} kg"


@register.filter
def pct(value):
    """12.5 -> '12.5%'; -3.2 -> '−3.2%'; None -> '—'."""
    if value is None:
        return "—"
    return f"−{abs(value)}%" if value < 0 else f"{value}%"


@register.filter
def is_negative(value):
    try:
        return Decimal(str(value)) < 0
    except (ArithmeticError, ValueError):  # a text cell such as a trip code is never negative
        return False


@register.filter
def call_cells(report, row):
    """Templates cannot pass arguments to methods, so this calls report.cells(row)."""
    return report.cells(row)
