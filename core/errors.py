"""
Exception classes shared by every AniLink subsystem.

All of them inherit from AniLinkError, so a view can catch one specific
problem (for example PriceListError) or any expected AniLink problem at once.
"""


class AniLinkError(Exception):
    """Base class for problems the user can fix (bad file, broken rule)."""


class PriceListError(AniLinkError):
    """The price list file is missing, damaged, or has no price for a crop and grade."""


class ImportFileError(AniLinkError):
    """An uploaded file cannot be imported at all (wrong type or missing columns)."""


class HaulingError(AniLinkError):
    """A hauling rule was broken, such as overloading a vehicle."""


class SaleError(AniLinkError):
    """A market sale breaks a rule, such as selling more than was hauled."""
