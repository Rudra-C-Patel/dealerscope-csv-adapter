"""Column mapping for dealer CSV uploads: manual overrides, split-name
merging, and plain-language problems for the upload preview.

Kept out of main.py on purpose (small, focused, separately tested). main.py
calls prepare() right after a CSV is parsed in BOTH /validate-csv and
/import-csv, so the preview and the real import always read a file the same
way.

How it works: every mapping ends as a column RENAME to the canonical header
map_lead / map_service already read ("Customer Name", "Lead Date", ...). The
mappers stay the single source of mapping truth; this module only decides
which source column feeds which canonical header.

Generic header matching only. No vendor APIs: the vendor names below are the
exports these header styles are commonly seen in (CDK, Reynolds & Reynolds,
VinSolutions, DealerSocket, Elead), not integrations.
"""
import json
import re

# field id -> (canonical header the mapper reads, label shown to the dealer,
#              required?)
FIELDS = {
    "leads": [
        ("customer_name", "Customer Name", "Customer name", True),
        ("vehicle", "Vehicle", "Vehicle of interest", False),
        ("date", "Lead Date", "Lead date", False),
        ("status", "Status", "Lead status", False),
        ("last_contact", "Last Contact Date", "Last contact date", False),
        ("deal_value", "Deal Value", "Deal value", False),
        ("phone", "Phone", "Phone", False),
        ("email", "Email", "Email", False),
        ("salesperson", "Salesperson", "Salesperson", False),
        ("source", "Lead Source", "Lead source", False),
    ],
    "service": [
        ("customer_name", "Customer Name", "Customer name", True),
        ("ro_total", "RO Total", "RO total", False),
        ("declined", "Declined Services", "Declined services", False),
        ("declined_value", "Declined Value", "Declined value ($)", False),
        ("visit_date", "Visit Date", "Visit date", False),
        ("vehicle", "Vehicle", "Vehicle", False),
        ("advisor", "Advisor", "Service advisor", False),
        ("phone", "Phone", "Phone", False),
        ("email", "Email", "Email", False),
    ],
}

# What a dealer is told when a required group is missing. Keys are the
# validate_csv_headers field / label ids.
_MISSING_COPY = {
    "customer_name": "We could not find the customer's name. Pick the column "
                     "that holds it below (first and last name columns are "
                     "combined for you).",
    "vehicle_or_date": "We need either the vehicle of interest or the lead "
                       "date. Pick one of them below.",
    "ro_total_or_declined": "We need either the RO total or the declined "
                            "services. Pick one of them below.",
    "phone": "We could not find a phone number column. Pick it below.",
}

_FIRST = {"firstname", "first", "fname", "customerfirstname", "custfirstname",
          "buyerfirstname", "contactfirstname", "firstnm", "givenname",
          "prospectfirstname", "ownerfirstname", "leadfirstname"}
_LAST = {"lastname", "last", "lname", "customerlastname", "custlastname",
         "buyerlastname", "contactlastname", "lastnm", "surname", "familyname",
         "prospectlastname", "ownerlastname", "leadlastname"}


def _nk(h):
    return re.sub(r"[^a-z0-9]", "", str(h or "").lower())


def field_options(dtype):
    """Fields the preview offers a manual pick for, in display order."""
    return [{"field": f, "label": label, "required": req}
            for f, _canon, label, req in FIELDS.get(dtype, [])]


def parse_mapping(raw):
    """Parse the `mapping` form value: JSON {field_id: source header}. Bad
    input is ignored (an empty mapping), never a 500."""
    if not raw:
        return {}
    try:
        m = json.loads(raw) if isinstance(raw, str) else raw
    except (ValueError, TypeError):
        return {}
    if not isinstance(m, dict):
        return {}
    out = {}
    for k, v in m.items():
        if isinstance(k, str) and isinstance(v, str) and v.strip():
            out[k[:60]] = v[:200]
    return out


def _rename(headers, rows, src, canon):
    """Feed column `src` into `canon`. A manual pick wins: an existing
    `canon` column that is a different column is renamed out of the way so
    the mapper reads the dealer's choice."""
    if src == canon or src not in headers:
        return headers, rows
    displaced = None
    if canon in headers:
        displaced = canon + " (original)"
    new_headers = []
    for h in headers:
        if h == canon and displaced:
            new_headers.append(displaced)
        elif h == src:
            new_headers.append(canon)
        else:
            new_headers.append(h)
    new_rows = []
    for r in rows:
        nr = {}
        for k, v in r.items():
            if k == canon and displaced:
                nr[displaced] = v
            elif k == src:
                nr[canon] = v
            else:
                nr[k] = v
        new_rows.append(nr)
    return new_headers, new_rows


def _name_part(headers, which):
    """Word-level fallback for split names the exact list misses
    ("CustFirstNm", "Applicant First Name"): the header has `which` and
    "name" and is about the customer, not a salesperson or advisor."""
    import header_match
    for h in headers:
        if h is None:
            continue
        ws = header_match.words(h)
        if which in ws and "name" in ws and not any(
                w in ws for w in ("salesperson", "sales", "rep", "advisor", "manager", "user", "dealer", "co")):
            return h
    return None


