#!/usr/bin/env python3
"""
Universal CSV Adapter
Uses AI to automatically detect and map any CSV column format
Supports CDK, Reynolds, Tekion, DealerSocket, VinSolutions, Elead,
Dealertrack, PBS, Fullpath, and any custom format
"""
import json, os, re
import requests

import header_match

# Never hardcode credentials: the previous literal key was committed to git
# and must be treated as compromised (rotate it in the NVIDIA dashboard).
NVIDIA_KEY = os.getenv("NVIDIA_API_KEY", "")

LEAD_FIELDS = ["name", "email", "phone", "vehicle_interest", "lead_source", "status", "estimated_value", "date"]
SERVICE_FIELDS = ["customer_name", "vehicle", "service_type", "advisor", "date", "missed_upsells", "estimated_missed_revenue"]

def call_kimi(prompt):
    # Name is historical (pre-nemotron); it calls the model configured
    # below. The prompt itself never names a model.
    if not NVIDIA_KEY:
        print("AI mapping skipped: NVIDIA_API_KEY not set")
        return None
    try:
        r = requests.post(
            "https://integrate.api.nvidia.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {NVIDIA_KEY}", "Content-Type": "application/json"},
            json={
                "model": "nvidia/nemotron-3.5-super-vl-120b-a12b",
                "messages": [{"role": "user", "content": prompt}],
                "max_tokens": 1000,
                "temperature": 0.1
            },
            timeout=120
        )
        if r.status_code == 200:
            return r.json()["choices"][0]["message"]["content"]
        # Non-200 must log status + body: a dead key or non-invokable model
        # otherwise degrades this mapper silently (the kimi-k2.6 lesson).
        print("[AI ERR] csv_adapter HTTP " + str(r.status_code) + ": "
              + (r.text or "")[:300])
    except Exception as e:
        print(f"[AI ERR] csv_adapter request failed: {e!r}")
    return None

def detect_csv_type(headers):
    """Detect if CSV is leads or service records"""
    headers_lower = [h.lower() for h in headers]
    service_keywords = ["ro", "repair", "service", "advisor", "technician", "labor", "parts", "work order"]
    lead_keywords = ["lead", "prospect", "inquiry", "interest", "source", "campaign", "marketing"]
    service_score = sum(1 for h in headers_lower for k in service_keywords if k in h)
    lead_score = sum(1 for h in headers_lower for k in lead_keywords if k in h)
    return "service" if service_score > lead_score else "leads"

def map_columns_with_ai(headers, csv_type):
    """Use the configured model to map CSV columns to our schema"""
    target_fields = SERVICE_FIELDS if csv_type == "service" else LEAD_FIELDS
    prompt = f"""You are a data mapping expert for automotive dealership software.

CSV Headers from dealer export: {headers}

Target fields needed: {target_fields}

Map each target field to the most likely CSV header. If no match exists use null.

Respond ONLY with valid JSON like this:
{{"name": "CustomerFullName", "email": "EmailAddress", "phone": "PhoneNumber", "vehicle_interest": "VehicleOfInterest", "lead_source": "LeadSource", "status": null, "estimated_value": null, "date": "CreateDate"}}

Only respond with the JSON object, nothing else."""

    result = call_kimi(prompt)
    if result:
        try:
            clean = result.strip()
            if "```" in clean:
                clean = clean.split("```")[1].replace("json", "").strip()
            return json.loads(clean)
        except:
            pass
    return {}

