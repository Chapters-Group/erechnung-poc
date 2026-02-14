# ZUGFeRD Creator Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Build a CLI tool that takes a JSON invoice + existing PDF and produces a valid ZUGFeRD EN 16931 (COMFORT) PDF with embedded CII XML.

**Architecture:** Single Python file `zugferd.py` with three stages: validate JSON, build CII XML from JSON, embed XML into PDF using `factur-x` library. CLI via `argparse`.

**Tech Stack:** Python 3, `factur-x` (which brings `lxml`, `pypdf`), `pytest` for tests.

---

### Task 1: Project setup

**Files:**
- Create: `requirements.txt`
- Create: `tests/__init__.py`

**Step 1: Create requirements.txt**

```
factur-x
pytest
```

**Step 2: Install dependencies**

Run: `cd /home/tobiasp/Projects/erechnung && python -m venv venv && source venv/bin/activate && pip install factur-x pytest`
Expected: Successful install of factur-x, lxml, pypdf, pytest

**Step 3: Create test directory**

Create empty `tests/__init__.py`.

**Step 4: Initialize git repo**

Run: `cd /home/tobiasp/Projects/erechnung && git init && git add requirements.txt template.json extract_invoice_prompt.md tests/__init__.py docs/`
Run: `git commit -m "chore: initial project setup with template and dependencies"`

---

### Task 2: JSON validation

**Files:**
- Create: `tests/test_validate.py`
- Create: `zugferd.py`

**Step 1: Write the failing tests**

```python
# tests/test_validate.py
import pytest
from zugferd import validate_invoice

MINIMAL_VALID = {
    "invoice_number": "RE-001",
    "invoice_date": "2026-01-15",
    "type": "380",
    "currency": "EUR",
    "vat_rate": 19.0,
    "vat_category": "S",
    "seller": {
        "name": "Seller GmbH",
        "vat_id": "DE123456789",
        "address": {"street": "Str 1", "city": "Berlin", "postal_code": "10115", "country": "DE"},
    },
    "customer": {
        "name": "Buyer AG",
        "address": {"street": "Str 2", "city": "Munich", "postal_code": "80331", "country": "DE"},
    },
    "items": [
        {"id": "1", "description": "Service", "quantity": 1, "unit": "HUR", "unit_price": 100.00},
    ],
}


def _copy(data):
    import json
    return json.loads(json.dumps(data))


def test_valid_minimal_invoice():
    errors, warnings = validate_invoice(MINIMAL_VALID)
    assert errors == []


def test_missing_invoice_number():
    data = _copy(MINIMAL_VALID)
    del data["invoice_number"]
    errors, _ = validate_invoice(data)
    assert any("invoice_number" in e for e in errors)


def test_missing_seller_name():
    data = _copy(MINIMAL_VALID)
    del data["seller"]["name"]
    errors, _ = validate_invoice(data)
    assert any("seller.name" in e for e in errors)


def test_missing_seller_tax_ids():
    data = _copy(MINIMAL_VALID)
    del data["seller"]["vat_id"]
    errors, _ = validate_invoice(data)
    assert any("BR-CO-09" in e for e in errors)


def test_seller_tax_number_instead_of_vat_id():
    data = _copy(MINIMAL_VALID)
    del data["seller"]["vat_id"]
    data["seller"]["tax_number"] = "30/123/45678"
    errors, _ = validate_invoice(data)
    assert errors == []


def test_missing_customer_name():
    data = _copy(MINIMAL_VALID)
    del data["customer"]["name"]
    errors, _ = validate_invoice(data)
    assert any("customer.name" in e for e in errors)


def test_missing_customer_country():
    data = _copy(MINIMAL_VALID)
    del data["customer"]["address"]["country"]
    errors, _ = validate_invoice(data)
    assert any("customer.address.country" in e for e in errors)


def test_no_items():
    data = _copy(MINIMAL_VALID)
    data["items"] = []
    errors, _ = validate_invoice(data)
    assert any("items" in e for e in errors)


def test_only_zero_quantity_items():
    data = _copy(MINIMAL_VALID)
    data["items"] = [{"id": "1", "description": "Header", "quantity": 0, "unit": "C62", "unit_price": 0}]
    errors, _ = validate_invoice(data)
    assert any("quantity > 0" in e for e in errors)


def test_invalid_date_format():
    data = _copy(MINIMAL_VALID)
    data["invoice_date"] = "15.01.2026"
    errors, _ = validate_invoice(data)
    assert any("invoice_date" in e for e in errors)


def test_invalid_vat_rate():
    data = _copy(MINIMAL_VALID)
    data["vat_rate"] = "nineteen"
    errors, _ = validate_invoice(data)
    assert any("vat_rate" in e for e in errors)


def test_quantity_not_number():
    data = _copy(MINIMAL_VALID)
    data["items"][0]["quantity"] = "ten"
    errors, _ = validate_invoice(data)
    assert any("items[0].quantity" in e for e in errors)


def test_warning_missing_payment():
    data = _copy(MINIMAL_VALID)
    _, warnings = validate_invoice(data)
    assert any("payment" in w for w in warnings)


def test_warning_missing_due_date():
    data = _copy(MINIMAL_VALID)
    _, warnings = validate_invoice(data)
    assert any("due_date" in w for w in warnings)


def test_no_warning_when_payment_present():
    data = _copy(MINIMAL_VALID)
    data["payment"] = {"means": "58", "iban": "DE89370400440532013000"}
    data["due_date"] = "2026-02-15"
    _, warnings = validate_invoice(data)
    assert not any("payment" in w for w in warnings)
    assert not any("due_date" in w for w in warnings)
```

**Step 2: Run tests to verify they fail**

Run: `cd /home/tobiasp/Projects/erechnung && source venv/bin/activate && python -m pytest tests/test_validate.py -v`
Expected: FAIL — `zugferd` module not found

**Step 3: Write the validation implementation**

```python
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
```

**Step 4: Run tests to verify they pass**

Run: `cd /home/tobiasp/Projects/erechnung && source venv/bin/activate && python -m pytest tests/test_validate.py -v`
Expected: All 15 tests PASS

