"""Reusable structured response builder for MedTrack Smart Assistant."""

from __future__ import annotations

from typing import Any

from backend.app.application.assistant.query_executor import ExecutionResult
from backend.app.domain.assistant.entity_catalog import EntityMetadata
from backend.app.domain.assistant.metric_registry import METRIC_REGISTRY
from backend.app.domain.assistant.query_spec import OperationType, QuerySpec


def _fmt_num(val: float | int | None) -> str:
    if val is None:
        return "0"
    if isinstance(val, int) or float(val).is_integer():
        return f"{int(val):,}"
    return f"{float(val):,.2f}".rstrip("0").rstrip(".")


def _row_title(row: dict[str, Any], meta: EntityMetadata) -> str:
    code = row.get(meta.code_field) if meta.code_field else None
    name = row.get(meta.name_field) if meta.name_field else None
    if code and name and str(code) != str(name):
        return f"{code} · {name}"
    return str(code or name or row.get("id", "Record"))


def _row_summary_parts(row: dict[str, Any], meta: EntityMetadata) -> list[str]:
    parts: list[str] = []
    skip = {"id", meta.code_field, meta.name_field}
    for key, val in row.items():
        if key in skip or val is None or val == "":
            continue
        label = key.replace("_", " ").title()
        if isinstance(val, bool):
            val_str = "Active" if val else "Inactive"
        elif isinstance(val, (int, float)):
            val_str = _fmt_num(val)
        else:
            val_str = str(val)
        parts.append(f"{label}: {val_str}")
    return parts[:4]


def _detail_href(row: dict[str, Any], meta: EntityMetadata) -> str:
    rid = row.get("id")
    if meta.detail_route_template and rid:
        return meta.detail_route_template.format(id=rid)
    return meta.frontend_route


def _suggested_followups(spec: QuerySpec, meta: EntityMetadata) -> list[str]:
    suggestions: list[str] = []
    if meta.entity_id == "WORK_ORDER":
        suggestions.extend(["Iska BOM dikhao", "Sirf pending wale", "Total kitne hain?", "Is hafte ke"])
    elif meta.entity_id == "BOM":
        suggestions.extend(["Show active BOMs", "Latest BOM batao", "BOM components kitne hain?"])
    elif meta.entity_id == "RAW_MATERIAL":
        suggestions.extend(["Kaunsa maal khatam hone wala hai?", "Available stock kitna hai?", "Reserved stock kitna hai?"])
    elif meta.entity_id == "PURCHASE_ORDER":
        suggestions.extend(["Which POs are waiting for GRN?", "Latest GRN batao", "Pending PO kitne hain?"])
    elif meta.entity_id == "SALES_ORDER":
        suggestions.extend(["Total pending sales orders.", "Is mahine total sales order value kitni hai?", "Show latest sales order."])
    elif meta.entity_id == "INVOICE":
        suggestions.extend(["Total outstanding receivable amount.", "Show overdue invoices", "Show latest invoice."])
    else:
        for rel_target in list(meta.allowed_relationships.keys())[:2]:
            suggestions.append(f"Show related {rel_target.replace('_', ' ').lower()}s")
        if OperationType.COUNT in meta.supported_operations and spec.operation != OperationType.COUNT:
            suggestions.append(f"Total {meta.plural_name.lower()} kitne hain?")
        if OperationType.LATEST in meta.supported_operations and spec.operation != OperationType.LATEST:
            suggestions.append(f"Latest {meta.display_name.lower()} batao")
    return suggestions[:4]