def merge_name_parts(headers, rows, name_candidates):
    """Many CRM exports (VinSolutions, DealerSocket, Elead) split the name
    into first/last columns. Without a full-name column every lead used to
    import as "Unknown". Build "Customer Name" from the parts. Returns
    (headers, rows, merged_from or None)."""
    norm = {_nk(h): h for h in headers if h is not None}
    if any(_nk(c) in norm for c in name_candidates):
        return headers, rows, None
    first = next((norm[k] for k in norm if k in _FIRST), None) or _name_part(headers, "first")
    last = next((norm[k] for k in norm if k in _LAST), None) or _name_part(headers, "last")
    if not first and not last:
        return headers, rows, None
    new_rows = []
    for r in rows:
        nr = dict(r)
        parts = [str(r.get(first) or "").strip() if first else "",
                 str(r.get(last) or "").strip() if last else ""]
        nr["Customer Name"] = " ".join(p for p in parts if p)
        new_rows.append(nr)
    return list(headers) + ["Customer Name"], new_rows, [c for c in (first, last) if c]


def prepare(headers, rows, dtype, mapping, name_candidates):
    """Apply manual picks, then merge split names. Returns
    (headers, rows, applied) where applied = {"manual": {...},
    "name_merged_from": [...] or None}."""
    headers = [h for h in headers if h is not None]
    canon_by_field = {f: canon for f, canon, _l, _r in FIELDS.get(dtype, [])}
    manual = {}
    for field, src in (mapping or {}).items():
        canon = canon_by_field.get(field)
        if canon and src in headers:
            headers, rows = _rename(headers, rows, src, canon)
            manual[field] = src
    merged = None
    if "customer_name" not in manual:
        headers, rows, merged = merge_name_parts(headers, rows, name_candidates)
    return headers, rows, {"manual": manual, "name_merged_from": merged}


# field id -> key in the mapper's output, used to read back which column the
# mapper actually used (see current_picks).
_OUT_KEY = {
    "leads": {"customer_name": "customer_name", "vehicle": "vehicle_interest",
              "date": "lead_date", "status": "status", "deal_value": "estimated_value",
              "phone": "phone", "email": "email", "salesperson": "salesperson",
              "source": "lead_source"},
    "service": {"customer_name": "customer_name", "ro_total": "ro_total",
                "declined": "declined_services", "declined_value": "declined_value",
                "visit_date": "visit_date", "vehicle": "vehicle", "advisor": "advisor",
                "phone": "phone", "email": "email"},
}


def _norm_val(v):
    if isinstance(v, list):
        v = ", ".join(str(x) for x in v)
    s = str(v if v is not None else "").strip().lower()
    num = re.sub(r"[$,\s]", "", s)
    if re.fullmatch(r"\(-?\d+(\.\d+)?\)", num):      # accounting negative "(500)"
        num = "-" + num.strip("()-")
    if re.fullmatch(r"-?\d+(\.\d+)?", num):
        f = float(num)
        return str(int(f)) if f == int(f) else str(f)
    return s


def current_picks(dtype, headers, rows, mapper, applied):
    """Which source column feeds each field, read back from what the mapper
    ACTUALLY produced on the sample rows (not a guess): a column is the pick
    for a field when its value equals the mapped value on every sample row
    where both are non-empty. So the dropdowns never claim a mapping the
    import would not do."""
    keys = _OUT_KEY.get(dtype, {})
    sample = [r for r in rows[:25] if any(str(v or "").strip() for v in r.values())][:8]
    mapped = []
    for r in sample:
        try:
            mapped.append(mapper(r))
        except Exception:
            mapped.append({})
    picks = {}
    for field, out_key in keys.items():
        best = None
        for h in headers:
            hits, misses = 0, 0
            for r, m in zip(sample, mapped):
                rv, mv = _norm_val(r.get(h)), _norm_val(m.get(out_key))
                if not rv or not mv:
                    continue
                # "N/A" in a money column becomes the default value: not a miss.
                if re.fullmatch(r"-?\d+(\.\d+)?", mv) and not re.search(r"\d", rv):
                    continue
                if rv == mv:
                    hits += 1
                else:
                    misses += 1
            if hits and not misses:
                best = h
                break
        if best:
            picks[field] = best
    if dtype == "leads":
        lc = next((h for h in headers if "lastcontact" in _nk(h) or "lastactivity" in _nk(h)), None)
        if lc:
            picks["last_contact"] = lc
    # The merged name column is synthetic: show the dealer its real sources.
    if applied.get("name_merged_from") and picks.get("customer_name") == "Customer Name":
        picks["customer_name"] = " + ".join(applied["name_merged_from"])
    picks.update(applied.get("manual") or {})
    return picks


def friendly_problems(validation):
    """Plain-language list of what is missing, one sentence each."""
    out = []
    for m in validation.get("missing_required") or []:
        fid = m.get("field") if isinstance(m, dict) else str(m)
        out.append(_MISSING_COPY.get(fid, "A required column is missing: " + str(fid) + "."))
    return out