**Step 5: Commit**

```bash
git add zugferd.py tests/test_validate.py
git commit -m "feat: add JSON validation for EN 16931 mandatory fields"
```

---

### Task 3: CII XML generation — line items and totals

**Files:**
- Create: `tests/test_xml.py`
- Modify: `zugferd.py`

**Step 1: Write the failing tests**

```python
# tests/test_xml.py
import pytest
from lxml import etree
from zugferd import build_cii_xml, NS

MINIMAL_VALID = {
    "invoice_number": "RE-001",
    "invoice_date": "2026-01-15",
    "type": "380",
    "currency": "EUR",
    "vat_rate": 19.0,
    "vat_category": "S",
    "seller": {
        "name": "Seller GmbH",
        "vat_id": "DE123456789",
        "address": {"street": "Str 1", "city": "Berlin", "postal_code": "10115", "country": "DE"},
    },
    "customer": {
        "name": "Buyer AG",
        "address": {"street": "Str 2", "city": "Munich", "postal_code": "80331", "country": "DE"},
    },
    "items": [
        {"id": "1", "description": "Service", "quantity": 10, "unit": "HUR", "unit_price": 100.00},
    ],
}


def _copy(data):
    import json
    return json.loads(json.dumps(data))


def _parse(xml_bytes):
    return etree.fromstring(xml_bytes)


def _xpath(root, path):
    return root.xpath(path, namespaces=NS)


def test_root_element():
    xml = build_cii_xml(MINIMAL_VALID)
    root = _parse(xml)
    assert root.tag == "{%s}CrossIndustryInvoice" % NS["rsm"]


def test_profile_identifier():
    xml = build_cii_xml(MINIMAL_VALID)
    root = _parse(xml)
    ids = _xpath(root, "//ram:GuidelineSpecifiedDocumentContextParameter/ram:ID/text()")
    assert len(ids) == 1
    assert "en16931" in ids[0]


def test_invoice_header():
    xml = build_cii_xml(MINIMAL_VALID)
    root = _parse(xml)
    assert _xpath(root, "//rsm:ExchangedDocument/ram:ID/text()") == ["RE-001"]
    assert _xpath(root, "//rsm:ExchangedDocument/ram:TypeCode/text()") == ["380"]


def test_invoice_date_format_102():
    xml = build_cii_xml(MINIMAL_VALID)
    root = _parse(xml)
    date_strs = _xpath(root, "//rsm:ExchangedDocument/ram:IssueDateTime/udt:DateTimeString/text()")
    assert date_strs == ["20260115"]
    formats = _xpath(root, "//rsm:ExchangedDocument/ram:IssueDateTime/udt:DateTimeString/@format")
    assert formats == ["102"]


def test_seller_party():
    xml = build_cii_xml(MINIMAL_VALID)
    root = _parse(xml)
    assert _xpath(root, "//ram:SellerTradeParty/ram:Name/text()") == ["Seller GmbH"]
    assert _xpath(root, "//ram:SellerTradeParty/ram:PostalTradeAddress/ram:CountryID/text()") == ["DE"]


def test_seller_vat_registration():
    xml = build_cii_xml(MINIMAL_VALID)
    root = _parse(xml)
    va_ids = _xpath(root, "//ram:SellerTradeParty/ram:SpecifiedTaxRegistration/ram:ID[@schemeID='VA']/text()")
    assert va_ids == ["DE123456789"]


def test_seller_tax_number():
    data = _copy(MINIMAL_VALID)
    data["seller"]["tax_number"] = "30/123/45678"
    xml = build_cii_xml(data)
    root = _parse(xml)
    fc_ids = _xpath(root, "//ram:SellerTradeParty/ram:SpecifiedTaxRegistration/ram:ID[@schemeID='FC']/text()")
    assert fc_ids == ["30/123/45678"]


def test_customer_party():
    xml = build_cii_xml(MINIMAL_VALID)
    root = _parse(xml)
    assert _xpath(root, "//ram:BuyerTradeParty/ram:Name/text()") == ["Buyer AG"]


def test_line_item():
    xml = build_cii_xml(MINIMAL_VALID)
    root = _parse(xml)
    line_ids = _xpath(root, "//ram:IncludedSupplyChainTradeLineItem/ram:AssociatedDocumentLineDocument/ram:LineID/text()")
    assert line_ids == ["1"]
    names = _xpath(root, "//ram:SpecifiedTradeProduct/ram:Name/text()")
    assert names == ["Service"]


def test_line_item_amounts():
    xml = build_cii_xml(MINIMAL_VALID)
    root = _parse(xml)
    charge = _xpath(root, "//ram:NetPriceProductTradePrice/ram:ChargeAmount/text()")
    assert charge == ["100.00"]
    qty = _xpath(root, "//ram:BilledQuantity/text()")
    assert qty == ["10"]
    unit = _xpath(root, "//ram:BilledQuantity/@unitCode")
    assert unit == ["HUR"]
    line_total = _xpath(root, "//ram:SpecifiedTradeSettlementLineMonetarySummation/ram:LineTotalAmount/text()")
    assert line_total == ["1000.00"]


def test_totals_simple():
    xml = build_cii_xml(MINIMAL_VALID)
    root = _parse(xml)
    sums = _xpath(root, "//ram:SpecifiedTradeSettlementHeaderMonetarySummation")
    assert len(sums) == 1
    line_total = _xpath(sums[0], "ram:LineTotalAmount/text()", namespaces=NS)
    assert line_total == ["1000.00"]
    tax_basis = _xpath(sums[0], "ram:TaxBasisTotalAmount/text()", namespaces=NS)
    assert tax_basis == ["1000.00"]
    tax_total = _xpath(sums[0], "ram:TaxTotalAmount/text()", namespaces=NS)
    assert tax_total == ["190.00"]
    grand = _xpath(sums[0], "ram:GrandTotalAmount/text()", namespaces=NS)
    assert grand == ["1190.00"]
    due = _xpath(sums[0], "ram:DuePayableAmount/text()", namespaces=NS)
    assert due == ["1190.00"]


def test_vat_breakdown():
    xml = build_cii_xml(MINIMAL_VALID)
    root = _parse(xml)
    tax_blocks = _xpath(root, "//ram:ApplicableHeaderTradeSettlement/ram:ApplicableTradeTax")
    assert len(tax_blocks) == 1
    assert _xpath(tax_blocks[0], "ram:CategoryCode/text()", namespaces=NS) == ["S"]
    assert _xpath(tax_blocks[0], "ram:RateApplicablePercent/text()", namespaces=NS) == ["19.00"]
    assert _xpath(tax_blocks[0], "ram:BasisAmount/text()", namespaces=NS) == ["1000.00"]
    assert _xpath(tax_blocks[0], "ram:CalculatedAmount/text()", namespaces=NS) == ["190.00"]


def test_currency_code():
    xml = build_cii_xml(MINIMAL_VALID)
    root = _parse(xml)
    assert _xpath(root, "//ram:InvoiceCurrencyCode/text()") == ["EUR"]


def test_zero_quantity_group_header():
    data = _copy(MINIMAL_VALID)
    data["items"] = [
        {"id": "1", "description": "Group", "quantity": 0, "unit": "C62", "unit_price": 0},
        {"id": "1.1", "description": "Sub-item", "quantity": 5, "unit": "HUR", "unit_price": 80.00},
    ]
    xml = build_cii_xml(data)
    root = _parse(xml)
    line_ids = _xpath(root, "//ram:AssociatedDocumentLineDocument/ram:LineID/text()")
    assert line_ids == ["1", "1.1"]
    line_totals = _xpath(root, "//ram:SpecifiedTradeSettlementLineMonetarySummation/ram:LineTotalAmount/text()")
    assert line_totals == ["0.00", "400.00"]


def test_allowances_and_charges():
    data = _copy(MINIMAL_VALID)
    data["allowances"] = [{"reason": "Discount", "amount": 50.00}]
    data["charges"] = [{"reason": "Shipping", "amount": 20.00}]
    xml = build_cii_xml(data)
    root = _parse(xml)
    # Net: 1000 - 50 + 20 = 970
    sums = _xpath(root, "//ram:SpecifiedTradeSettlementHeaderMonetarySummation")
    allowance_total = _xpath(sums[0], "ram:AllowanceTotalAmount/text()", namespaces=NS)
    assert allowance_total == ["50.00"]
    charge_total = _xpath(sums[0], "ram:ChargeTotalAmount/text()", namespaces=NS)
    assert charge_total == ["20.00"]
    tax_basis = _xpath(sums[0], "ram:TaxBasisTotalAmount/text()", namespaces=NS)
    assert tax_basis == ["970.00"]
    # VAT: 970 * 0.19 = 184.30
    tax_total = _xpath(sums[0], "ram:TaxTotalAmount/text()", namespaces=NS)
    assert tax_total == ["184.30"]
    grand = _xpath(sums[0], "ram:GrandTotalAmount/text()", namespaces=NS)
    assert grand == ["1154.30"]


def test_multiple_items_totals():
    data = _copy(MINIMAL_VALID)
    data["items"] = [
        {"id": "1", "description": "A", "quantity": 10, "unit": "HUR", "unit_price": 95.00},
        {"id": "2", "description": "B", "quantity": 40, "unit": "HUR", "unit_price": 110.00},
        {"id": "3", "description": "C", "quantity": 1, "unit": "C62", "unit_price": 250.00},
    ]
    xml = build_cii_xml(data)
    root = _parse(xml)
    sums = _xpath(root, "//ram:SpecifiedTradeSettlementHeaderMonetarySummation")
    # 950 + 4400 + 250 = 5600
    line_total = _xpath(sums[0], "ram:LineTotalAmount/text()", namespaces=NS)
    assert line_total == ["5600.00"]
```

