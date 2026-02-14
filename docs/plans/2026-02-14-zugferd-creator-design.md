# ZUGFeRD Creator — Design

## Overview

A CLI tool (`zugferd.py`) that takes a JSON invoice file and an existing PDF, generates ZUGFeRD EN 16931 (COMFORT) CII XML from the JSON, and embeds it into the PDF as a valid ZUGFeRD/Factur-X invoice.

## Usage

```
python zugferd.py invoice.json input.pdf -o output.pdf
```

If `-o` is omitted, output defaults to `input_zugferd.pdf`.

## Architecture

Single Python file, three stages:

```
invoice.json + invoice.pdf
        |
        v
  1. Validate JSON — check mandatory fields, types, formats
        |
        v
  2. Build CII XML — map JSON to CII elements, calculate totals
        |
        v
  3. Embed into PDF — factur-x converts to PDF/A-3 + attaches XML
        |
        v
    output.pdf (ZUGFeRD)
```

**Dependency:** `factur-x` (brings `lxml` and `pypdf`).

## Stage 1: JSON Validation

### Mandatory fields (EN 16931)

- Top level: `invoice_number`, `invoice_date`, `type`, `currency`
- `seller.name`, `seller.address.country`
- `seller.vat_id` or `seller.tax_number` (at least one, per BR-CO-09)
- `customer.name`, `customer.address.country`
- `items` with at least one item where quantity > 0
- `vat_rate`, `vat_category`

### Type and format checks

- Dates match `YYYY-MM-DD`
- `quantity` and `unit_price` are numbers
- `vat_rate` is a number between 0 and 100
- `type` is a valid UNTDID 1001 code (380, 381, 384, ...)
- `currency` is a 3-letter string
- `country` is a 2-letter string

### Warnings (non-blocking)

- Missing `payment` section
- Missing `due_date`
- Items with quantity 0 not followed by sub-items

All errors are collected and printed at once before exiting. Example:

```
ERROR: seller.vat_id or seller.tax_number required (EN 16931 BR-CO-09)
ERROR: items[2].unit_price must be a number, got string
WARNING: payment section missing
```

## Stage 2: CII XML Generation

### Automatic calculations

- Line net amount = quantity * unit_price (per item where quantity > 0)
- Sum of line net amounts
- Allowance/charge totals
- Tax basis = line total - allowances + charges
- VAT amount = tax basis * vat_rate / 100
- Grand total = tax basis + VAT amount
- Amount due = grand total

### XML structure mapping

**ExchangedDocumentContext:**
- Specification identifier: `urn:cen.eu:en16931:2017#conformant#urn:factur-x.eu:1p0:comfort`

**ExchangedDocument:**
- `invoice_number` -> `ram:ID`
- `invoice_date` -> `ram:IssueDateTime`
- `type` -> `ram:TypeCode`
- `notes[]` -> `ram:IncludedNote`

**SupplyChainTradeTransaction:**

Parties:
- `seller` -> `SellerTradeParty` (Name, PostalTradeAddress, SpecifiedTaxRegistration with VA/FC schemes, DefinedTradeContact)
- `customer` -> `BuyerTradeParty` (same sub-structure)
- `delivery` -> `ShipToTradeParty` + `ActualDeliverySupplyChainEvent`

Line items (each `IncludedSupplyChainTradeLineItem`):
- `id` -> `LineID`
- `description` -> `SpecifiedTradeProduct/Name`
- `detail` -> `SpecifiedTradeProduct/Description`
- `quantity` + `unit` -> `BilledQuantity[@unitCode]`
- `unit_price` -> `NetPriceProductTradePrice/ChargeAmount`
- Calculated line total -> `LineTotalAmount`
- Document-level `vat_rate` + `vat_category` applied per line

Items with quantity 0 (group headers) are valid line items with LineTotalAmount 0.00.

References:
- `references.purchase_order` -> `BuyerOrderReferencedDocument`
- `references.contract` -> `ContractReferencedDocument`
- `references.project` -> `SpecifiedProcuringProject`
- `references.preceding_invoice` -> `InvoiceReferencedDocument`
- `buyer_reference` -> `BuyerReference`

Payment:
- `payment.means` -> `SpecifiedTradeSettlementPaymentMeans/TypeCode`
- `payment.iban` -> `PayeePartyCreditorFinancialAccount/IBANID`
- `payment.bic` -> `PayeeSpecifiedCreditorFinancialInstitution/BICID`
- `payment.terms` -> `SpecifiedTradePaymentTerms/Description`
- `due_date` -> `SpecifiedTradePaymentTerms/DueDateDateTime`

Allowances/charges:
- `allowances[]` -> `SpecifiedTradeAllowanceCharge` (ChargeIndicator=false)
- `charges[]` -> `SpecifiedTradeAllowanceCharge` (ChargeIndicator=true)
- Document-level `vat_rate` and `vat_category` applied to each

Totals (BG-22, all calculated):
- `LineTotalAmount`, `AllowanceTotalAmount`, `ChargeTotalAmount`
- `TaxBasisTotalAmount`, `TaxTotalAmount`, `GrandTotalAmount`, `DuePayableAmount`

## Stage 3: PDF Embedding

- `factur-x.generate_from_binary()` with input PDF bytes and CII XML string
- Flavor: `FACTURX_COMFORT`
- Library handles PDF/A-3 conversion, XMP metadata, XML attachment as `factur-x.xml`

## Error Handling

| Stage | Error | Behavior |
|-------|-------|----------|
| Input | JSON not found or invalid | Exit with parse error |
| Input | PDF not found | Exit with path error |
| Validation | Mandatory fields missing | Print all errors, exit |
| Validation | Type/format errors | Collect all, print all, exit |
| XML generation | Unexpected data | Exit with field path |
| PDF embedding | Corrupt PDF | Exit with library error |
| Output | Can't write file | Exit with permission error |

Exit codes: 0 = success, 1 = error. Errors to stderr, success to stdout.

Success output:
```
ZUGFeRD invoice written to output.pdf
  Lines: 6 | Net: 6,120.00 EUR | VAT: 1,153.80 EUR | Total: 7,273.80 EUR
```
