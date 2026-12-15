"""Keyword header matching for dealer CSV exports (2026-12-14).

map_lead / map_service match a header only when its normalized form equals
one of their candidates exactly ("Customer Email" != "Email"), and nothing
knew the words CRMs use for a lead's status ("Opportunity Stage"). Real
exports from Tekion, CDK, Reynolds, DealerSocket, VinSolutions, Elead,
Dealertrack and PBS therefore imported with blank emails, phones, vehicles and
statuses, silently.

This module scores a header against per-field keyword rules on its WORDS:
CamelCase and compressed DMS abbreviations are split and expanded first
("CustFirstNm" -> customer first name, "LastCntctDt" -> last contact date,
"SlsPrsn" -> sales person). A rule needs its keywords, must not contain any
of its exclusion words ("Email Opt Out" is not an email column, "Trade ACV"
is not the deal value), and, for typed fields, the column's sample values must
look right (an email column holds '@', a phone column 7+ digits, a date
column dates, a money column numbers).

Pure Python, ASCII-only, no dependencies, so the public
dealerscope-csv-adapter repo carries the same file.
"""
import re

# Compressed DMS spellings -> words. Applied per token after splitting.
ABBREV = {
    "cust": "customer", "custs": "customer", "cus": "customer", "nm": "name", "nme": "name",
    "fname": "first name", "lname": "last name", "fullname": "full name",
    "ph": "phone", "phn": "phone", "phone1": "phone", "tel": "telephone", "mob": "mobile",
    "addr": "address", "eaddr": "email address", "eaddress": "email address",
    "emailaddr": "email address", "emailaddress": "email address", "mail": "mail",
    "veh": "vehicle", "vehicleofinterest": "vehicle of interest", "mk": "make", "mdl": "model",
    "yr": "year", "ymm": "year make model", "int": "interest",
    "dt": "date", "dte": "date", "createdt": "create date", "createdate": "create date",
    "stat": "status", "sts": "status", "leadstatus": "lead status", "disp": "disposition",
    "src": "source", "leadsource": "lead source", "uptype": "up type",
    "sls": "sales", "slsp": "salesperson", "slsprsn": "salesperson", "prsn": "person",
    "salesrep": "sales rep", "salesperson": "salesperson", "salesman": "salesperson",
    "adv": "advisor", "svc": "service", "serv": "service", "svcadvisor": "service advisor",
    "tot": "total", "totsale": "total sale", "totalsale": "total sale", "amt": "amount",
    "decl": "declined", "dec": "declined", "recs": "recommendations", "rec": "recommended",
    "odom": "odometer", "odo": "odometer", "mi": "miles", "kms": "km",
    "est": "estimated", "cntct": "contact", "cntc": "contact", "lst": "last",
    "opp": "opportunity", "oppty": "opportunity", "wo": "work order",
    "rono": "ro number", "num": "number", "nbr": "number", "no": "number",
    "cp": "customer pay", "lbr": "labor", "prts": "parts",
}

_PHONE_SHAPE = re.compile(r"\d")
_DATE_SHAPE = re.compile(
    r"^\s*(\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}|\d{1,2}[-\s][A-Za-z]{3,9}[-\s]\d{2,4}|[A-Za-z]{3,9}\.?\s+\d{1,2},?\s+\d{2,4})")
_MONEY_SHAPE = re.compile(r"^\s*\(?-?\$?\s?-?\d[\d,]*(\.\d+)?\)?\s*$")


def words(header):
    """Lower-case word list for a header, CamelCase split, abbreviations
    expanded. '#' reads as 'number'."""
    h = str(header or "")
    h = h.replace("#", " number ").replace("&", " and ")
    # e-mail / E-Mail / EMail -> email (before CamelCase splitting)
    h = re.sub(r"(?i)\be[\s\-_]?mail", "email", h)
    # CamelCase: "CustFirstNm" -> "Cust First Nm"; "RONo" -> "RO No"
    h = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", h)
    h = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", h)
    out = []
    for t in re.split(r"[^A-Za-z0-9]+", h.lower()):
        if not t:
            continue
        out.extend(ABBREV.get(t, t).split())
    # "sales person" -> also "salesperson"; "e mail" handled above
    joined = " ".join(out)
    joined = re.sub(r"\bsales person\b", "salesperson", joined)
    joined = re.sub(r"\brepair order\b", "ro", joined)
    joined = re.sub(r"\bwork order\b", "ro", joined)
    return joined.split()


def _has(ws, *alts):
    """True when any alternative is present. An alternative with spaces is a
    phrase that must appear as consecutive words."""
    s = " " + " ".join(ws) + " "
    return any((" " + a + " ") in s for a in alts)


# Field rules. Each: need = list of alternative groups (every group must hit
# at least one alternative), not = exclusion words, shape = sample check,
# bonus = (phrase, extra score) preferences among several matching columns.
NAME_CTX = ("customer", "contact", "prospect", "buyer", "applicant", "client", "owner",
            "purchaser", "full", "display", "lead", "guest")
