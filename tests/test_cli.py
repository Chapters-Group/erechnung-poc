# tests/test_cli.py
import json
import subprocess
import sys
from pathlib import Path

import pytest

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


def _run(args):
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
    bad_data = {"invoice_number": "RE-001"}
    json_file.write_text(json.dumps(bad_data))
    result = _run([str(json_file), str(SAMPLE_PDF)])
    assert result.returncode == 1
    assert "ERROR" in result.stderr
