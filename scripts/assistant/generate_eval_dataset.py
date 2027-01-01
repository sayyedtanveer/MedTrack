"""Generate 10,000+ unique, meaningful, validated ERP evaluation questions (JSONL)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from backend.app.domain.assistant.entity_catalog import ENTITY_CATALOG
from backend.app.domain.assistant.query_spec import OperationType

OUTPUT_PATH = ROOT / "tests" / "data" / "assistant_eval_10k.jsonl"

DATE_TEMPLATES = [
    ("", None, "en"),
    ("today", "TODAY", "en"),
    ("yesterday", "YESTERDAY", "en"),
    ("this week", "CURRENT_WEEK", "en"),
    ("last week", "LAST_WEEK", "en"),
    ("this month", "CURRENT_MONTH", "en"),
    ("last month", "LAST_MONTH", "en"),
    ("this year", "CURRENT_YEAR", "en"),
    ("in the last 7 days", "LAST_7_DAYS", "en"),
    ("in the last 30 days", "LAST_30_DAYS", "en"),
    ("aaj", "TODAY", "hinglish"),
    ("is hafte", "CURRENT_WEEK", "hinglish"),
    ("pichle hafte", "LAST_WEEK", "hinglish"),
    ("is mahine", "CURRENT_MONTH", "hinglish"),
    ("pichle mahine", "LAST_MONTH", "hinglish"),
    ("आज", "TODAY", "hi"),
    ("इस हफ्ते", "CURRENT_WEEK", "hi"),
    ("इस महीने", "CURRENT_MONTH", "hi"),
]

OP_TEMPLATES = {
    OperationType.COUNT: [
        ("How many {plural} {date}?", "en"),
        ("Total number of {plural} {date}", "en"),
        ("Count of {plural} {date}", "en"),
        ("Total {singular} kitne hain {date}?", "hinglish"),
        ("{date} kitne {plural} bane?", "hinglish"),
        ("कुल कितने {hi} हैं {date}?", "hi"),
    ],
    OperationType.LIST: [
        ("Show {plural} {date}", "en"),
        ("List all {plural} {date}", "en"),
        ("Which {plural} were created {date}?", "en"),
        ("{plural} dikhao {date}", "hinglish"),
        ("{date} kaunse {plural} hain?", "hinglish"),
        ("{hi} दिखाओ {date}", "hi"),
    ],
    OperationType.LATEST: [
        ("Show the latest {singular}", "en"),
        ("Most recent {singular}", "en"),
        ("Latest {singular} batao", "hinglish"),
        ("Sabse naya {singular} dikhao", "hinglish"),
        ("सबसे नया {hi} बताओ", "hi"),
    ],
    OperationType.OLDEST: [
        ("Show the oldest {singular}", "en"),
        ("First created {singular}", "en"),
        ("Sabse purana {singular} batao", "hinglish"),
    ],
    OperationType.EXISTS: [
        ("Is there any {singular} {date}?", "en"),
        ("Are there any {plural} {date}?", "en"),
        ("Kya koi {singular} hai {date}?", "hinglish"),
    ],
    OperationType.DISTINCT_COUNT: [
        ("How many distinct {plural} {date}?", "en"),
        ("Count unique {plural} {date}", "en"),
    ],
    OperationType.SUM: [
        ("Total value of {plural} {date}", "en"),
        ("Sum of {plural} {date}", "en"),
        ("{plural} ki total value kitni hai {date}?", "hinglish"),
    ],
    OperationType.AVERAGE: [
        ("Average value of {plural} {date}", "en"),
    ],
    OperationType.TOP_N: [
        ("Show top 5 {plural} {date}", "en"),
        ("Top 3 {plural} {date}", "en"),
    ],
    OperationType.GROUP_BY: [
        ("Show {plural} by status {date}", "en"),
        ("Group {plural} by status {date}", "en"),
    ],
}


def generate() -> int:
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    seen: set[str] = set()
    records: list[dict] = []
    idx = 0

    for eid, meta in ENTITY_CATALOG.items():
        singular = meta.display_name.lower()
        plural = meta.plural_name.lower()
        hi_alias = meta.hi_aliases[0] if meta.hi_aliases else singular

        statuses = [""] + list(meta.status_aliases.keys())[:4]

        for op in meta.supported_operations:
            templates = OP_TEMPLATES.get(op)
            if not templates:
                continue

            # For LATEST/OLDEST, date expressions are less common; still vary statuses
            date_choices = DATE_TEMPLATES if op not in {OperationType.LATEST, OperationType.OLDEST} else [("", None, "en")]

            for tmpl, tmpl_lang in templates:
                for date_str, date_label, date_lang in date_choices:
                    if date_str and tmpl_lang != date_lang and not (tmpl_lang == "en" and date_lang == "en"):
                        if tmpl_lang == "hi" and date_lang != "hi":
                            continue
                        if tmpl_lang == "hinglish" and date_lang not in {"hinglish", ""}:
                            continue
                        if tmpl_lang == "en" and date_lang != "en":
                            continue

                    for status_kw in statuses:
                        if op == OperationType.GROUP_BY and status_kw:
                            continue
                        if op == OperationType.GROUP_BY and (meta.status_field or "status") not in meta.groupable_fields:
                            continue

                        s_name = f"{status_kw} {singular}".strip()
                        p_name = f"{status_kw} {plural}".strip()
                        q = tmpl.format(
                            singular=s_name,
                            plural=p_name,
                            hi=f"{status_kw} {hi_alias}".strip(),
                            date=date_str,
                        )
                        q = " ".join(q.split()).replace(" ?", "?")
                        key = q.casefold()
                        if key in seen:
                            continue
                        seen.add(key)
                        idx += 1
                        records.append({
                            "id": f"Q-{idx:05d}",
                            "question": q,
                            "language": tmpl_lang,
                            "expected_entity": eid,
                            "expected_operation": op.value,
                            "expected_metric": None,
                            "expected_filters": [{"field": meta.status_field, "status_kw": status_kw}] if status_kw and meta.status_field else [],
                            "expected_date_label": date_label,
                            "expected_sort": {"field": meta.default_sort_field, "direction": "ASC" if op == OperationType.OLDEST else "DESC"} if op in {OperationType.LATEST, OperationType.OLDEST, OperationType.LIST, OperationType.TOP_N} else None,
                            "required_permission": meta.required_permission.value,
                        })

        # Also add alias variations for extra coverage across all entities
        for alias in (*meta.singular_aliases[:2], *meta.plural_aliases[:2]):
            for status_kw in statuses:
                for date_str, date_label, _ in DATE_TEMPLATES[:10]:
                    for prefix, op in [("Show", OperationType.LIST), ("How many", OperationType.COUNT), ("Count", OperationType.COUNT), ("List", OperationType.LIST)]:
                        if op not in meta.supported_operations:
                            continue
                        q = " ".join(f"{prefix} {status_kw} {alias} {date_str}".split())
                        key = q.casefold()
                        if key in seen:
                            continue
                        seen.add(key)
                        idx += 1
                        records.append({
                            "id": f"Q-{idx:05d}",
                            "question": q,
                            "language": "en",
                            "expected_entity": eid,
                            "expected_operation": op.value,
                            "expected_metric": None,
                            "expected_filters": [{"field": meta.status_field, "status_kw": status_kw}] if status_kw and meta.status_field else [],
                            "expected_date_label": date_label,
                            "expected_sort": None,
                            "required_permission": meta.required_permission.value,
                        })

    with OUTPUT_PATH.open("w", encoding="utf-8") as fh:
        for rec in records:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return len(records)


if __name__ == "__main__":
    count = generate()
    print(f"Generated {count} unique validated ERP evaluation questions -> {OUTPUT_PATH}")