def map_columns_manual(headers, csv_type, rows=None):
    """Fallback mapping: exact header names first, then header_match keyword
    scoring (words, abbreviations, exclusions, sample-value shapes) for any
    field still missing. `rows` (optional) enables the shape checks."""
    mapping = {}
    headers_lower = {h.lower(): h for h in headers}

    if csv_type == "leads":
        # Covers compressed Reynolds ERA / CDK Drive headers (custname,
        # slsperson) and verbose CRM exports (VinSolutions / eLead).
        name_keys = ["customerfullname", "customer name", "name", "full name", "customer", "firstname", "first name",
                     "custname", "cust name", "prospect name", "buyer name", "client name",
                     "name1", "prospect", "contact name", "purchaser", "lead name"]
        email_keys = ["email", "emailaddress", "email address", "leademail", "customeremail",
                      "emailaddr", "e-mail", "e-mail address", "contact email", "internet address",
                      "email addr", "eaddress", "custemail", "prospect email", "primary email"]
        phone_keys = ["phone", "phonenumber", "phone number", "mobile", "cell", "contact",
                      "cell phone", "cellphone", "home phone", "homephone", "work phone",
                      "day phone", "contact phone", "preferred phone", "busphone", "telephone"]
        vehicle_keys = ["vehicle", "vehicleofinterest", "vehicle interest", "car", "model", "stock", "vin",
                        "desired vehicle", "vehicle description", "ymm", "year make model",
                        "make model", "car line", "carline", "mdl", "unit", "stockno"]
        source_keys = ["source", "leadsource", "lead source", "channel", "campaign", "origin",
                       "lead source name", "source name", "lead provider", "provider",
                       "up type", "uptype", "lead type", "leadtype", "referral", "medium"]
        date_keys = ["date", "createdate", "created", "timestamp", "inquiry date", "lead date",
                     "date created", "lead created date", "created date", "received date",
                     "entry date", "entrydate", "contact date", "opendate", "open date", "submitted"]

        for key in name_keys:
            if key in headers_lower:
                mapping["name"] = headers_lower[key]
                break
        for key in email_keys:
            if key in headers_lower:
                mapping["email"] = headers_lower[key]
                break
        for key in phone_keys:
            if key in headers_lower:
                mapping["phone"] = headers_lower[key]
                break
        for key in vehicle_keys:
            if key in headers_lower:
                mapping["vehicle_interest"] = headers_lower[key]
                break
        for key in source_keys:
            if key in headers_lower:
                mapping["lead_source"] = headers_lower[key]
                break
        for key in date_keys:
            if key in headers_lower:
                mapping["date"] = headers_lower[key]
                break
    else:
        # Reynolds ERA / CDK Drive service exports: RONo, SvcAdvisor,
        # TotalSale, Odom style headers.
        customer_keys = ["customername", "customer name", "customer", "name", "client",
                         "custname", "cust name", "owner name", "ownername", "name1",
                         "client name", "owner", "customer full name", "custfullname", "contact name"]
        vehicle_keys = ["vehicle", "car", "year make model", "ymm", "stock",
                        "vehicle description", "make model", "makemodel", "car line",
                        "carline", "vin", "mdl", "model", "unit", "vehicledesc"]
        service_keys = ["servicetype", "service type", "service", "repair", "work", "job",
                        "opcode", "op code", "operation", "labor type", "labortype",
                        "job description", "work performed", "complaint", "concern", "op description"]
        advisor_keys = ["advisor", "serviceadvisor", "service advisor", "tech", "technician", "writer",
                        "svcadvisor", "servadvisor", "service writer", "servicewriter",
                        "advisor name", "advisorname", "adv name", "advname", "adv", "writer name"]
        date_keys = ["date", "rodate", "ro date", "closedate", "service date",
                     "open date", "opendate", "close date", "closed date", "closeddate",
                     "post date", "postdate", "posting date", "visit date", "invoice date"]
        revenue_keys = ["total", "amount", "revenue", "sale", "price", "labor", "parts",
                        "totalsale", "total sale", "invoice total", "ro total", "ro amount",
                        "customer pay total", "cp total", "lbrsale", "prtssale", "labor sale"]

        for key in customer_keys:
            if key in headers_lower:
                mapping["customer_name"] = headers_lower[key]
                break
        for key in vehicle_keys:
            if key in headers_lower:
                mapping["vehicle"] = headers_lower[key]
                break
        for key in service_keys:
            if key in headers_lower:
                mapping["service_type"] = headers_lower[key]
                break
        for key in advisor_keys:
            if key in headers_lower:
                mapping["advisor"] = headers_lower[key]
                break
        for key in date_keys:
            if key in headers_lower:
                mapping["date"] = headers_lower[key]
                break
        for key in revenue_keys:
            if key in headers_lower:
                mapping["estimated_missed_revenue"] = headers_lower[key]
                break

    # Keyword pass for the fields the exact lists missed ("Customer Email",
    # "Opportunity Stage", "SlsPrsn", ...). adapter field -> header_match field.
    if csv_type == "leads":
        fmap = {"name": "customer_name", "email": "email", "phone": "phone",
                "vehicle_interest": "vehicle", "lead_source": "source", "date": "date",
                "status": "status", "estimated_value": "value"}
        dtype = "leads"
    else:
        fmap = {"customer_name": "customer_name", "vehicle": "vehicle", "advisor": "advisor",
                "date": "date", "estimated_missed_revenue": "declined_value"}
        dtype = "service"
    missing = {hm: ours for ours, hm in fmap.items() if ours not in mapping}
    if missing:
        taken = set(mapping.values())
        found = header_match.match_fields(list(headers), rows or [], dtype, list(missing), taken=taken)
        for h, hm in found.items():
            mapping[missing[hm]] = h
    return mapping