**Step 2: Run tests to verify they fail**

Run: `cd /home/tobiasp/Projects/erechnung && source venv/bin/activate && python -m pytest tests/test_xml.py -v`
Expected: FAIL — `build_cii_xml` not found

**Step 3: Write the XML builder implementation**

Add to `zugferd.py` after the validation code:

```python
# --- Helpers ---

def _d(value) -> Decimal:
    """Convert to Decimal with 2-place rounding."""
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _fmt(d: Decimal) -> str:
    """Format Decimal to 2-place string."""
    return str(d.quantize(Decimal("0.01")))


def _date_102(iso_date: str) -> str:
    """Convert YYYY-MM-DD to YYYYMMDD (format 102)."""
    return iso_date.replace("-", "")


def _sub(parent, tag, text=None, **attribs):
    """Create a sub-element with optional text and attributes."""
    ns_prefix, local = tag.split(":")
    elem = etree.SubElement(parent, "{%s}%s" % (NS[ns_prefix], local))
    if text is not None:
        elem.text = str(text)
    for k, v in attribs.items():
        elem.set(k, v)
    return elem


# --- CII XML Builder ---

def build_cii_xml(data: dict) -> bytes:
    """Build CII XML from validated invoice JSON. Returns UTF-8 bytes."""
    root = etree.Element("{%s}CrossIndustryInvoice" % NS["rsm"], nsmap=NS)

    # --- ExchangedDocumentContext ---
    ctx = _sub(root, "rsm:ExchangedDocumentContext")
    guideline = _sub(ctx, "ram:GuidelineSpecifiedDocumentContextParameter")
    _sub(guideline, "ram:ID", PROFILE_ID)

    # --- ExchangedDocument ---
    doc = _sub(root, "rsm:ExchangedDocument")
    _sub(doc, "ram:ID", data["invoice_number"])
    _sub(doc, "ram:TypeCode", data["type"])
    dt = _sub(doc, "ram:IssueDateTime")
    _sub(dt, "udt:DateTimeString", _date_102(data["invoice_date"]), format="102")

    for note in data.get("notes", []):
        inc = _sub(doc, "ram:IncludedNote")
        _sub(inc, "ram:Content", note["text"])
        if "subject_code" in note:
            _sub(inc, "ram:SubjectCode", note["subject_code"])

    # --- SupplyChainTradeTransaction ---
    txn = _sub(root, "rsm:SupplyChainTradeTransaction")

    # Line items
    line_total_sum = Decimal("0")
    for item in data.get("items", []):
        li = _sub(txn, "ram:IncludedSupplyChainTradeLineItem")

        assoc = _sub(li, "ram:AssociatedDocumentLineDocument")
        _sub(assoc, "ram:LineID", item["id"])

        product = _sub(li, "ram:SpecifiedTradeProduct")
        if item.get("seller_item_id"):
            _sub(product, "ram:SellerAssignedID", item["seller_item_id"])
        _sub(product, "ram:Name", item["description"])
        if item.get("detail"):
            _sub(product, "ram:Description", item["detail"])

        agreement = _sub(li, "ram:SpecifiedLineTradeAgreement")
        net_price = _sub(agreement, "ram:NetPriceProductTradePrice")
        _sub(net_price, "ram:ChargeAmount", _fmt(_d(item["unit_price"])))

        delivery = _sub(li, "ram:SpecifiedLineTradeDelivery")
        _sub(delivery, "ram:BilledQuantity", str(item["quantity"]), unitCode=item["unit"])

        settlement = _sub(li, "ram:SpecifiedLineTradeSettlement")
        line_tax = _sub(settlement, "ram:ApplicableTradeTax")
        _sub(line_tax, "ram:TypeCode", "VAT")
        _sub(line_tax, "ram:CategoryCode", data["vat_category"])
        _sub(line_tax, "ram:RateApplicablePercent", _fmt(_d(data["vat_rate"])))

        line_net = _d(item["quantity"]) * _d(item["unit_price"])
        line_net = line_net.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        line_total_sum += line_net

        line_sum = _sub(settlement, "ram:SpecifiedTradeSettlementLineMonetarySummation")
        _sub(line_sum, "ram:LineTotalAmount", _fmt(line_net))

    # Header trade agreement (parties)
    agreement = _sub(txn, "ram:ApplicableHeaderTradeAgreement")

    if data.get("buyer_reference"):
        _sub(agreement, "ram:BuyerReference", data["buyer_reference"])

    _build_party(agreement, "ram:SellerTradeParty", data["seller"])
    _build_party(agreement, "ram:BuyerTradeParty", data["customer"])

    # References
    refs = data.get("references", {})
    if refs.get("purchase_order"):
        po = _sub(agreement, "ram:BuyerOrderReferencedDocument")
        _sub(po, "ram:IssuerAssignedID", refs["purchase_order"])
    if refs.get("contract"):
        ct = _sub(agreement, "ram:ContractReferencedDocument")
        _sub(ct, "ram:IssuerAssignedID", refs["contract"])
    if refs.get("project"):
        proj = _sub(agreement, "ram:SpecifiedProcuringProject")
        _sub(proj, "ram:ID", refs["project"])

    # Delivery
    hdr_delivery = _sub(txn, "ram:ApplicableHeaderTradeDelivery")
    dlv = data.get("delivery", {})
    if dlv.get("party_name"):
        ship_to = _sub(hdr_delivery, "ram:ShipToTradeParty")
        _sub(ship_to, "ram:Name", dlv["party_name"])
        if dlv.get("address"):
            addr = _sub(ship_to, "ram:PostalTradeAddress")
            _build_address_fields(addr, dlv["address"])
    if dlv.get("date"):
        event = _sub(hdr_delivery, "ram:ActualDeliverySupplyChainEvent")
        occ = _sub(event, "ram:OccurrenceDateTime")
        _sub(occ, "udt:DateTimeString", _date_102(dlv["date"]), format="102")

    # Settlement
    settle = _sub(txn, "ram:ApplicableHeaderTradeSettlement")

    pmt = data.get("payment", {})
    if pmt.get("payment_reference"):
        _sub(settle, "ram:PaymentReference", pmt["payment_reference"])

    _sub(settle, "ram:InvoiceCurrencyCode", data["currency"])

    # Payment means
    if pmt.get("means"):
        pm = _sub(settle, "ram:SpecifiedTradeSettlementPaymentMeans")
        _sub(pm, "ram:TypeCode", pmt["means"])
        if pmt.get("text"):
            _sub(pm, "ram:Information", pmt["text"])
        if pmt.get("iban"):
            account = _sub(pm, "ram:PayeePartyCreditorFinancialAccount")
            _sub(account, "ram:IBANID", pmt["iban"])
            if pmt.get("bank_name"):
                _sub(account, "ram:AccountName", pmt["bank_name"])
        if pmt.get("bic"):
            inst = _sub(pm, "ram:PayeeSpecifiedCreditorFinancialInstitution")
            _sub(inst, "ram:BICID", pmt["bic"])

    # Allowances and charges
    allowance_total = Decimal("0")
    for allow in data.get("allowances", []):
        ac = _sub(settle, "ram:SpecifiedTradeAllowanceCharge")
        _sub(ac, "ram:ChargeIndicator").append(_make_indicator(False))
        _sub(ac, "ram:ActualAmount", _fmt(_d(allow["amount"])))
        if allow.get("reason"):
            _sub(ac, "ram:Reason", allow["reason"])
        ac_tax = _sub(ac, "ram:CategoryTradeTax")
        _sub(ac_tax, "ram:TypeCode", "VAT")
        _sub(ac_tax, "ram:CategoryCode", data["vat_category"])
        _sub(ac_tax, "ram:RateApplicablePercent", _fmt(_d(data["vat_rate"])))
        allowance_total += _d(allow["amount"])

    charge_total = Decimal("0")
    for charge in data.get("charges", []):
        ac = _sub(settle, "ram:SpecifiedTradeAllowanceCharge")
        _sub(ac, "ram:ChargeIndicator").append(_make_indicator(True))
        _sub(ac, "ram:ActualAmount", _fmt(_d(charge["amount"])))
        if charge.get("reason"):
            _sub(ac, "ram:Reason", charge["reason"])
        ac_tax = _sub(ac, "ram:CategoryTradeTax")
        _sub(ac_tax, "ram:TypeCode", "VAT")
        _sub(ac_tax, "ram:CategoryCode", data["vat_category"])
        _sub(ac_tax, "ram:RateApplicablePercent", _fmt(_d(data["vat_rate"])))
        charge_total += _d(charge["amount"])

    # Tax breakdown
    tax_basis = line_total_sum - allowance_total + charge_total
    vat_amount = (tax_basis * _d(data["vat_rate"]) / Decimal("100")).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )

    tax_block = _sub(settle, "ram:ApplicableTradeTax")
    _sub(tax_block, "ram:CalculatedAmount", _fmt(vat_amount))
    _sub(tax_block, "ram:TypeCode", "VAT")
    _sub(tax_block, "ram:BasisAmount", _fmt(tax_basis))
    _sub(tax_block, "ram:CategoryCode", data["vat_category"])
    _sub(tax_block, "ram:RateApplicablePercent", _fmt(_d(data["vat_rate"])))

    # Payment terms
    if pmt.get("terms") or data.get("due_date"):
        terms = _sub(settle, "ram:SpecifiedTradePaymentTerms")
        if pmt.get("terms"):
            _sub(terms, "ram:Description", pmt["terms"])
        if data.get("due_date"):
            due_dt = _sub(terms, "ram:DueDateDateTime")
            _sub(due_dt, "udt:DateTimeString", _date_102(data["due_date"]), format="102")

    # Preceding invoice
    prec = refs.get("preceding_invoice", {})
    if prec.get("number"):
        inv_ref = _sub(settle, "ram:InvoiceReferencedDocument")
        _sub(inv_ref, "ram:IssuerAssignedID", prec["number"])
        if prec.get("date"):
            fmt_dt = _sub(inv_ref, "ram:FormattedIssueDateTime")
            _sub(fmt_dt, "qdt:DateTimeString", _date_102(prec["date"]), format="102")

    # Totals
    grand_total = tax_basis + vat_amount
    monetary = _sub(settle, "ram:SpecifiedTradeSettlementHeaderMonetarySummation")
    _sub(monetary, "ram:LineTotalAmount", _fmt(line_total_sum))
    _sub(monetary, "ram:ChargeTotalAmount", _fmt(charge_total))
    _sub(monetary, "ram:AllowanceTotalAmount", _fmt(allowance_total))
    _sub(monetary, "ram:TaxBasisTotalAmount", _fmt(tax_basis))
    _sub(monetary, "ram:TaxTotalAmount", _fmt(vat_amount), currencyID=data["currency"])
    _sub(monetary, "ram:GrandTotalAmount", _fmt(grand_total))
    _sub(monetary, "ram:DuePayableAmount", _fmt(grand_total))

    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", pretty_print=True)


def _make_indicator(value: bool):
    """Create udt:Indicator element."""
    elem = etree.Element("{%s}Indicator" % NS["udt"])
    elem.text = "true" if value else "false"
    return elem


def _build_address_fields(addr_elem, address: dict):
    """Add address sub-elements to a PostalTradeAddress element."""
    if address.get("postal_code"):
        _sub(addr_elem, "ram:PostcodeCode", address["postal_code"])
    if address.get("street"):
        _sub(addr_elem, "ram:LineOne", address["street"])
    if address.get("street2"):
        _sub(addr_elem, "ram:LineTwo", address["street2"])
    if address.get("city"):
        _sub(addr_elem, "ram:CityName", address["city"])
    _sub(addr_elem, "ram:CountryID", address["country"])


def _build_party(parent, tag, party: dict):
    """Build a SellerTradeParty or BuyerTradeParty element."""
    elem = _sub(parent, tag)
    _sub(elem, "ram:Name", party["name"])

    if party.get("trading_name") or party.get("legal_id"):
        legal = _sub(elem, "ram:SpecifiedLegalOrganization")
        if party.get("legal_id"):
            _sub(legal, "ram:ID", party["legal_id"])
        if party.get("trading_name"):
            _sub(legal, "ram:TradingBusinessName", party["trading_name"])

    if party.get("contact"):
        contact = _sub(elem, "ram:DefinedTradeContact")
        c = party["contact"]
        if c.get("name"):
            _sub(contact, "ram:PersonName", c["name"])
        if c.get("phone"):
            phone = _sub(contact, "ram:TelephoneUniversalCommunication")
            _sub(phone, "ram:CompleteNumber", c["phone"])
        if c.get("email"):
            email = _sub(contact, "ram:EmailURIUniversalCommunication")
            _sub(email, "ram:URIID", c["email"])

    addr = _sub(elem, "ram:PostalTradeAddress")
    _build_address_fields(addr, party["address"])

    if party.get("electronic_address"):
        ea = _sub(elem, "ram:URIUniversalCommunication")
        _sub(ea, "ram:URIID", party["electronic_address"]["id"],
             schemeID=party["electronic_address"].get("scheme", "EM"))

    if party.get("tax_number"):
        reg = _sub(elem, "ram:SpecifiedTaxRegistration")
        _sub(reg, "ram:ID", party["tax_number"], schemeID="FC")
    if party.get("vat_id"):
        reg = _sub(elem, "ram:SpecifiedTaxRegistration")
        _sub(reg, "ram:ID", party["vat_id"], schemeID="VA")
```

