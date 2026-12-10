"""Standalone tests for csv_mapping.py, ported from the production
DealerScope backend suite (tests/test_csv_mapping.py in the private
dealership-revenue-engine repo).

The first two tests are verbatim from the production suite. The third
replaces the production HTTP round-trip with a direct call chain:
prepare() renames the dealer's manual picks onto the canonical headers,
then csv_adapter.adapt_csv() reads the file exactly the way the preview
said it would.
"""
import csv
import io
import os

os.environ.pop("NVIDIA_API_KEY", None)

import csv_adapter
import csv_mapping

ODD = (
    "Buyer,Ride,When,Result,Gross $\n"
    "Sam Lee,2024 Tacoma,2026-05-01,lost,41000\n"
    "Jo Park,2025 RAV4,2026-05-03,lost,39000\n"
)


# Verbatim from the production suite.
def test_service_split_names_merge():
    h = ["First Name", "Last Name", "RO Total"]
    rows = [{"First Name": "Theo", "Last Name": "P", "RO Total": "410"}]
    h2, rows2, applied = csv_mapping.prepare(h, rows, "service", {}, ["Customer Name"])
    assert rows2[0]["Customer Name"] == "Theo P"
    assert applied["name_merged_from"] == ["First Name", "Last Name"]


# Verbatim from the production suite.
def test_full_name_column_is_never_overwritten_by_merge():
    h = ["Customer Name", "First Name", "Last Name"]
    rows = [{"Customer Name": "A B", "First Name": "X", "Last Name": "Y"}]
    _h, rows2, applied = csv_mapping.prepare(h, rows, "leads", {}, ["Customer Name"])
    assert rows2[0]["Customer Name"] == "A B"
    assert applied["name_merged_from"] is None


def test_manual_mapping_feeds_the_adapter():
    """An odd export the keyword mapper can't read (Buyer/Ride/When) imports
    correctly once the dealer's manual picks are applied: prepare() renames
    the picked columns to the canonical headers and adapt_csv() then maps
    them like any standard file."""
    reader = csv.DictReader(io.StringIO(ODD))
    headers = list(reader.fieldnames or [])
    rows = list(reader)
    mapping = {"customer_name": "Buyer", "vehicle": "Ride", "date": "When"}
    headers, rows, applied = csv_mapping.prepare(
        headers, rows, "leads", mapping, ["Customer Name"])
    assert applied["manual"] == mapping
    records, _, amapping = csv_adapter.adapt_csv(rows, headers)
    assert amapping.get("name") == "Customer Name"
    assert sorted(r["name"] for r in records) == ["Jo Park", "Sam Lee"]
    assert records[0]["vehicle_interest"].endswith(("Tacoma", "RAV4"))


def test_parse_mapping_ignores_bad_input():
    assert csv_mapping.parse_mapping("not json") == {}
    assert csv_mapping.parse_mapping("[1,2]") == {}
    assert csv_mapping.parse_mapping('{"customer_name": 5}') == {}
    assert csv_mapping.parse_mapping('{"customer_name": "Buyer"}') == {"customer_name": "Buyer"}
