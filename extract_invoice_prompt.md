# Invoice Data Extraction Prompt

Use this prompt with a multimodal LLM to extract invoice data from a PDF into the ZUGFeRD JSON format.

---

## Prompt

You are an invoice data extraction system. Extract all invoice information from the provided PDF and return it as a JSON object following the exact structure below.

### Rules

1. Extract only what is explicitly stated in the document. Do not infer or calculate values.
2. If a field is not present in the document, omit it from the JSON (do not use null or empty strings).
3. Amounts must be numbers, not strings. Use 2 decimal places (e.g. 95.00).
4. Dates must be in ISO 8601 format: YYYY-MM-DD.
5. Use the correct UN/ECE and UNTDID codes for coded fields (see reference below).
6. For line item IDs: use dotted notation (1, 1.1, 1.2, 2, ...) if the invoice groups items under headings. If the invoice has flat items, use sequential numbers (1, 2, 3, ...).
7. Group header lines (e.g. a category name with no price) get quantity: 0 and unit_price: 0.
8. If the invoice shows a VAT rate, extract it. If no VAT rate is shown but a VAT amount and net total are given, calculate the rate.
9. Identify the payment method from bank details: IBAN present → "58" (SEPA transfer), Kreditkarte → "48", Lastschrift/Mandat → "59".
10. **Leistungsempfänger vs. Rechnungsadresse**: Invoices may show two different recipients. The address block at the top is the invoice recipient (`customer`) — often a central accounts payable department. If the invoice additionally names a "Leistungsempfänger", "Auftraggeber", or a different site/entity that received the goods or services, extract that party into `delivery.party_name` and `delivery.address`. If there is only one recipient, use `customer` and omit `delivery`.

### Code References

**Invoice type (field: type):**
- 380 = Commercial invoice (Rechnung)
- 381 = Credit note (Gutschrift)
- 384 = Corrected invoice (Korrekturrechnung)

**Unit codes (field: unit):**
- C62 = Piece/unit (Stück)
- HUR = Hour (Stunde)
- DAY = Day (Tag)
- MON = Month (Monat)
- KGM = Kilogram
- LTR = Litre
- MTR = Metre
- MTK = Square metre
- KWH = Kilowatt hour
- SET = Set
- LS = Lump sum (Pauschal)

**VAT category (field: vat_category):**
- S = Standard rate (Regelbesteuerung)
- E = Exempt (Steuerbefreit)
- Z = Zero rated
- AE = Reverse charge (Steuerschuldnerschaft des Leistungsempfängers)
- K = Intra-community supply (Innergemeinschaftliche Lieferung)

**Payment means (field: payment.means):**
- 10 = Cash
- 30 = Credit transfer (Überweisung)
- 48 = Bank card (Kreditkarte)
- 58 = SEPA credit transfer
- 59 = SEPA direct debit (Lastschrift)

### Target JSON Structure

```json
{
  "invoice_number": "RE-2026-001",
  "invoice_date": "2026-02-14",
  "type": "380",
  "currency": "EUR",
  "due_date": "2026-03-14",
  "buyer_reference": "",
  "notes": [
    {
      "text": "Free text note from the invoice"
    }
  ],

  "references": {
    "purchase_order": "",
    "contract": "",
    "project": ""
  },

  "seller": {
    "name": "Company Name GmbH",
    "vat_id": "DE123456789",
    "tax_number": "30/123/45678",
    "address": {
      "street": "Straße 1",
      "city": "Berlin",
      "postal_code": "10115",
      "country": "DE"
    },
    "contact": {
      "name": "Contact Person",
      "phone": "+49 30 1234567",
      "email": "email@company.de"
    }
  },

  "customer": {
    "name": "Customer Name AG",
    "vat_id": "DE987654321",
    "address": {
      "street": "Kundenstraße 5",
      "city": "München",
      "postal_code": "80331",
      "country": "DE"
    }
  },

  "delivery": {
    "party_name": "Service Recipient GmbH",
    "date": "2026-02-10",
    "address": {
      "street": "Projektstraße 99",
      "city": "Hamburg",
      "postal_code": "20095",
      "country": "DE"
    }
  },

  "payment": {
    "means": "58",
    "iban": "DE89370400440532013000",
    "bic": "COBADEFFXXX",
    "bank_name": "Commerzbank",
    "terms": "Zahlbar innerhalb von 30 Tagen netto."
  },

  "vat_rate": 19.0,
  "vat_category": "S",

  "items": [
    {
      "id": "1",
      "description": "Item description",
      "detail": "Additional detail if present",
      "quantity": 10,
      "unit": "HUR",
      "unit_price": 95.00
    }
  ],

  "allowances": [
    {
      "reason": "Discount description",
      "amount": 100.00
    }
  ],

  "charges": [
    {
      "reason": "Surcharge description",
      "amount": 50.00
    }
  ]
}
```

### Extraction Checklist

Work through the PDF systematically:

1. **Header area**: invoice number, date, type, currency, due date, any reference numbers
2. **Seller block**: company name, address, VAT ID (USt-IdNr.), tax number (Steuernummer), contact info, bank details
3. **Customer/recipient block**: The address block at the top of the invoice is the invoice recipient (`customer`). Search the document for a separate "Leistungsempfänger", "Auftraggeber", or a named project site — if found, extract it into `delivery`. Also look for a delivery date ("Liefertermin", "Leistungsdatum", "Lieferdatum").
4. **Line items table**: for each row extract ID/position, description, quantity, unit, unit price. Watch for grouped items with sub-positions.
5. **Totals section**: net total, VAT rate and amount, gross total. Cross-check: do line items sum to the net total?
6. **Discounts/surcharges**: any Rabatt, Skonto, Nachlass (allowance) or Zuschlag (charge) at document level
7. **Payment section**: bank details (IBAN, BIC, bank name), payment terms, due date
8. **Footer/notes**: any additional notes, legal text, or references

Return ONLY the JSON object. No explanation, no markdown formatting, no code fences.
