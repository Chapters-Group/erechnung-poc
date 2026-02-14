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
