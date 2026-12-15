# dealerscope-csv-adapter

[![CI](https://github.com/Rudra-C-Patel/dealerscope-csv-adapter/actions/workflows/ci.yml/badge.svg)](https://github.com/Rudra-C-Patel/dealerscope-csv-adapter/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.11%2B-blue)
![License: MIT](https://img.shields.io/badge/license-MIT-green)

The universal CSV intake from [DealerScope](https://dealerscope.app)'s production backend, open-sourced.

Dealerships export leads and service records from every DMS/CRM imaginable (CDK, Reynolds & Reynolds, Tekion, DealerSocket, VinSolutions, Elead, Dealertrack, PBS, custom spreadsheets), and every export names its columns differently. This module takes any of those CSVs and returns normalized records:

- **`csv_adapter.py`** detects whether a file is leads or service records, maps its columns to one schema, and converts each row. Column mapping tries an LLM first (optional, via `NVIDIA_API_KEY`) and falls back to a deterministic keyword matcher when there's no key or the model fails, so it always works offline.
- **`header_match.py`** is the deterministic keyword matcher. It reads a header as words: CamelCase and compressed DMS abbreviations are split and expanded (`CustFirstNm` -> customer first name, `LastCntctDt` -> last contact date, `SlsPrsn` -> salesperson), each field has keyword rules and exclusion words (`Email Opt Out` is not an email column, `Trade ACV` is not the deal value), and typed fields must match their sample values (an email column holds `@`, a phone column 7+ digits, a date column dates). Exact header names still win; keywords only fill the fields left missing. Pure Python, no dependencies.
- **`csv_mapping.py`** is the manual-override layer the upload preview uses: a dealer's column picks are applied as renames onto the canonical headers, split first/last name columns are merged into one `Customer Name`, and bad mapping input is ignored instead of erroring.

## Why it's structured this way

The two stages stay separate so the upload preview and the real import always read a file the same way: `csv_mapping.prepare()` runs first (manual picks + name merge), then the mapper reads the prepared file. The read-back helper `current_picks()` reports which source column actually fed each field on the sample rows, so the UI never claims a mapping the import wouldn't do.

Rows with no usable name are dropped, never imported as ghost records priced at a default assumption (a real bug class from blank `,,,,,` rows that Excel leaves behind in DMS exports).

## Usage

```python
import csv, io
import csv_adapter, csv_mapping

reader = csv.DictReader(io.StringIO(open("export.csv").read()))
headers, rows = list(reader.fieldnames), list(reader)

# Optional: apply the dealer's manual column picks first
headers, rows, applied = csv_mapping.prepare(headers, rows, "leads", {}, ["Customer Name"])

records, csv_type, mapping = csv_adapter.adapt_csv(rows, headers)
```

Set `NVIDIA_API_KEY` to enable the AI column mapping; without it the keyword fallback runs and nothing leaves the machine.

## Example

`examples/reynolds_leads.csv` is a small Reynolds/CDK-style export with compressed headers and the trailing blank row Excel leaves behind. Run it offline:

```
$ python examples/run_example.py
--- result ---
type: leads
mapping: {
  "name": "CustName",
  "email": "EmailAddr",
  "phone": "CellPhone",
  "vehicle_interest": "Desired Vehicle",
  "lead_source": "Lead Source Name",
  "date": "Lead Created Date"
}
2 records from 3 rows
  Maria Lopez  maria.lopez@example.com    2024 Lexus RX 350  Autotrader
  James Chen   jchen@example.com          2025 Lexus NX 250  Website
```

The file type was detected, all six columns were mapped with no API key, and the blank row was dropped instead of becoming a ghost lead.

## Stack

Python 3.11+, `requests` (only for the optional NVIDIA NIM call), pytest. CI runs the tests and the example on Python 3.11, 3.12 and 3.13.

## Tests

```
pip install -r requirements.txt
python -m pytest tests -q
```

30 tests, no network. `tests/fixtures/dms_real_shape` has one synthetic export per vendor (CDK, Reynolds, Tekion, DealerSocket, VinSolutions, Elead, Dealertrack, PBS; invented people, header styles modelled on each vendor's reports, not captured vendor files); every one imports all 20 rows with name, email, phone, vehicle and status filled. Before `header_match`, 7 of those 13 files imported zero records. Split Year / Make / Model columns are composed into one vehicle by the production mapper, not by this standalone adapter. The fixtures and several tests are ported from the production FastAPI suite so they run against the extracted module directly; two `csv_mapping` tests are verbatim from production.

## Provenance

Extracted unchanged from the private `dealerscope-app/dealership-revenue-engine` repo (the production DealerScope backend, 1,300+ tests). Both modules are verbatim production code; only the test harness was adapted to run standalone. Part of [DealerScope AI](https://github.com/Rudra-C-Patel/dealerscope-ai).

## License

MIT
