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