def process_row(row, mapping, csv_type):
    """Convert a CSV row to our internal format"""
    import uuid
    from datetime import datetime

    if csv_type == "leads":
        result = {
            "id": str(uuid.uuid4())[:8],
            "name": "",
            "email": "",
            "phone": "",
            "vehicle_interest": "",
            "lead_source": "CSV Import",
            "status": "pending",
            "estimated_value": 2000,
            "timestamp": datetime.now().isoformat(),
            "reason_lost": ""
        }
        if mapping.get("name") and mapping["name"] in row:
            result["name"] = str(row[mapping["name"]]).strip()
        if mapping.get("email") and mapping["email"] in row:
            result["email"] = str(row[mapping["email"]]).strip()
        if mapping.get("phone") and mapping["phone"] in row:
            result["phone"] = str(row[mapping["phone"]]).strip()
        if mapping.get("vehicle_interest") and mapping["vehicle_interest"] in row:
            result["vehicle_interest"] = str(row[mapping["vehicle_interest"]]).strip()
        if mapping.get("lead_source") and mapping["lead_source"] in row:
            result["lead_source"] = str(row[mapping["lead_source"]]).strip()
        if mapping.get("status") and mapping["status"] in row and str(row[mapping["status"]]).strip():
            result["status"] = str(row[mapping["status"]]).strip().lower()
        if mapping.get("date") and mapping["date"] in row and str(row[mapping["date"]]).strip():
            result["timestamp"] = str(row[mapping["date"]]).strip()
        if mapping.get("estimated_value") and mapping["estimated_value"] in row:
            try:
                val = str(row[mapping["estimated_value"]]).replace("$", "").replace(",", "").strip()
                result["estimated_value"] = int(float(val))
            except:
                pass
        return result if result["name"] else None

    else:
        result = {
            "id": str(uuid.uuid4())[:8],
            "customer_name": "",
            "vehicle": "",
            "service_type": "",
            "advisor": "",
            "date": datetime.now().strftime("%Y-%m-%d"),
            "missed_upsells": [],
            "estimated_missed_revenue": 0,
            "source": "CSV Import"
        }
        if mapping.get("customer_name") and mapping["customer_name"] in row:
            result["customer_name"] = str(row[mapping["customer_name"]]).strip()
        if mapping.get("vehicle") and mapping["vehicle"] in row:
            result["vehicle"] = str(row[mapping["vehicle"]]).strip()
        if mapping.get("service_type") and mapping["service_type"] in row:
            result["service_type"] = str(row[mapping["service_type"]]).strip()
        if mapping.get("advisor") and mapping["advisor"] in row:
            result["advisor"] = str(row[mapping["advisor"]]).strip()
        if mapping.get("estimated_missed_revenue") and mapping["estimated_missed_revenue"] in row:
            try:
                val = str(row[mapping["estimated_missed_revenue"]]).replace("$", "").replace(",", "").strip()
                result["estimated_missed_revenue"] = int(float(val))
            except:
                pass
        return result if result["customer_name"] else None

def adapt_csv(rows, headers, source="generic"):
    """Main function: takes any CSV and returns normalized records"""
    if not rows or not headers:
        return [], "leads", {}

    csv_type = detect_csv_type(headers)
    print(f"Detected CSV type: {csv_type}")
    if csv_type == "leads":
        # Split first/last name columns (Tekion, PBS, Reynolds): build
        # "Customer Name", or every row would be dropped as nameless.
        import csv_mapping
        headers, rows, _merged = csv_mapping.merge_name_parts(
            list(headers), rows, ["Customer Full Name", "Customer Name", "Name", "Full Name", "Customer",
                                  "CustName", "Prospect Name", "Buyer Name", "Client Name", "Contact Name",
                                  "Lead Name", "Applicant Name"])

    mapping = map_columns_with_ai(headers, csv_type)
    if not mapping or len(mapping) < 2:
        print("AI mapping failed, using manual mapping")
        mapping = map_columns_manual(headers, csv_type, rows)

    print(f"Column mapping: {mapping}")

    records = []
    for row in rows:
        record = process_row(row, mapping, csv_type)
        if record:
            records.append(record)

    print(f"Processed {len(records)} valid records from {len(rows)} rows")
    return records, csv_type, mapping

print("Universal CSV adapter loaded")
