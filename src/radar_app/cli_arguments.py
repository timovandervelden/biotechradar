"""Gedeelde controles voor opdrachtregelargumenten en omgevingsvariabelen van de scripts."""

from __future__ import annotations

import argparse
from decimal import Decimal, InvalidOperation


def euro(value: str) -> Decimal:
    """Lees een bedrag in euro. Een ongeldig of negatief bedrag geeft een nette argparse-melding."""
    try:
        amount = Decimal(str(value).strip())
    except InvalidOperation:
        raise argparse.ArgumentTypeError(f"'{value}' is geen geldig bedrag in euro.") from None
    if not amount.is_finite() or amount < 0:
        raise argparse.ArgumentTypeError(f"'{value}' is geen geldig bedrag in euro; gebruik een getal van 0 of hoger.")
    return amount