**Step 4: Run tests to verify they pass**

Run: `cd /home/tobiasp/Projects/erechnung && source venv/bin/activate && python -m pytest tests/test_xml.py -v`
Expected: All 17 tests PASS

**Step 5: Run all tests**

Run: `python -m pytest tests/ -v`
Expected: All 32 tests PASS

**Step 6: Commit**

```bash
git add zugferd.py tests/test_xml.py
git commit -m "feat: add CII XML generation with totals calculation"
```

---

### Task 4: CII XML generation — references, payment, delivery, notes

**Files:**
- Modify: `tests/test_xml.py`
- (No changes to `zugferd.py` needed — already implemented in Task 3)

**Step 1: Write additional tests for optional fields**

Append to `tests/test_xml.py`:

```python
def test_notes():
    data = _copy(MINIMAL_VALID)
    data["notes"] = [
        {"text": "Note one"},
        {"text": "Note two", "subject_code": "REG"},
    ]
    xml = build_cii_xml(data)
    root = _parse(xml)
    notes = _xpath(root, "//rsm:ExchangedDocument/ram:IncludedNote")
    assert len(notes) == 2
    assert _xpath(notes[1], "ram:SubjectCode/text()", namespaces=NS) == ["REG"]


def test_buyer_reference():
    data = _copy(MINIMAL_VALID)
    data["buyer_reference"] = "LEITWEG-123"
    xml = build_cii_xml(data)
    root = _parse(xml)
    assert _xpath(root, "//ram:BuyerReference/text()") == ["LEITWEG-123"]


def test_purchase_order_reference():
    data = _copy(MINIMAL_VALID)
    data["references"] = {"purchase_order": "PO-001"}
    xml = build_cii_xml(data)
    root = _parse(xml)
    assert _xpath(root, "//ram:BuyerOrderReferencedDocument/ram:IssuerAssignedID/text()") == ["PO-001"]


def test_contract_reference():
    data = _copy(MINIMAL_VALID)
    data["references"] = {"contract": "CT-001"}
    xml = build_cii_xml(data)
    root = _parse(xml)
    assert _xpath(root, "//ram:ContractReferencedDocument/ram:IssuerAssignedID/text()") == ["CT-001"]


def test_project_reference():
    data = _copy(MINIMAL_VALID)
    data["references"] = {"project": "PRJ-42"}
    xml = build_cii_xml(data)
    root = _parse(xml)
    assert _xpath(root, "//ram:SpecifiedProcuringProject/ram:ID/text()") == ["PRJ-42"]


def test_preceding_invoice():
    data = _copy(MINIMAL_VALID)
    data["references"] = {"preceding_invoice": {"number": "RE-000", "date": "2025-12-01"}}
    xml = build_cii_xml(data)
    root = _parse(xml)
    assert _xpath(root, "//ram:InvoiceReferencedDocument/ram:IssuerAssignedID/text()") == ["RE-000"]


def test_payment_means():
    data = _copy(MINIMAL_VALID)
    data["payment"] = {"means": "58", "iban": "DE89370400440532013000", "bic": "COBADEFFXXX"}
    xml = build_cii_xml(data)
    root = _parse(xml)
    assert _xpath(root, "//ram:SpecifiedTradeSettlementPaymentMeans/ram:TypeCode/text()") == ["58"]
    assert _xpath(root, "//ram:PayeePartyCreditorFinancialAccount/ram:IBANID/text()") == ["DE89370400440532013000"]
    assert _xpath(root, "//ram:PayeeSpecifiedCreditorFinancialInstitution/ram:BICID/text()") == ["COBADEFFXXX"]


def test_payment_terms_and_due_date():
    data = _copy(MINIMAL_VALID)
    data["payment"] = {"means": "58", "iban": "DE00000000", "terms": "Net 30 days"}
    data["due_date"] = "2026-02-15"
    xml = build_cii_xml(data)
    root = _parse(xml)
    assert _xpath(root, "//ram:SpecifiedTradePaymentTerms/ram:Description/text()") == ["Net 30 days"]
    assert _xpath(root, "//ram:SpecifiedTradePaymentTerms/ram:DueDateDateTime/udt:DateTimeString/text()") == ["20260215"]


def test_delivery_info():
    data = _copy(MINIMAL_VALID)
    data["delivery"] = {
        "party_name": "Warehouse",
        "date": "2026-01-10",
        "address": {"street": "Dock 5", "city": "Hamburg", "postal_code": "20095", "country": "DE"},
    }
    xml = build_cii_xml(data)
    root = _parse(xml)
    assert _xpath(root, "//ram:ShipToTradeParty/ram:Name/text()") == ["Warehouse"]
    assert _xpath(root, "//ram:ActualDeliverySupplyChainEvent/ram:OccurrenceDateTime/udt:DateTimeString/text()") == ["20260110"]


def test_seller_contact():
    data = _copy(MINIMAL_VALID)
    data["seller"]["contact"] = {"name": "Max", "phone": "+49 30 123", "email": "max@test.de"}
    xml = build_cii_xml(data)
    root = _parse(xml)
    assert _xpath(root, "//ram:SellerTradeParty/ram:DefinedTradeContact/ram:PersonName/text()") == ["Max"]


def test_item_detail_and_seller_id():
    data = _copy(MINIMAL_VALID)
    data["items"][0]["detail"] = "Detailed description"
    data["items"][0]["seller_item_id"] = "SKU-001"
    xml = build_cii_xml(data)
    root = _parse(xml)
    assert _xpath(root, "//ram:SpecifiedTradeProduct/ram:Description/text()") == ["Detailed description"]
    assert _xpath(root, "//ram:SpecifiedTradeProduct/ram:SellerAssignedID/text()") == ["SKU-001"]
```

