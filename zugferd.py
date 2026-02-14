# zugferd.py
"""ZUGFeRD EN 16931 (COMFORT) invoice creator."""

import argparse
import json
import re
import sys
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

from lxml import etree
from facturx import generate_from_binary


# --- Constants ---

VALID_TYPE_CODES = {"80", "82", "84", "130", "202", "203", "204", "211", "295",
                    "325", "326", "380", "381", "383", "384", "385", "386",
                    "387", "388", "389", "390", "393", "394", "395", "396",
                    "420", "456", "457", "458", "527", "532", "575", "623",
                    "633", "751", "875", "876", "877"}

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

NS = {
    "rsm": "urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100",
    "ram": "urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100",
    "udt": "urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100",
    "qdt": "urn:un:unece:uncefact:data:standard:QualifiedDataType:100",
}

PROFILE_ID = "urn:cen.eu:en16931:2017#conformant#urn:factur-x.eu:1p0:comfort"


# --- Validation ---

def validate_invoice(data: dict) -> tuple[list[str], list[str]]:
    """Validate invoice JSON. Returns (errors, warnings)."""
    errors = []
    warnings = []

    def _require(path: str, obj=None):
        parts = path.split(".")
        current = data if obj is None else obj
        for part in parts:
            if not isinstance(current, dict) or part not in current:
                errors.append(f"ERROR: {path} is required")
                return None
            current = current[part]
        return current

    def _check_date(path: str, value):
        if value is not None and not DATE_RE.match(str(value)):
            errors.append(f"ERROR: {path} must be YYYY-MM-DD, got '{value}'")

    def _check_number(path: str, value):
        if value is not None and not isinstance(value, (int, float)):
            errors.append(f"ERROR: {path} must be a number, got {type(value).__name__}")

    # Top-level required fields
    inv_num = _require("invoice_number")
    inv_date = _require("invoice_date")
    inv_type = _require("type")
    inv_currency = _require("currency")
    vat_rate = _require("vat_rate")
    _require("vat_category")

    # Date format
    _check_date("invoice_date", inv_date)
    if "due_date" in data:
        _check_date("due_date", data.get("due_date"))

    # Type code
    if inv_type is not None and str(inv_type) not in VALID_TYPE_CODES:
        errors.append(f"ERROR: type '{inv_type}' is not a valid UNTDID 1001 code")

    # Currency
    if inv_currency is not None and (not isinstance(inv_currency, str) or len(inv_currency) != 3):
        errors.append(f"ERROR: currency must be a 3-letter code, got '{inv_currency}'")

    # VAT rate
    _check_number("vat_rate", vat_rate)
    if isinstance(vat_rate, (int, float)) and not (0 <= vat_rate <= 100):
        errors.append(f"ERROR: vat_rate must be between 0 and 100, got {vat_rate}")

    # Seller
    _require("seller.name")
    _require("seller.address.country")
    seller = data.get("seller", {})
    if "vat_id" not in seller and "tax_number" not in seller:
        errors.append("ERROR: seller.vat_id or seller.tax_number required (EN 16931 BR-CO-09)")

    country = seller.get("address", {}).get("country")
    if country is not None and (not isinstance(country, str) or len(country) != 2):
        errors.append(f"ERROR: seller.address.country must be a 2-letter code, got '{country}'")

    # Customer
    _require("customer.name")
    _require("customer.address.country")
    cust_country = data.get("customer", {}).get("address", {}).get("country")
    if cust_country is not None and (not isinstance(cust_country, str) or len(cust_country) != 2):
        errors.append(f"ERROR: customer.address.country must be a 2-letter code, got '{cust_country}'")

    # Items
    items = data.get("items", [])
    if not items:
        errors.append("ERROR: items must contain at least one item")
    else:
        has_priced = False
        for i, item in enumerate(items):
            prefix = f"items[{i}]"
            if "id" not in item:
                errors.append(f"ERROR: {prefix}.id is required")
            if "description" not in item:
                errors.append(f"ERROR: {prefix}.description is required")
            qty = item.get("quantity")
            price = item.get("unit_price")
            _check_number(f"{prefix}.quantity", qty)
            _check_number(f"{prefix}.unit_price", price)
            if isinstance(qty, (int, float)) and qty > 0:
                has_priced = True
        if not has_priced:
            errors.append("ERROR: items must contain at least one item with quantity > 0")

    # Warnings
    if "payment" not in data:
        warnings.append("WARNING: payment section missing — invoice will have no payment instructions")
    if "due_date" not in data:
        warnings.append("WARNING: due_date missing — recommended for EN 16931")

    return errors, warnings
