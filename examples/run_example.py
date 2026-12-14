"""Run the adapter on examples/reynolds_leads.csv with the offline keyword fallback.

    python examples/run_example.py
"""
import csv
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import csv_adapter  # noqa: E402
import csv_mapping  # noqa: E402

with open(os.path.join(ROOT, "examples", "reynolds_leads.csv"), newline="") as f:
    reader = csv.DictReader(f)
    headers, rows = list(reader.fieldnames), list(reader)

headers, rows, _ = csv_mapping.prepare(headers, rows, "leads", {}, ["Customer Name"])
records, csv_type, mapping = csv_adapter.adapt_csv(rows, headers)

print("\n--- result ---")
print("type:", csv_type)
print("mapping:", json.dumps(mapping, indent=2))
print(f"{len(records)} records from {len(rows)} rows")
for r in records:
    print(f"  {r['name']:<12} {r['email']:<26} {r['vehicle_interest']:<18} {r['lead_source']}")
