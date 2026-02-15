# erechnung

A command-line tool for creating [ZUGFeRD](https://www.ferd-net.de/standards/what-is-zugferd/index.html)-compliant electronic invoices (e-invoices). It takes invoice data as JSON and embeds structured CII XML into an existing PDF, producing a machine-readable PDF/A-3 file conforming to the **EN 16931 COMFORT profile**.

## Features

- **EN 16931 compliant** -- generates Cross-Industry Invoice (CII) XML at the COMFORT profile level
- **PDF/A-3 output** -- embeds XML into PDF using the [factur-x](https://github.com/akretion/factur-x) library
- **Input validation** -- checks mandatory fields, formats, and code values before generation
- **Precise arithmetic** -- uses Python `Decimal` for all monetary calculations
- **Flexible data model** -- supports line items, allowances, charges, delivery info, payment details, references, and notes
- **AI-assisted data entry** -- includes an LLM prompt for extracting invoice data from PDF scans

## Quick start

```bash
# Clone and set up
git clone https://github.com/<owner>/erechnung.git
cd erechnung
python -m venv venv
source venv/bin/activate   # Windows: venv\Scripts\activate
pip install -r requirements.txt

# Create a ZUGFeRD PDF
python zugferd.py invoice.json invoice.pdf
```

The output file is written to `invoice_zugferd.pdf` (or specify `-o path`).

## Usage

```
python zugferd.py <json_file> <pdf_file> [-o <output_file>]
```

| Argument | Description |
|----------|-------------|
| `json_file` | Invoice data in JSON format (see below) |
| `pdf_file` | Existing PDF to embed the XML into |
| `-o, --output` | Output path (default: `<pdf_file>_zugferd.pdf`) |

On success the tool prints a summary:

```
ZUGFeRD invoice written to invoice_zugferd.pdf
  Lines: 5 | Net: 6100.00 EUR | VAT: 1159.00 EUR | Total: 7259.00 EUR
```

## Invoice JSON format

Use `template.json` as a starting point. The key fields are:

| Field | Required | Description |
|-------|----------|-------------|
| `invoice_number` | yes | Invoice identifier |
| `invoice_date` | yes | Date in `YYYY-MM-DD` format |
| `type` | yes | UNTDID 1001 code (`380` = invoice, `381` = credit note) |
| `currency` | yes | ISO 4217 code (e.g. `EUR`, `USD`) |
| `vat_rate` | yes | VAT percentage (e.g. `19.0`) |
| `vat_category` | yes | UNCL 5305 code (`S`, `Z`, `E`, `AE`, `K`, `G`, `O`) |
| `seller` | yes | Seller name, address (country), and VAT ID or tax number |
| `customer` | yes | Buyer name and address (country) |
| `items` | yes | At least one line item with `quantity > 0` |
| `payment` | no | IBAN, BIC, payment method, terms |
| `due_date` | no | Payment due date |
| `references` | no | Purchase order, contract, project, preceding invoice |
| `delivery` | no | Delivery party, location, date |
| `notes` | no | Free-text notes with optional subject codes |
| `allowances` | no | Document-level discounts |
| `charges` | no | Document-level surcharges |

See `template.json` for the full structure with all optional fields and code reference tables.

### AI-assisted data extraction

The file `extract_invoice_prompt.md` contains a prompt you can send to an LLM (e.g. ChatGPT, Claude) together with a PDF invoice. The model returns JSON in the format expected by this tool.

## Requirements

- Python 3.8+
- [factur-x](https://github.com/akretion/factur-x)

Install dependencies:

```bash
pip install -r requirements.txt
```

## Tests

```bash
pytest
```

The test suite covers validation, XML generation, CLI behavior, and end-to-end embedding (41 tests).

## Project structure

```
zugferd.py                  Main application (validate, build XML, embed PDF)
template.json               Full invoice template with comments
extract_invoice_prompt.md   LLM prompt for extracting data from PDF invoices
requirements.txt            Python dependencies
UserGuide_DE.md             User guide in German (setup & usage for Windows)
tests/
  test_validate.py          Validation logic tests
  test_xml.py               CII XML generation tests
  test_cli.py               CLI interface tests
  test_e2e.py               End-to-end integration tests
  fixtures/
    sample.pdf              Minimal test PDF
```

## License

See [LICENSE](LICENSE) for details.