**Step 2: Run tests**

Run: `cd /home/tobiasp/Projects/erechnung && source venv/bin/activate && python -m pytest tests/test_xml.py -v`
Expected: All tests PASS (implementation already covers these)

**Step 3: Commit**

```bash
git add tests/test_xml.py
git commit -m "test: add coverage for references, payment, delivery, notes"
```

---

### Task 5: PDF embedding and CLI

**Files:**
- Create: `tests/test_cli.py`
- Create: `tests/fixtures/sample.pdf` (generated in test setup)
- Modify: `zugferd.py` (add CLI main)

**Step 1: Write the failing tests**

```python
# tests/test_cli.py
import json
import subprocess
import sys
from pathlib import Path

import pytest
from facturx import generate_from_binary

FIXTURES = Path(__file__).parent / "fixtures"
SAMPLE_PDF = FIXTURES / "sample.pdf"
PROJECT_ROOT = Path(__file__).parent.parent
ZUGFERD_PY = PROJECT_ROOT / "zugferd.py"

MINIMAL_VALID = {
    "invoice_number": "RE-001",
    "invoice_date": "2026-01-15",
    "type": "380",
    "currency": "EUR",
    "vat_rate": 19.0,
    "vat_category": "S",
    "seller": {
        "name": "Seller GmbH",
        "vat_id": "DE123456789",
        "address": {"street": "Str 1", "city": "Berlin", "postal_code": "10115", "country": "DE"},
    },
    "customer": {
        "name": "Buyer AG",
        "address": {"street": "Str 2", "city": "Munich", "postal_code": "80331", "country": "DE"},
    },
    "items": [
        {"id": "1", "description": "Service", "quantity": 10, "unit": "HUR", "unit_price": 100.00},
    ],
}


@pytest.fixture(scope="session", autouse=True)
def create_sample_pdf():
    """Create a minimal valid PDF for testing."""
    FIXTURES.mkdir(exist_ok=True)
    if not SAMPLE_PDF.exists():
        # Minimal valid PDF
        pdf_content = (
            b"%PDF-1.4\n"
            b"1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
            b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
            b"3 0 obj<</Type/Page/MediaBox[0 0 612 792]/Parent 2 0 R>>endobj\n"
            b"xref\n0 4\n"
            b"0000000000 65535 f \n"
            b"0000000009 00000 n \n"
            b"0000000058 00000 n \n"
            b"0000000115 00000 n \n"
            b"trailer<</Size 4/Root 1 0 R>>\nstartxref\n190\n%%EOF"
        )
        SAMPLE_PDF.write_bytes(pdf_content)


def _run(args, input_json=None, tmp_path=None):
    """Run zugferd.py as a subprocess."""
    cmd = [sys.executable, str(ZUGFERD_PY)] + args
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    return result


def test_cli_success(tmp_path):
    json_file = tmp_path / "invoice.json"
    json_file.write_text(json.dumps(MINIMAL_VALID))
    out_pdf = tmp_path / "output.pdf"

    result = _run([str(json_file), str(SAMPLE_PDF), "-o", str(out_pdf)])
    assert result.returncode == 0, f"stderr: {result.stderr}"
    assert out_pdf.exists()
    assert out_pdf.stat().st_size > 0
    assert "ZUGFeRD invoice written" in result.stdout


def test_cli_default_output_name(tmp_path):
    json_file = tmp_path / "invoice.json"
    json_file.write_text(json.dumps(MINIMAL_VALID))
    # Copy sample PDF to tmp so default output goes there
    pdf_copy = tmp_path / "myinvoice.pdf"
    pdf_copy.write_bytes(SAMPLE_PDF.read_bytes())

    result = _run([str(json_file), str(pdf_copy)])
    assert result.returncode == 0, f"stderr: {result.stderr}"
    expected_out = tmp_path / "myinvoice_zugferd.pdf"
    assert expected_out.exists()


def test_cli_missing_json(tmp_path):
    result = _run([str(tmp_path / "nonexistent.json"), str(SAMPLE_PDF)])
    assert result.returncode == 1
    assert "not found" in result.stderr.lower() or "error" in result.stderr.lower()


def test_cli_missing_pdf(tmp_path):
    json_file = tmp_path / "invoice.json"
    json_file.write_text(json.dumps(MINIMAL_VALID))
    result = _run([str(json_file), str(tmp_path / "nonexistent.pdf")])
    assert result.returncode == 1


def test_cli_invalid_json(tmp_path):
    json_file = tmp_path / "bad.json"
    json_file.write_text("{invalid json")
    result = _run([str(json_file), str(SAMPLE_PDF)])
    assert result.returncode == 1


def test_cli_validation_errors(tmp_path):
    json_file = tmp_path / "invoice.json"
    bad_data = {"invoice_number": "RE-001"}  # missing almost everything
    json_file.write_text(json.dumps(bad_data))
    result = _run([str(json_file), str(SAMPLE_PDF)])
    assert result.returncode == 1
    assert "ERROR" in result.stderr
```

