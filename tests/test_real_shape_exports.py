"""Keyword header matching on real-shaped exports.

tests/fixtures/dms_real_shape holds one SYNTHETIC export per vendor (CDK,
Reynolds, Tekion, DealerSocket, VinSolutions, Elead, Dealertrack, PBS):
invented people, header styles modelled on each vendor's report conventions,
NOT taken from the adapter's own keyword lists. They are not captured vendor
files. Before header_match, 7 of these 13 files imported zero records.
Ported from the production suite (backend/tests/test_header_match.py).
"""
import csv
import io
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["NVIDIA_API_KEY"] = ""

import csv_adapter  # noqa: E402
import header_match  # noqa: E402

FIX = os.path.join(os.path.dirname(__file__), "fixtures", "dms_real_shape")
FILES = sorted(os.listdir(FIX))


def _rows(name):
    with open(os.path.join(FIX, name)) as fh:
        return list(csv.DictReader(io.StringIO(fh.read())))


@pytest.mark.parametrize("name", FILES)
def test_every_vendor_export_imports_every_row(name, monkeypatch):
    monkeypatch.setattr(csv_adapter, "NVIDIA_KEY", "")
    rows = _rows(name)
    recs, kind, mapping = csv_adapter.adapt_csv(rows, list(rows[0].keys()))
    assert len(recs) == 20, (name, mapping)
    if kind == "leads":
        for f in ("name", "email", "phone", "vehicle_interest", "status"):
            assert all(str(r[f]).strip() for r in recs), (name, f)
        assert all("@" in r["email"] for r in recs)
        assert mapping.get("status") and mapping.get("date"), (name, mapping)
    else:
        assert all(r["customer_name"] and r["advisor"] for r in recs), name


def test_tekion_headers():
    m = csv_adapter.map_columns_manual(
        ["Customer Email", "Customer Phone", "Vehicle Of Interest", "Opportunity Stage",
         "Lead Source", "Created Date"], "leads")
    assert m["email"] == "Customer Email" and m["status"] == "Opportunity Stage"
    assert m["phone"] == "Customer Phone" and m["date"] == "Created Date"


def test_lookalike_columns_are_excluded():
    rows = [{"Email Opt Out": "Yes", "Trade ACV": "12000", "Salesperson Email": "rep@store.example",
             "Last Contact Date": "01/02/2026", "Phone DNC": "Y"}]
    assert header_match.match_fields(list(rows[0]), rows, "leads", ["email", "value", "date", "phone"]) == {}


def test_word_splitting_and_abbreviations():
    assert header_match.words("CustFirstNm") == ["customer", "first", "name"]
    assert header_match.words("LastCntctDt") == ["last", "contact", "date"]
    assert header_match.words("SlsPrsn") == ["salesperson"]
    assert header_match.words("RO #") == ["ro", "number"]
