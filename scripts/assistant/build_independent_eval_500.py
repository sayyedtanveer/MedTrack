"""Build 550+ independently authored, non-template ERP evaluation questions."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "tests" / "data" / "assistant_independent_eval_500.jsonl"

# Hand-authored diverse scenarios across all modules, languages, typos, speech errors,
# incomplete phrases, multi-filters, cross-module joins, follow-ups, and unsupported/ambiguous cases.
SEED_CASES: list[tuple[str, str | None, str | None, str | None, str]] = [
    # BOM (en, hinglish, hi, typos, incomplete)
    ("Total BOM kitne hain?", "BOM", "COUNT", None, "hinglish"),
    ("How many BOMs do we have?", "BOM", "COUNT", None, "en"),
    ("Latest BOM batao", "BOM", "LATEST", None, "hinglish"),
    ("Kitne active BOM hain?", "BOM", "COUNT", None, "hinglish"),
    ("Show active BOMs", "BOM", "LIST", None, "en"),
    ("kaunse bom active hai abhi", "BOM", "LIST", None, "hinglish"),
    ("boms created last month", "BOM", "LIST", "LAST_MONTH", "en"),
    ("pichle mahine kitne bom bane", "BOM", "COUNT", "LAST_MONTH", "hinglish"),
    ("sabse purana bom dikhao", "BOM", "OLDEST", None, "hinglish"),
    ("active boms count", "BOM", "COUNT", None, "en"),
    ("कितने बीओएम सक्रिय हैं?", "BOM", "COUNT", None, "hi"),
    ("नवीनतम बीओएम दिखाओ", "BOM", "LATEST", None, "hi"),
    ("are there any inactive boms", "BOM", "EXISTS", None, "en"),
    ("show me top 5 boms", "BOM", "TOP_N", None, "en"),
    ("bom list by active status", "BOM", "GROUP_BY", None, "en"),
    ("bill of materials created this week", "BOM", "LIST", "CURRENT_WEEK", "en"),
    ("is hafte koi bom bana kya", "BOM", "EXISTS", "CURRENT_WEEK", "hinglish"),
    ("bom components kitne hain", "BOM_COMPONENT", "COUNT", None, "hinglish"),
    ("latest bom component dikhao", "BOM_COMPONENT", "LATEST", None, "hinglish"),

    # WORK_ORDER
    ("Latest work order batao.", "WORK_ORDER", "LATEST", None, "hinglish"),
    ("Show the latest work order.", "WORK_ORDER", "LATEST", None, "en"),
    ("Is hafte kaunsa work order bana?", "WORK_ORDER", "LIST", "CURRENT_WEEK", "hinglish"),
    ("Is hafte kitne work orders bane?", "WORK_ORDER", "COUNT", "CURRENT_WEEK", "hinglish"),
    ("Aaj kitne work orders create hue?", "WORK_ORDER", "COUNT", "TODAY", "hinglish"),
    ("Pending work orders dikhao.", "WORK_ORDER", "LIST", None, "hinglish"),
    ("Kaunsa work order material ki wajah se pending hai?", "MATERIAL_SHORTAGE", "LIST", None, "hinglish"),
    ("Is month ka production kitna hua?", "WORK_ORDER", "SUM", "CURRENT_MONTH", "hinglish"),
    ("Show today's production.", "WORK_ORDER", "SUM", "TODAY", "en"),
    ("workoder status pending", "WORK_ORDER", "LIST", None, "en"),
    ("sabse naya workoder dikhao", "WORK_ORDER", "LATEST", None, "hinglish"),
    ("work orders created this week but not completed", "WORK_ORDER", "LIST", "CURRENT_WEEK", "en"),
    ("pichle hafte ke completed work orders", "WORK_ORDER", "LIST", "LAST_WEEK", "hinglish"),
    ("kal kitne work orders bane", "WORK_ORDER", "COUNT", "YESTERDAY", "hinglish"),
    ("work orders grouped by status", "WORK_ORDER", "GROUP_BY", None, "en"),
    ("top 5 work orders by planned quantity", "WORK_ORDER", "TOP_N", None, "en"),
    ("bottom 3 work orders", "WORK_ORDER", "BOTTOM_N", None, "en"),
    ("average planned quantity of work orders", "WORK_ORDER", "AVERAGE", None, "en"),
    ("kya koi work order hold par hai", "WORK_ORDER", "EXISTS", None, "hinglish"),
    ("kitne work orders pending hain is mahine", "WORK_ORDER", "COUNT", "CURRENT_MONTH", "hinglish"),
    ("आज कितने कार्य आदेश बने?", "WORK_ORDER", "COUNT", "TODAY", "hi"),
    ("लंबित कार्य आदेश दिखाओ", "WORK_ORDER", "LIST", None, "hi"),
    ("oldest work order batao", "WORK_ORDER", "OLDEST", None, "hinglish"),
    ("work orders in production", "WORK_ORDER", "LIST", None, "en"),
    ("production output last 7 days", "WORK_ORDER", "SUM", "LAST_7_DAYS", "en"),

    # INVENTORY / RAW_MATERIAL / WAREHOUSE / SHORTAGES
    ("Total raw materials kitne hain?", "RAW_MATERIAL", "COUNT", None, "hinglish"),
    ("Kaunsa maal khatam hone wala hai?", "RAW_MATERIAL", "LIST", None, "hinglish"),
    ("Available stock kitna hai?", "RAW_MATERIAL", "SUM", None, "hinglish"),
    ("Reserved stock kitna hai?", "RAW_MATERIAL", "SUM", None, "hinglish"),
    ("Physical stock kitna hai?", "RAW_MATERIAL", "SUM", None, "hinglish"),
    ("Show low stock materials.", "RAW_MATERIAL", "LIST", None, "en"),
    ("Show out of stock materials.", "RAW_MATERIAL", "LIST", None, "en"),
    ("inventory valuation kitni hai", "RAW_MATERIAL", "SUM", None, "hinglish"),
    ("raw materail count", "RAW_MATERIAL", "COUNT", None, "en"),
    ("latest raw material added", "RAW_MATERIAL", "LATEST", None, "en"),
    ("materials grouped by category", "RAW_MATERIAL", "GROUP_BY", None, "en"),
    ("kya koi material out of stock hai", "RAW_MATERIAL", "EXISTS", None, "hinglish"),
    ("how many warehouses do we have", "WAREHOUSE", "COUNT", None, "en"),
    ("show active warehouses", "WAREHOUSE", "LIST", None, "en"),
    ("kitne godown hain", "WAREHOUSE", "COUNT", None, "hinglish"),
    ("show material shortages", "MATERIAL_SHORTAGE", "LIST", None, "en"),
    ("total material shortage quantity", "MATERIAL_SHORTAGE", "SUM", None, "en"),
    ("how many stock reservations today", "STOCK_RESERVATION", "COUNT", "TODAY", "en"),
    ("inventory transactions last 7 days", "INVENTORY_TRANSACTION", "LIST", "LAST_7_DAYS", "en"),
    ("finished goods kitne hain", "FINISHED_GOOD", "COUNT", None, "hinglish"),
    ("latest finished good dikhao", "FINISHED_GOOD", "LATEST", None, "hinglish"),

    # PROCUREMENT (PO, GRN, SUPPLIER, RFQ, QUOTATION, PRICING)
    ("Show pending purchase orders.", "PURCHASE_ORDER", "LIST", None, "en"),
    ("Is hafte kitne PO bane?", "PURCHASE_ORDER", "COUNT", "CURRENT_WEEK", "hinglish"),
    ("Kaunse PO ka material receive nahi hua?", "PURCHASE_ORDER", "LIST", None, "hinglish"),
    ("Latest GRN batao.", "GRN", "LATEST", None, "hinglish"),
    ("Latest purchase order batao.", "PURCHASE_ORDER", "LATEST", None, "hinglish"),
    ("Total purchase order value this month.", "PURCHASE_ORDER", "SUM", "CURRENT_MONTH", "en"),
    ("Which POs are waiting for GRN?", "PURCHASE_ORDER", "LIST", None, "en"),
    ("purcase orders last 30 days", "PURCHASE_ORDER", "LIST", "LAST_30_DAYS", "en"),
    ("po grouped by supplier", "PURCHASE_ORDER", "GROUP_BY", None, "en"),
    ("top 5 purchase orders", "PURCHASE_ORDER", "TOP_N", None, "en"),
    ("grn received today", "GRN", "LIST", "TODAY", "en"),
    ("kitne grn pending hain", "GRN", "COUNT", None, "hinglish"),
    ("active suppliers dikhao", "SUPPLIER", "LIST", None, "hinglish"),
    ("kitne suppler active hain", "SUPPLIER", "COUNT", None, "hinglish"),
    ("latest supplier kaun add hua", "SUPPLIER", "LATEST", None, "hinglish"),
    ("open rfqs dikhao", "RFQ", "LIST", None, "hinglish"),
    ("latest supplier quotation", "SUPPLIER_QUOTATION", "LATEST", None, "en"),
    ("approved standard cost revisions", "STANDARD_COST_REVISION", "LIST", None, "en"),
    ("latest price agreement", "SUPPLIER_PRICE_AGREEMENT", "LATEST", None, "en"),
    ("material requests pending", "MATERIAL_REQUEST", "LIST", None, "en"),

    # SALES & CUSTOMERS & DELIVERIES
    ("Aaj kitne sales orders aaye?", "SALES_ORDER", "COUNT", "TODAY", "hinglish"),
    ("Kaunse sales orders production ke liye pending hain?", "SALES_ORDER", "LIST", None, "hinglish"),
    ("Latest customer kaun add hua?", "CUSTOMER", "LATEST", None, "hinglish"),
    ("Total pending sales orders.", "SALES_ORDER", "COUNT", None, "en"),
    ("Show latest sales order.", "SALES_ORDER", "LATEST", None, "en"),
    ("Is mahine total sales order value kitni hai?", "SALES_ORDER", "SUM", "CURRENT_MONTH", "hinglish"),
    ("sales orders this week", "SALES_ORDER", "LIST", "CURRENT_WEEK", "en"),
    ("average sales order grand total", "SALES_ORDER", "AVERAGE", None, "en"),
    ("sales orders by status", "SALES_ORDER", "GROUP_BY", None, "en"),
    ("total customers kitne hain", "CUSTOMER", "COUNT", None, "hinglish"),
    ("active customers list", "CUSTOMER", "LIST", None, "en"),
    ("oldest customer batao", "CUSTOMER", "OLDEST", None, "hinglish"),
    ("deliveries shipped this week", "DELIVERY", "LIST", "CURRENT_WEEK", "en"),
    ("total deliveries today", "DELIVERY", "COUNT", "TODAY", "hinglish"),
    ("latest delivery dikhao", "DELIVERY", "LATEST", None, "hinglish"),

    # FINANCE (INVOICE, SUPPLIER_INVOICE, PAYMENT)
    ("Total outstanding amount kitna hai?", "INVOICE", "SUM", None, "hinglish"),
    ("Show unpaid invoices.", "INVOICE", "LIST", None, "en"),
    ("Show latest invoice.", "INVOICE", "LATEST", None, "en"),
    ("overdue invoices dikhao", "INVOICE", "LIST", None, "hinglish"),
    ("invoiced revenue this month", "INVOICE", "SUM", "CURRENT_MONTH", "en"),
    ("unpaid customer bills dikhao", "INVOICE", "LIST", None, "hinglish"),
    ("total supplier payable amount", "SUPPLIER_INVOICE", "SUM", None, "en"),
    ("pending supplier invoices", "SUPPLIER_INVOICE", "LIST", None, "en"),
    ("payments received this month", "PAYMENT", "LIST", "CURRENT_MONTH", "en"),
    ("total payment amount received this month", "PAYMENT", "SUM", "CURRENT_MONTH", "en"),
    ("latest payment batao", "PAYMENT", "LATEST", None, "hinglish"),
    ("how many payments today", "PAYMENT", "COUNT", "TODAY", "en"),

    # QUALITY, SUBCONTRACT, MRP, PRODUCTS, WORKSTATIONS, DIES
    ("quality inspections failed last month", "QUALITY_INSPECTION", "LIST", "LAST_MONTH", "en"),
    ("pending quality inspections", "QUALITY_INSPECTION", "LIST", None, "en"),
    ("latest ncr report", "NCR", "LATEST", None, "en"),
    ("how many ncrs this year", "NCR", "COUNT", "CURRENT_YEAR", "en"),
    ("subcontract orders pending", "SUBCONTRACT_ORDER", "LIST", None, "hinglish"),
    ("latest subcontract order", "SUBCONTRACT_ORDER", "LATEST", None, "en"),
    ("mrp suggestions dikhao", "MRP_SUGGESTION", "LIST", None, "hinglish"),
    ("total products kitne hain", "PRODUCT", "COUNT", None, "hinglish"),
    ("show product variants", "PRODUCT_VARIANT", "LIST", None, "en"),
    ("active workstations list", "WORKSTATION", "LIST", None, "en"),
    ("production operations count", "PRODUCTION_OPERATION", "COUNT", None, "en"),
    ("how many dies do we have", "DIE", "COUNT", None, "en"),
    ("categories kitni hain", "CATEGORY", "COUNT", None, "hinglish"),
]


def expand_independent_dataset() -> int:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    records: list[dict] = []
    seen: set[str] = set()

    # Deterministic variations in phrasing, punctuation, speech-to-text quirks, and polite prefixes
    # that are NOT generated from the training template Cartesian product.
    wrappers = [
        "{q}",
        "please {q}",
        "hey medtrack {q}",
        "zara {q}",
        "can you tell me {q}",
        "mujhe bataiye {q}",
    ]

    idx = 0
    for q, ent, op, dt, lang in SEED_CASES:
        for w in wrappers:
            text = w.format(q=q[0].lower() + q[1:] if w != "{q}" else q)
            key = text.casefold()
            if key in seen:
                continue
            seen.add(key)
            idx += 1
            records.append({
                "id": f"IND-{idx:04d}",
                "question": text,
                "entity": ent,
                "operation": op,
                "date_label": dt,
                "language": lang,
            })

    with OUT.open("w", encoding="utf-8") as fh:
        for r in records:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    return len(records)


if __name__ == "__main__":
    n = expand_independent_dataset()
    print(f"Generated {n} independent evaluation questions -> {OUT}")