def build_response_payload(
    spec: QuerySpec,
    meta: EntityMetadata,
    result: ExecutionResult,
) -> dict[str, Any]:
    lang = spec.language
    metric_def = METRIC_REGISTRY.get(spec.metric) if spec.metric else None
    label_plural = meta.plural_name
    label_single = meta.display_name

    filter_notes: list[str] = []
    if spec.date_range:
        if spec.date_range.start_date and spec.date_range.end_date:
            filter_notes.append(f"{spec.date_range.field}: {spec.date_range.start_date} to {spec.date_range.end_date}")
        elif spec.date_range.start_date:
            filter_notes.append(f"{spec.date_range.field} after {spec.date_range.start_date}")
        elif spec.date_range.end_date:
            filter_notes.append(f"{spec.date_range.field} before {spec.date_range.end_date}")
    for f in spec.filters:
        val_txt = ", ".join(map(str, f.value)) if isinstance(f.value, list) else str(f.value)
        filter_notes.append(f"{f.field}: {val_txt}")
    if spec.search_text:
        filter_notes.append(f"matching '{spec.search_text}'")

    # 1. COUNT / DISTINCT_COUNT / EXISTS
    if result.operation in {OperationType.COUNT, OperationType.DISTINCT_COUNT, OperationType.EXISTS}:
        count = result.total_count
        if result.operation == OperationType.EXISTS:
            if lang in {"hi", "hinglish"}:
                text = f"Haan, {count:,} {label_plural} mile." if count else f"Koi {label_single} nahi mila."
            else:
                text = f"Yes, {count:,} matching {label_plural.lower()} found." if count else f"No matching {label_plural.lower()} found."
        else:
            if lang in {"hi", "hinglish"}:
                text = f"Total {label_plural}: {count:,}"
            else:
                text = f"There are {count:,} {label_plural.lower()} in your organization."
        if filter_notes:
            text += "\n" + " · ".join(filter_notes)
        return {
            "answer": text,
            "total_count": count,
            "results": [],
            "navigation_href": meta.frontend_route,
            "suggested_followups": _suggested_followups(spec, meta),
        }

    # 2. AGGREGATIONS (SUM, AVG, MIN, MAX)
    if result.operation in {OperationType.SUM, OperationType.AVERAGE, OperationType.MINIMUM, OperationType.MAXIMUM}:
        val_str = _fmt_num(result.aggregate_value)
        title = metric_def.display_name if metric_def else f"{result.operation.value.title()} of {label_plural}"
        if result.unit_kind == "currency":
            val_display = f"{result.currency_code} {val_str}"
        else:
            val_display = val_str
        lines = [f"{title}: {val_display} (across {result.total_count:,} records)"]
        if filter_notes:
            lines.append("Filters: " + " · ".join(filter_notes))
        return {
            "answer": "\n".join(lines),
            "total_count": result.total_count,
            "results": [],
            "navigation_href": meta.frontend_route,
            "suggested_followups": _suggested_followups(spec, meta),
        }

    # 3. GROUP_BY
    if result.operation == OperationType.GROUP_BY:
        if not result.grouped_rows:
            return {
                "answer": f"No matching {label_plural.lower()} found for grouping.",
                "total_count": 0,
                "results": [],
                "navigation_href": meta.frontend_route,
            }
        lines = [f"{label_plural} grouped by {spec.group_by} (Total: {result.total_count:,}):"]
        for g in result.grouped_rows:
            if g["value"] is not None:
                lines.append(f"• {g['group'] or 'Unassigned'}: {g['count']:,} records (Total: {_fmt_num(g['value'])})")
            else:
                lines.append(f"• {g['group'] or 'Unassigned'}: {g['count']:,}")
        return {
            "answer": "\n".join(lines),
            "total_count": result.total_count,
            "results": [],
            "navigation_href": meta.frontend_route,
            "suggested_followups": _suggested_followups(spec, meta),
        }

    # 4. LATEST / OLDEST / DETAIL (single record focus)
    if result.operation in {OperationType.LATEST, OperationType.OLDEST, OperationType.DETAIL}:
        if not result.rows:
            msg = (
                f"Koi matching {label_single} nahi mila."
                if lang in {"hi", "hinglish"}
                else f"No matching {label_single.lower()} found."
            )
            if filter_notes:
                msg += f" ({' · '.join(filter_notes)})"
            return {"answer": msg, "total_count": 0, "results": [], "navigation_href": meta.frontend_route}
        row = result.rows[0]
        title = _row_title(row, meta)
        prefix = "Latest" if result.operation == OperationType.LATEST else ("Oldest" if result.operation == OperationType.OLDEST else label_single)
        lines = [f"{prefix} {label_single}: {title}"]
        for p in _row_summary_parts(row, meta):
            lines.append(f"• {p}")
        return {
            "answer": "\n".join(lines),
            "total_count": result.total_count,
            "results": [{
                "id": str(row.get("id", title)),
                "label": title,
                "detail": " · ".join(_row_summary_parts(row, meta)),
                "href": _detail_href(row, meta),
            }],
            "navigation_href": _detail_href(row, meta),
            "suggested_followups": _suggested_followups(spec, meta),
        }

    # 5. LIST / SEARCH / TOP_N / BOTTOM_N
    if not result.rows:
        msg = (
            f"Koi {label_plural} nahi mile."
            if lang in {"hi", "hinglish"}
            else f"No matching {label_plural.lower()} found."
        )
        if filter_notes:
            msg += f" ({' · '.join(filter_notes)})"
        return {"answer": msg, "total_count": 0, "results": [], "navigation_href": meta.frontend_route}

    showing = f"Showing {len(result.rows)} of {result.total_count:,} {label_plural.lower()}"
    if filter_notes:
        showing += f" ({' · '.join(filter_notes)})"
    lines = [showing + ":"]
    formatted_results: list[dict[str, str]] = []
    for row in result.rows:
        title = _row_title(row, meta)
        detail = " · ".join(_row_summary_parts(row, meta))
        lines.append(f"• {title}" + (f" — {detail}" if detail else ""))
        formatted_results.append({
            "id": str(row.get("id", title)),
            "label": title,
            "detail": detail,
            "href": _detail_href(row, meta),
        })
    return {
        "answer": "\n".join(lines),
        "total_count": result.total_count,
        "results": formatted_results,
        "navigation_href": meta.frontend_route,
        "suggested_followups": _suggested_followups(spec, meta),
    }