**Step 2: Run tests to verify they fail**

Run: `cd /home/tobiasp/Projects/erechnung && source venv/bin/activate && python -m pytest tests/test_cli.py -v`
Expected: FAIL — no CLI entry point

**Step 3: Write the CLI and embedding code**

Add to the end of `zugferd.py`:

```python
# --- PDF Embedding ---

def embed_zugferd(pdf_bytes: bytes, xml_bytes: bytes) -> bytes:
    """Embed CII XML into PDF, producing ZUGFeRD PDF/A-3."""
    return generate_from_binary(
        pdf_bytes,
        xml_bytes,
        flavor="factur-x",
        level="en16931",
    )


# --- CLI ---

def main():
    parser = argparse.ArgumentParser(
        description="Create a ZUGFeRD EN 16931 (COMFORT) invoice from JSON + PDF."
    )
    parser.add_argument("json_file", help="Path to invoice JSON file")
    parser.add_argument("pdf_file", help="Path to input PDF file")
    parser.add_argument("-o", "--output", help="Output PDF path (default: <input>_zugferd.pdf)")
    args = parser.parse_args()

    json_path = Path(args.json_file)
    pdf_path = Path(args.pdf_file)

    # Check files exist
    if not json_path.exists():
        print(f"ERROR: JSON file not found: {json_path}", file=sys.stderr)
        sys.exit(1)
    if not pdf_path.exists():
        print(f"ERROR: PDF file not found: {pdf_path}", file=sys.stderr)
        sys.exit(1)

    # Parse JSON
    try:
        data = json.loads(json_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        print(f"ERROR: Invalid JSON: {e}", file=sys.stderr)
        sys.exit(1)

    # Strip metadata keys
    data.pop("_comment", None)
    data.pop("_codes", None)

    # Validate
    errors, warnings = validate_invoice(data)
    for w in warnings:
        print(w, file=sys.stderr)
    if errors:
        for e in errors:
            print(e, file=sys.stderr)
        sys.exit(1)

    # Build XML
    xml_bytes = build_cii_xml(data)

    # Read PDF
    pdf_bytes = pdf_path.read_bytes()

    # Embed
    try:
        result_pdf = embed_zugferd(pdf_bytes, xml_bytes)
    except Exception as e:
        print(f"ERROR: Failed to embed ZUGFeRD XML into PDF: {e}", file=sys.stderr)
        sys.exit(1)

    # Write output
    if args.output:
        out_path = Path(args.output)
    else:
        out_path = pdf_path.with_name(f"{pdf_path.stem}_zugferd.pdf")

    try:
        out_path.write_bytes(result_pdf)
    except OSError as e:
        print(f"ERROR: Cannot write output file: {e}", file=sys.stderr)
        sys.exit(1)

    # Summary
    line_total = sum(
        _d(it["quantity"]) * _d(it["unit_price"])
        for it in data["items"]
        if isinstance(it.get("quantity"), (int, float)) and it["quantity"] > 0
    )
    allowances = sum(_d(a["amount"]) for a in data.get("allowances", []))
    charges = sum(_d(c["amount"]) for c in data.get("charges", []))
    tax_basis = line_total - allowances + charges
    vat = (tax_basis * _d(data["vat_rate"]) / Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    total = tax_basis + vat

    item_count = len(data["items"])
    currency = data["currency"]
    print(f"ZUGFeRD invoice written to {out_path}")
    print(f"  Lines: {item_count} | Net: {_fmt(tax_basis)} {currency} | VAT: {_fmt(vat)} {currency} | Total: {_fmt(total)} {currency}")


if __name__ == "__main__":
    main()
```