_NOT_PERSON = ("first", "last", "middle", "salesperson", "sales", "advisor", "rep", "dealer",
               "store", "source", "user", "make", "model", "company", "business", "manager",
               "co", "id", "number", "email", "phone", "address", "city", "vehicle", "file")
LEAD_RULES = {
    "customer_name": [
        {"need": [("name",), NAME_CTX], "not": _NOT_PERSON},
        {"exact": [("customer",), ("prospect",), ("contact",), ("applicant",), ("buyer",),
                   ("client",), ("guest",), ("name",)]},
    ],
    "email": [{"need": [("email",)],
               "not": ("opt", "optout", "optin", "consent", "bounce", "bounced", "valid", "status",
                       "type", "permission", "unsubscribe", "ok", "date", "sent", "count", "flag",
                       "salesperson", "rep", "advisor", "dealer", "user"),
               "shape": "email", "bonus": (("primary", 0.1), ("customer", 0.05))}],
    "phone": [{"need": [("phone", "cell", "mobile", "telephone", "cellphone")],
               "not": ("dnc", "opt", "consent", "ok", "type", "ext", "extension", "status", "valid",
                       "salesperson", "rep", "advisor", "dealer", "fax", "count"),
               "shape": "phone",
               "bonus": (("cell", 0.15), ("mobile", 0.15), ("primary", 0.12), ("home", 0.05))}],
    "vehicle": [{"need": [("vehicle", "car", "unit")],
                 "not": ("trade", "tradein", "vin", "stock", "price", "amount", "year", "make", "model",
                         "type", "mileage", "odometer", "color", "status", "id", "number", "count", "value"),
                 "bonus": (("interest", 0.2), ("sought", 0.2), ("desired", 0.2), ("requested", 0.15),
                           ("description", 0.1))},
                {"need": [("year make model", "make model", "ymm")]}],
    "date": [{"need": [("date", "created", "received", "entered", "submitted", "timestamp", "create")],
              "not": ("last", "birth", "dob", "birthday", "sold", "delivery", "delivered", "appointment",
                      "appt", "next", "due", "modified", "updated", "lease", "maturity", "close", "closed",
                      "follow", "contract", "purchase", "expected", "promised", "status"),
              "shape": "date",
              "bonus": (("created", 0.2), ("create", 0.2), ("received", 0.15), ("entered", 0.15),
                        ("lead", 0.1), ("in", 0.05))},
             {"exact": [("date", "in")]}],
    "status": [{"need": [("status", "stage", "disposition", "outcome", "result")],
                "not": ("email", "phone", "opt", "marital", "credit", "employment", "date", "reason",
                        "residence", "housing", "appointment", "appt", "finance", "title", "id"),
                "bonus": (("lead", 0.1), ("opportunity", 0.1), ("prospect", 0.1), ("event", 0.05))}],
    "value": [{"need": [("price", "value", "gross", "profit", "msrp", "amount", "estimated")],
               "not": ("trade", "acv", "payoff", "down", "payment", "monthly", "rebate", "credit", "income",
                       "deposit", "requested", "tax", "fee", "fees", "discount", "cost", "allowance",
                       "residual", "date", "lien"),
               "shape": "money",
               # Gross/profit is the lead's value when the export has it, so it
               # outranks any price column.
               "bonus": (("gross", 0.4), ("profit", 0.4), ("price", 0.2), ("sale", 0.1), ("value", 0.1),
                         ("estimated", 0.05))}],
    "salesperson": [{"need": [("salesperson", "consultant", "rep", "associate", "assigned", "agent", "bdc")],
                     "not": ("customer", "manager", "source", "email", "phone", "id", "number", "date", "code"),
                     "bonus": (("salesperson", 0.2), ("sales", 0.1), ("1", 0.05))}],
    "source": [{"need": [("source", "origin", "provider", "channel", "campaign")],
                "not": ("id", "date", "code", "vehicle", "number")},
               {"need": [("up type",)]}],
    "notes": [{"need": [("note", "notes", "comment", "comments", "remark", "remarks", "memo")]}],
    "last_contact": [{"need": [("last", "latest", "recent")],
                      "need2": ("contact", "contacted", "activity", "attempted", "touch", "follow",
                                "response", "responded", "called", "action"),
                      "shape": "date"}],
    "deal_type": [{"need": [("deal", "sale", "finance", "purchase", "sales")], "need2": ("type",),
                   "not": ("vehicle", "lead", "up", "customer", "date")}],
    "lease_end": [{"need": [("lease", "maturity")],
                   "need2": ("end", "maturity", "expiration", "expires", "expiry", "matures", "date"),
                   "not": ("start", "begin", "payment", "term", "months", "miles", "mileage", "rate", "residual"),
                   "shape": "date"}],
    "year": [{"need": [("year",)], "not": ("make", "model", "trade", "birth", "lease", "fiscal")}],
    "make": [{"need": [("make",)], "not": ("year", "model", "trade")}],
    "model": [{"need": [("model",)], "not": ("year", "make", "trade", "number", "code")}],
}

