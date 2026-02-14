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


def _xpath(root, path, **kwargs):
    if "namespaces" not in kwargs:
        kwargs["namespaces"] = NS
    return root.xpath(path, **kwargs)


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
    sums = _xpath(root, "//ram:SpecifiedTradeSettlementHeaderMonetarySummation")
    allowance_total = _xpath(sums[0], "ram:AllowanceTotalAmount/text()", namespaces=NS)
    assert allowance_total == ["50.00"]
    charge_total = _xpath(sums[0], "ram:ChargeTotalAmount/text()", namespaces=NS)
    assert charge_total == ["20.00"]
    tax_basis = _xpath(sums[0], "ram:TaxBasisTotalAmount/text()", namespaces=NS)
    assert tax_basis == ["970.00"]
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
    line_total = _xpath(sums[0], "ram:LineTotalAmount/text()", namespaces=NS)
    assert line_total == ["5600.00"]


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