**Step 4: Run tests to verify they pass**

Run: `cd /home/tobiasp/Projects/erechnung && source venv/bin/activate && python -m pytest tests/test_cli.py -v`
Expected: All 6 CLI tests PASS

**Step 5: Run ALL tests**

Run: `python -m pytest tests/ -v`
Expected: All tests PASS (validation + xml + cli)

**Step 6: Commit**

```bash
git add zugferd.py tests/test_cli.py tests/fixtures/
git commit -m "feat: add PDF embedding and CLI entry point"
```

---

### Task 6: End-to-end test with template.json

**Files:**
- Create: `tests/test_e2e.py`

**Step 1: Write end-to-end test**

```python
# tests/test_e2e.py
import json
from pathlib import Path

import pytest
from lxml import etree
from zugferd import validate_invoice, build_cii_xml, embed_zugferd, NS

TEMPLATE = Path(__file__).parent.parent / "template.json"
SAMPLE_PDF = Path(__file__).parent / "fixtures" / "sample.pdf"


def test_template_validates():
    data = json.loads(TEMPLATE.read_text())
    data.pop("_comment", None)
    data.pop("_codes", None)
    errors, warnings = validate_invoice(data)
    assert errors == [], f"Template has validation errors: {errors}"


def test_template_generates_valid_xml():
    data = json.loads(TEMPLATE.read_text())
    data.pop("_comment", None)
    data.pop("_codes", None)
    xml = build_cii_xml(data)
    root = etree.fromstring(xml)

    # Verify key structure
    assert root.tag == "{%s}CrossIndustryInvoice" % NS["rsm"]

    # 6 line items from template
    line_ids = root.xpath("//ram:AssociatedDocumentLineDocument/ram:LineID/text()", namespaces=NS)
    assert line_ids == ["1", "1.1", "1.2", "1.3", "2", "3"]

    # Seller
    assert root.xpath("//ram:SellerTradeParty/ram:Name/text()", namespaces=NS) == ["Musterfirma GmbH"]

    # Customer (not buyer)
    assert root.xpath("//ram:BuyerTradeParty/ram:Name/text()", namespaces=NS) == ["Beispiel AG"]

    # Totals: 0 + 950 + 4400 + 720 + 250 + 800 = 7120 - 100 + 50 = 7070
    sums = root.xpath("//ram:SpecifiedTradeSettlementHeaderMonetarySummation", namespaces=NS)
    line_total = root.xpath("//ram:SpecifiedTradeSettlementHeaderMonetarySummation/ram:LineTotalAmount/text()", namespaces=NS)
    assert line_total == ["7120.00"]
    tax_basis = root.xpath("//ram:SpecifiedTradeSettlementHeaderMonetarySummation/ram:TaxBasisTotalAmount/text()", namespaces=NS)
    assert tax_basis == ["7070.00"]


def test_template_embeds_into_pdf():
    data = json.loads(TEMPLATE.read_text())
    data.pop("_comment", None)
    data.pop("_codes", None)
    xml = build_cii_xml(data)
    pdf_bytes = SAMPLE_PDF.read_bytes()
    result = embed_zugferd(pdf_bytes, xml)
    assert len(result) > len(pdf_bytes)
    # Result should be valid PDF
    assert result[:5] == b"%PDF-"
```