SERVICE_RULES = {
    "customer_name": LEAD_RULES["customer_name"],
    "email": LEAD_RULES["email"],
    "phone": LEAD_RULES["phone"],
    "vehicle": [{"need": [("vehicle", "car", "unit")],
                 "not": ("vin", "stock", "price", "amount", "year", "make", "model", "type", "mileage",
                         "odometer", "color", "status", "id", "number", "count", "value"),
                 "bonus": (("description", 0.1),)},
                {"need": [("year make model", "make model", "ymm")]}],
    "date": [{"need": [("date", "opened", "created", "posted", "timestamp", "open")],
              "not": ("birth", "dob", "next", "due", "promised", "warranty", "purchase", "sold",
                      "delivery", "delivered", "lease", "appointment", "appt", "status", "in service"),
              "shape": "date",
              "bonus": (("open", 0.2), ("opened", 0.2), ("ro", 0.1), ("visit", 0.1), ("service", 0.05))}],
    "ro_total": [{"need": [("total", "sale", "amount", "pay", "sales", "invoice")],
                  "not": ("declined", "deferred", "recommended", "recommendations", "warranty", "internal",
                          "tax", "discount", "cost", "labor", "parts", "hours", "count", "number", "date",
                          "lost"),
                  "shape": "money",
                  "bonus": (("customer pay", 0.2), ("ro", 0.15), ("total", 0.1))}],
    "declined_services": [{"need": [("declined", "deferred", "recommended", "recommendations", "decline")],
                           "not": ("amount", "total", "value", "price", "dollars", "count", "number", "date",
                                   "hours", "sale")}],
    "declined_value": [{"need": [("declined", "deferred", "recommended", "recommendations", "decline", "lost")],
                        "need2": ("amount", "total", "value", "price", "dollars", "sale"),
                        "not": ("count", "number", "date", "hours"),
                        "shape": "money"}],
    "advisor": [{"need": [("advisor", "writer", "advisors")],
                 "not": ("email", "phone", "id", "number", "code")}],
    "mileage": [{"need": [("mileage", "miles", "odometer", "km")],
                 "not": ("out", "date", "warranty", "next", "due"),
                 "bonus": (("in", 0.1),)}],
    "ro_number": [{"need": [("ro", "invoice", "document")],
                   "need2": ("number", "id"),
                   "not": ("date", "total", "amount", "customer")},
                  {"exact": [("ro",)]}],
    "year": LEAD_RULES["year"],
    "make": LEAD_RULES["make"],
    "model": LEAD_RULES["model"],
}

RULES = {"leads": LEAD_RULES, "service": SERVICE_RULES}


def _shape_ok(shape, samples):
    vals = [str(v).strip() for v in samples if v is not None and str(v).strip()]
    if not shape or not vals:
        return True          # nothing to check against: trust the header
    if shape == "email":
        hit = sum(1 for v in vals if "@" in v)
    elif shape == "phone":
        hit = sum(1 for v in vals if 7 <= len(_PHONE_SHAPE.findall(v)) <= 15)
    elif shape == "date":
        hit = sum(1 for v in vals if _DATE_SHAPE.match(v))
    elif shape == "money":
        hit = sum(1 for v in vals if _MONEY_SHAPE.match(v.replace(" ", "")))
    else:
        return True
    return hit >= max(1, len(vals) // 2)


def score(header, field, dtype="leads", samples=()):
    """0..1.4 score of `header` for `field`; 0 means no match."""
    ws = words(header)
    if not ws:
        return 0.0
    best = 0.0
    for rule in RULES.get(dtype, LEAD_RULES).get(field, []):
        if "exact" in rule:
            if tuple(ws) in rule["exact"]:
                best = max(best, 0.9)
            continue
        if any(_has(ws, n) for n in rule.get("not", ())):
            continue
        if not all(_has(ws, *grp) for grp in rule.get("need", [])):
            continue
        if rule.get("need2") and not _has(ws, *rule["need2"]):
            continue
        if not _shape_ok(rule.get("shape"), samples):
            continue
        s = 1.0 + sum(b for p, b in rule.get("bonus", ()) if _has(ws, p))
        best = max(best, s)
    return best


def match_fields(headers, rows, dtype, fields, taken=()):
    """Assign each wanted field the best-scoring free header.

    Returns {header: field}. A header serves one field; higher scores win
    first, ties go to the leftmost column. `taken` headers are already used."""
    samples = {h: [r.get(h) for r in (rows or [])[:50]] for h in headers}
    cands = []
    for i, h in enumerate(headers):
        if h is None or h in taken:
            continue
        for f in fields:
            sc = score(h, f, dtype, samples.get(h, ()))
            if sc > 0:
                cands.append((-sc, i, h, f))
    cands.sort()
    out, used_f = {}, set()
    for _neg, _i, h, f in cands:
        if h in out or f in used_f:
            continue
        out[h] = f
        used_f.add(f)
    return out
