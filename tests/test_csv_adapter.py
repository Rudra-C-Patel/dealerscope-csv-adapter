"""Standalone tests for csv_adapter.py, ported from the production
DealerScope backend suite (tests/test_csv_upload.py and
tests/test_csv_blank_rows.py in the private dealership-revenue-engine repo).

The production tests drive the FastAPI upload endpoints; these drive the
module's public function adapt_csv() directly so they run without the web
app. The CSV fixtures are the same ones the production suite uses.

NVIDIA_API_KEY is unset so the AI mapping path is skipped and the
deterministic keyword fallback is what runs. No network calls.
"""
import csv
import io
import os

os.environ.pop("NVIDIA_API_KEY", None)

import csv_adapter

# Same fixtures as the production suite.
LEADS_CSV = (
    "Customer Name,Vehicle,Lead Date,Status,Deal Value,Email,Phone,Source\n"
    "Sarah Chen,2024 Toyota RAV4,2026-05-01,lost,42000,sarah@example.com,780-555-0101,Website\n"
    "Mike Ross,2024 Toyota Tundra,2026-06-01,open,68000,mike@example.com,780-555-0102,AutoTrader\n"
    "Dana White,2024 Toyota Camry,2026-04-15,lost,39000,dana@example.com,780-555-0103,Facebook\n"
)

SERVICE_CSV = (
    "Customer Name,Vehicle,RO Number,RO Total,Declined Services,Declined Value,Visit Date,Advisor\n"
    "Theo Papadakis,2019 Toyota Tundra,RO100,410,\"Spark Plugs, Coolant Exchange\",2210,2026-05-20,Melissa\n"
    "Elise Gagnon,2021 Toyota RAV4,RO101,385,Timing Belt,1840,2026-06-02,Dustin\n"
)


def parse(text):
    """Parse CSV text the way the upload endpoint does before adapt_csv."""
    reader = csv.DictReader(io.StringIO(text))
    rows = [r for r in reader if any((v or "").strip() for v in r.values())]
    return rows, list(reader.fieldnames or [])


def adapt(text):
    rows, headers = parse(text)
    return csv_adapter.adapt_csv(rows, headers)


def test_detects_leads_csv():
    _, headers = parse(LEADS_CSV)
    assert csv_adapter.detect_csv_type(headers) == "leads"


def test_detects_service_csv():
    _, headers = parse(SERVICE_CSV)
    assert csv_adapter.detect_csv_type(headers) == "service"


def test_leads_import_all_rows():
    records, csv_type, mapping = adapt(LEADS_CSV)
    assert csv_type == "leads"
    assert len(records) == 3
    assert {r["name"] for r in records} == {"Sarah Chen", "Mike Ross", "Dana White"}


def test_deal_value_column_is_mapped_by_keyword():
    """Since header_match, a "Deal Value" column feeds estimated_value, so a
    record carries the dealer's own number instead of the default."""
    records, _, mapping = adapt(LEADS_CSV)
    assert mapping.get("estimated_value") == "Deal Value"
    assert sorted(r["estimated_value"] for r in records) == [39000, 42000, 68000]


def test_no_value_column_keeps_the_default_assumption():
    """No value column at all: the $2,000 default assumption stays, never an
    invented number."""
    text = "\n".join(",".join(c for i, c in enumerate(line.split(",")) if i != 4)
                     for line in LEADS_CSV.strip().split("\n")) + "\n"
    records, _, mapping = adapt(text)
    assert "estimated_value" not in mapping
    assert all(r["estimated_value"] == 2000 for r in records)


def test_leads_contact_fields_mapped():
    records, _, mapping = adapt(LEADS_CSV)
    assert mapping.get("email") == "Email"
    assert mapping.get("phone") == "Phone"
    assert mapping.get("vehicle_interest") == "Vehicle"
    assert mapping.get("lead_source") == "Source"
    sarah = next(r for r in records if r["name"] == "Sarah Chen")
    assert sarah["email"] == "sarah@example.com"
    assert sarah["phone"] == "780-555-0101"
    assert sarah["vehicle_interest"] == "2024 Toyota RAV4"


def test_service_import_all_rows():
    records, csv_type, mapping = adapt(SERVICE_CSV)
    assert csv_type == "service"
    assert len(records) == 2
    assert {r["customer_name"] for r in records} == {"Theo Papadakis", "Elise Gagnon"}
    assert mapping.get("estimated_missed_revenue") == "RO Total"
    assert sum(r["estimated_missed_revenue"] for r in records) == 795


def test_blank_rows_do_not_become_records():
    """Port of the production blank-row guard: ',,,,,' rows (what Excel
    leaves when a GM deletes rows from a DMS export) produce no name, and a
    nameless row is dropped, never imported as a ghost lead."""
    text = (
        "Customer Name,Phone,Vehicle,Lead Date,Status,Deal Value\n"
        "Ann Alpha,5550000001,2024 RX,2026-05-01,lost,10000\n"
        "  , ,,,,\n"
        "Ben Beta,5550000002,2024 NX,2026-05-02,lost,20000\n"
    )
    rows_raw = list(csv.DictReader(io.StringIO(text)))
    assert len(rows_raw) == 3  # the whitespace row survives DictReader
    _, headers = parse(text)
    records, _, _ = csv_adapter.adapt_csv(rows_raw, headers)
    assert sorted(r["name"] for r in records) == ["Ann Alpha", "Ben Beta"]


def test_empty_input_is_safe():
    assert csv_adapter.adapt_csv([], []) == ([], "leads", {})


def test_ai_mapping_skipped_without_key():
    assert csv_adapter.call_kimi("anything") is None