**Step 2: Run tests**

Run: `cd /home/tobiasp/Projects/erechnung && source venv/bin/activate && python -m pytest tests/test_e2e.py -v`
Expected: All 3 PASS

**Step 3: Run full suite**

Run: `python -m pytest tests/ -v`
Expected: ALL tests PASS

**Step 4: Commit**

```bash
git add tests/test_e2e.py
git commit -m "test: add end-to-end test with template.json"
```

---

### Task 7: Manual smoke test

**Step 1: Run the tool with the template**

Run:
```bash
cd /home/tobiasp/Projects/erechnung && source venv/bin/activate
python zugferd.py template.json tests/fixtures/sample.pdf -o test_output.pdf
```

Expected output:
```
WARNING: due_date missing — recommended for EN 16931
ZUGFeRD invoice written to test_output.pdf
  Lines: 6 | Net: 7070.00 EUR | VAT: 1343.30 EUR | Total: 8413.30 EUR
```

Wait — template.json has `due_date`, so no warning expected. Verify the actual output matches expected totals.

**Step 2: Verify output exists**

Run: `ls -la test_output.pdf`
Expected: File exists, size > 0

**Step 3: Clean up test output**

Run: `rm test_output.pdf`

**Step 4: Final commit**

```bash
git add -A
git commit -m "chore: project complete — ZUGFeRD EN 16931 creator"
```
