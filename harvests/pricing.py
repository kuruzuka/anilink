"""
The buying price list (data/prices.json) as a class.

PriceList shows three OOP ideas:
  * Encapsulation: the prices are kept in a private dictionary (self._prices).
    Other code can read them but cannot change them; a new price list must be
    created and saved instead.
  * Inheritance: PriceList inherits from collections.abc.Mapping, Python's
    abstract base class for read-only dictionaries. By writing the three
    required methods (__getitem__, __iter__, __len__), PriceList gets get(),
    items(), keys(), "in", and == from Mapping for free.
  * Polymorphism: because it behaves like a dictionary, a PriceList can be used
    anywhere the code expects one, for example prices["RICE"]["A"].
"""

import json
import os
import shutil
from collections.abc import Mapping
from decimal import Decimal, InvalidOperation
from pathlib import Path
from types import MappingProxyType

from django.conf import settings

from core.errors import PriceListError

from .constants import CENT, CROP_CODES, CROP_LABELS, CROPS, GRADES, MAX_PRICE_PER_KG


class PriceList(Mapping):
    """A validated, read-only price list: {crop: {grade: Decimal price per kg}}."""

    def __init__(self, prices=None):
        self._prices = {}  # private: only this class changes it
        for crop, grade_prices in (prices or {}).items():
            if crop not in CROP_CODES:
                raise PriceListError(f"Unknown crop '{crop}' in the price list.")
            if not isinstance(grade_prices, Mapping):
                raise PriceListError(f"The prices for {crop} have the wrong structure.")
            self._prices[crop] = {}
            for grade, raw_price in grade_prices.items():
                if grade not in GRADES:
                    raise PriceListError(f"Unknown grade '{grade}' for {crop} in the price list.")
                self._prices[crop][grade] = self._check_price(crop, grade, raw_price)

    # ----- the three methods that Mapping requires -----

    def __getitem__(self, crop):
        # A read-only view, so prices["RICE"]["A"] = 0 is not possible.
        return MappingProxyType(self._prices[crop])

    def __iter__(self):
        return iter(self._prices)

    def __len__(self):
        return len(self._prices)

    def __repr__(self):
        return f"PriceList({len(self)} crops)"

    # ----- reading prices -----

    def price_for(self, crop, grade):
        """Return the buying price for a crop and grade, or raise PriceListError."""
        try:
            return self._prices[crop][grade]
        except KeyError:
            label = CROP_LABELS.get(crop, crop)
            raise PriceListError(f"No buying price is set for {label} grade {grade}. Ask the manager to update the price list.")

    def as_table(self):
        """Rows for the price list page: one row per crop with the price of each grade."""
        rows = []
        for code, label in CROPS:
            crop_prices = self._prices.get(code, {})
            rows.append({
                "code": code,
                "label": label,
                "prices": [(grade, crop_prices.get(grade)) for grade in GRADES],
            })
        return rows

    def as_floats(self):
        """Plain numbers, for the live value preview in the browser."""
        return {crop: {grade: float(price) for grade, price in grades.items()} for crop, grades in self._prices.items()}

    # ----- reading and writing the file -----

    @classmethod
    def load(cls, path=None):
        """Read prices.json and return a PriceList. Raises PriceListError on any problem."""
        path = Path(path or settings.PRICE_FILE)
        try:
            with open(path, "r", encoding="utf-8") as price_file:
                data = json.load(price_file)
        except FileNotFoundError:
            raise PriceListError("The price list file (prices.json) was not found. The manager must set the prices.")
        except json.JSONDecodeError as error:
            raise PriceListError(f"The price list file is damaged (line {error.lineno}). Restore the backup or re-enter the prices.")
        except UnicodeDecodeError:
            raise PriceListError("The price list file is not readable text. Restore the backup or re-enter the prices.")

        if not isinstance(data, dict):
            raise PriceListError("The price list file has the wrong structure. Restore the backup or re-enter the prices.")

        # Ignore crops this version of the program does not know.
        known = {crop: grade_prices for crop, grade_prices in data.items() if crop in CROP_CODES}
        return cls(known)

    def save(self, path=None, backup_path=None):
        """
        Write the price list to the JSON file.

        The current file is first copied to a backup, but only if it is valid.
        The new data goes to a temporary file that is then renamed, so a crash
        in the middle of writing cannot leave a half-written price list.
        """
        path = Path(path or settings.PRICE_FILE)
        backup_path = Path(backup_path or settings.PRICE_BACKUP_FILE)
        path.parent.mkdir(parents=True, exist_ok=True)

        if path.exists():
            try:
                PriceList.load(path)                     # only back up a good file
                shutil.copyfile(path, backup_path)
            except PriceListError:
                pass

        data = {crop: {grade: float(price) for grade, price in grades.items()} for crop, grades in self._prices.items()}
        temp_path = path.with_suffix(".tmp")
        with open(temp_path, "w", encoding="utf-8") as price_file:
            json.dump(data, price_file, indent=2)
        os.replace(temp_path, path)

    @classmethod
    def restore_backup(cls, path=None, backup_path=None):
        """Replace the price list with the last good backup and return it."""
        path = Path(path or settings.PRICE_FILE)
        backup_path = Path(backup_path or settings.PRICE_BACKUP_FILE)
        if not backup_path.exists():
            raise PriceListError("There is no backup of the price list yet.")
        prices = cls.load(backup_path)                   # make sure the backup itself is valid
        shutil.copyfile(backup_path, path)
        return prices

    # ----- private helper -----

    @staticmethod
    def _check_price(crop, grade, raw_price):
        """Convert one price to Decimal and check that it is a valid amount."""
        if isinstance(raw_price, bool):
            raw_price = None
        try:
            price = Decimal(str(raw_price).strip())
        except (InvalidOperation, ValueError):
            price = None
        if price is None or not price.is_finite() or price <= 0 or price > MAX_PRICE_PER_KG:
            raise PriceListError(f"The price for {crop} grade {grade} is not a valid amount.")
        return price.quantize(CENT)
