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
        project_name = refs.get("project_name", refs["project"])
        _sub(proj, "ram:Name", project_name)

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

    # Compute allowance and charge totals (needed for tax calculation)
    allowance_total = Decimal("0")
    for allow in data.get("allowances", []):
        allowance_total += _d(allow["amount"])

    charge_total = Decimal("0")
    for charge in data.get("charges", []):
        charge_total += _d(charge["amount"])

    # Tax breakdown (XSD requires ApplicableTradeTax before SpecifiedTradeAllowanceCharge)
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

    # Allowances and charges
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

    # Payment terms
    if pmt.get("terms") or data.get("due_date"):
        terms = _sub(settle, "ram:SpecifiedTradePaymentTerms")
        if pmt.get("terms"):
            _sub(terms, "ram:Description", pmt["terms"])
        if data.get("due_date"):
            due_dt = _sub(terms, "ram:DueDateDateTime")
            _sub(due_dt, "udt:DateTimeString", _date_102(data["due_date"]), format="102")

    # Totals (XSD requires MonetarySummation before InvoiceReferencedDocument)
    grand_total = tax_basis + vat_amount
    monetary = _sub(settle, "ram:SpecifiedTradeSettlementHeaderMonetarySummation")
    _sub(monetary, "ram:LineTotalAmount", _fmt(line_total_sum))
    _sub(monetary, "ram:ChargeTotalAmount", _fmt(charge_total))
    _sub(monetary, "ram:AllowanceTotalAmount", _fmt(allowance_total))
    _sub(monetary, "ram:TaxBasisTotalAmount", _fmt(tax_basis))
    _sub(monetary, "ram:TaxTotalAmount", _fmt(vat_amount), currencyID=data["currency"])
    _sub(monetary, "ram:GrandTotalAmount", _fmt(grand_total))
    _sub(monetary, "ram:DuePayableAmount", _fmt(grand_total))

    # Preceding invoice (InvoiceReferencedDocument comes after MonetarySummation per XSD)
    prec = refs.get("preceding_invoice", {})
    if prec.get("number"):
        inv_ref = _sub(settle, "ram:InvoiceReferencedDocument")
        _sub(inv_ref, "ram:IssuerAssignedID", prec["number"])
        if prec.get("date"):
            fmt_dt = _sub(inv_ref, "ram:FormattedIssueDateTime")
            _sub(fmt_dt, "qdt:DateTimeString", _date_102(prec["date"]), format="102")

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
