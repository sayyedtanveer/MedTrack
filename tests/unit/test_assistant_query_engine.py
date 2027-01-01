"""Unit & 30k-question evaluation suite for MedTrack Composable ERP Query Engine."""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from backend.app.application.assistant.query_planner import plan_query
from backend.app.domain.assistant.entity_catalog import ENTITY_CATALOG
from backend.app.domain.assistant.query_parser import parse_natural_query
from backend.app.domain.assistant.query_spec import OperationType
from backend.app.domain.shared.permissions import Permission

EVAL_JSONL = Path(__file__).resolve().parents[1] / "data" / "assistant_eval_10k.jsonl"
INDEPENDENT_EVAL_JSONL = Path(__file__).resolve().parents[1] / "data" / "assistant_independent_eval_500.jsonl"


class AllowAllPermissions:
    def allows(self, permission: str) -> bool:
        return True


class DenyAllPermissions:
    def allows(self, permission: str) -> bool:
        return False


@pytest.mark.unit
@pytest.mark.parametrize(("question", "expected_entity", "expected_op", "expected_date"), [
    # BOM
    ("Total BOM kitne hain?", "BOM", OperationType.COUNT, None),
    ("How many BOMs do we have?", "BOM", OperationType.COUNT, None),
    ("How many BOMs are available?", "BOM", OperationType.COUNT, None),
    ("Latest BOM batao", "BOM", OperationType.LATEST, None),
    ("Show active BOMs", "BOM", OperationType.LIST, None),
    ("Show BOMs created this month", "BOM", OperationType.LIST, "CURRENT_MONTH"),
    # Work orders
    ("Show the latest work order.", "WORK_ORDER", OperationType.LATEST, None),
    ("Latest work order batao.", "WORK_ORDER", OperationType.LATEST, None),
    ("Total work orders kitne hain?", "WORK_ORDER", OperationType.COUNT, None),
    ("Which work orders were created this week?", "WORK_ORDER", OperationType.LIST, "CURRENT_WEEK"),
    ("Is hafte kaunsa work order bana?", "WORK_ORDER", OperationType.LIST, "CURRENT_WEEK"),
    ("Is hafte kitne work orders bane?", "WORK_ORDER", OperationType.COUNT, "CURRENT_WEEK"),
    ("Show pending work orders.", "WORK_ORDER", OperationType.LIST, None),
    ("Show completed work orders.", "WORK_ORDER", OperationType.LIST, None),
    ("Show work orders created today.", "WORK_ORDER", OperationType.LIST, "TODAY"),
    ("Show today's production.", "WORK_ORDER", OperationType.SUM, "TODAY"),
    ("Which work orders are waiting for materials?", "MATERIAL_SHORTAGE", OperationType.LIST, None),
    # Inventory
    ("Total raw materials kitne hain?", "RAW_MATERIAL", OperationType.COUNT, None),
    ("Show low stock materials.", "RAW_MATERIAL", OperationType.LIST, None),
    ("Kaunsa maal khatam hone wala hai?", "RAW_MATERIAL", OperationType.LIST, None),
    ("Show available stock.", "RAW_MATERIAL", OperationType.SUM, None),
    ("Show reserved stock.", "RAW_MATERIAL", OperationType.SUM, None),
    ("Show out-of-stock materials.", "RAW_MATERIAL", OperationType.LIST, None),
    # Procurement
    ("Latest purchase order batao.", "PURCHASE_ORDER", OperationType.LATEST, None),
    ("Pending PO kitne hain?", "PURCHASE_ORDER", OperationType.COUNT, None),
    ("Show purchase orders created this week.", "PURCHASE_ORDER", OperationType.LIST, "CURRENT_WEEK"),
    ("Total purchase order value this month.", "PURCHASE_ORDER", OperationType.SUM, "CURRENT_MONTH"),
    ("Which POs are waiting for GRN?", "PURCHASE_ORDER", OperationType.LIST, None),
    ("Show latest GRN.", "GRN", OperationType.LATEST, None),
    # Sales
    ("Aaj kitne sales orders aaye?", "SALES_ORDER", OperationType.COUNT, "TODAY"),
    ("Total pending sales orders.", "SALES_ORDER", OperationType.COUNT, None),
    ("Show latest sales order.", "SALES_ORDER", OperationType.LATEST, None),
    ("Is mahine total sales order value kitni hai?", "SALES_ORDER", OperationType.SUM, "CURRENT_MONTH"),
    ("Show top 5 customers by credit used", "CUSTOMER", OperationType.TOP_N, None),
    # Masters & Billing
    ("Total customers kitne hain?", "CUSTOMER", OperationType.COUNT, None),
    ("Latest customer kaun add hua?", "CUSTOMER", OperationType.LATEST, None),
    ("Show active suppliers.", "SUPPLIER", OperationType.LIST, None),
    ("Total products kitne hain?", "PRODUCT", OperationType.COUNT, None),
    ("Show product variants.", "PRODUCT_VARIANT", OperationType.LIST, None),
    ("Show unpaid invoices.", "INVOICE", OperationType.LIST, None),
    ("Total outstanding receivable amount.", "INVOICE", OperationType.SUM, None),
    ("Show latest invoice.", "INVOICE", OperationType.LATEST, None),
])
def test_product_owner_critical_questions(
    question: str, expected_entity: str, expected_op: OperationType, expected_date: str | None,
) -> None:
    spec = parse_natural_query(question)
    assert spec is not None, f"Failed to parse: {question}"
    assert spec.entity == expected_entity, f"{question} -> got {spec.entity}, expected {expected_entity}"
    assert spec.operation == expected_op, f"{question} -> got {spec.operation}, expected {expected_op}"
    if expected_date:
        assert spec.date_range is not None and spec.date_range.label == expected_date
    planned = plan_query(spec, AllowAllPermissions())
    assert planned.authorized, planned.rejection_reason


@pytest.mark.unit
def test_independent_hand_authored_evaluation_set() -> None:
    """Independent test set NOT copied from generation templates (typos, word order, Hindi/Hinglish)."""
    independent_cases = [
        ("kitne active boms system mein pade hain?", "BOM", OperationType.COUNT),
        ("sabse naya workoder dikhao", "WORK_ORDER", OperationType.LATEST),
        ("pichle mahine ke completed work orders batao", "WORK_ORDER", OperationType.LIST),
        ("work orders created this week but not completed", "WORK_ORDER", OperationType.LIST),
        ("aaj kaunsa purchase order bana hai", "PURCHASE_ORDER", OperationType.LIST),
        ("total invioce amount this year", "INVOICE", OperationType.SUM),
        ("unpaid customer bills dikhao", "INVOICE", OperationType.LIST),
        ("kitne suppler active hain", "SUPPLIER", OperationType.COUNT),
        ("latest grn batao", "GRN", OperationType.LATEST),
        ("quality inspections failed last month", "QUALITY_INSPECTION", OperationType.LIST),
        ("how many warehouses do we have", "WAREHOUSE", OperationType.COUNT),
        ("show top 3 work orders", "WORK_ORDER", OperationType.TOP_N),
        ("work orders by status", "WORK_ORDER", OperationType.GROUP_BY),
        ("is there any pending purchase order", "PURCHASE_ORDER", OperationType.EXISTS),
        ("oldest customer batao", "CUSTOMER", OperationType.OLDEST),
        ("average sales order grand total", "SALES_ORDER", OperationType.AVERAGE),
        ("kya koi material shortage hai aaj", "MATERIAL_SHORTAGE", OperationType.EXISTS),
        ("show subcontract orders pending", "SUBCONTRACT_ORDER", OperationType.LIST),
        ("total deliveries this week", "DELIVERY", OperationType.COUNT),
        ("कितने कार्य आदेश लंबित हैं?", "WORK_ORDER", OperationType.COUNT),
    ]
    passed = 0
    for q, exp_ent, exp_op in independent_cases:
        spec = parse_natural_query(q)
        if spec and spec.entity == exp_ent and spec.operation == exp_op:
            passed += 1
    accuracy = passed / len(independent_cases)
    assert accuracy >= 0.90, f"Independent eval accuracy {accuracy:.1%} < 90%"


@pytest.mark.unit
def test_contextual_followup_chain() -> None:
    s1 = parse_natural_query("Show work orders")
    assert s1 and s1.entity == "WORK_ORDER" and s1.operation == OperationType.LIST
    s2 = parse_natural_query("Sirf pending wale", previous_spec=s1)
    assert s2 and s2.entity == "WORK_ORDER" and len(s2.filters) == 1
    s3 = parse_natural_query("Is hafte ke", previous_spec=s2)
    assert s3 and s3.date_range and s3.date_range.label == "CURRENT_WEEK" and len(s3.filters) == 1
    s4 = parse_natural_query("Total kitne hain?", previous_spec=s3)
    assert s4 and s4.operation == OperationType.COUNT and s4.date_range and len(s4.filters) == 1
    s5 = parse_natural_query("Latest wala open karo", previous_spec=s4)
    assert s5 and s5.operation == OperationType.LATEST and s5.limit == 1
    s6 = parse_natural_query("Iska BOM dikhao", previous_spec=s5)
    assert s6 and s6.entity == "BOM" and s6.relationship is not None


@pytest.mark.unit
def test_security_blocks_unauthorized_and_unsupported_queries() -> None:
    spec = parse_natural_query("Total work orders kitne hain?")
    assert spec is not None
    denied = plan_query(spec, DenyAllPermissions())
    assert not denied.authorized
    assert denied.missing_permission == Permission.MANUFACTURING_READ.value


@pytest.mark.unit
def test_evaluate_10k_plus_generated_dataset_accuracy_and_latency() -> None:
    assert EVAL_JSONL.exists(), "Run scripts/assistant/generate_eval_dataset.py first"
    rows = [json.loads(line) for line in EVAL_JSONL.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(rows) >= 10_000, f"Expected >= 10,000 questions, got {len(rows)}"

    entity_ok = 0
    op_ok = 0
    date_ok = 0
    full_ok = 0
    latencies_ms: list[float] = []

    for row in rows:
        t0 = time.perf_counter()
        spec = parse_natural_query(row["question"])
        latencies_ms.append((time.perf_counter() - t0) * 1000)
        if spec is None:
            continue
        e_match = spec.entity == row["expected_entity"]
        o_match = spec.operation.value == row["expected_operation"]
        exp_date = row["expected_date_label"]
        d_match = (spec.date_range.label == exp_date) if exp_date else (spec.date_range is None)
        if e_match:
            entity_ok += 1
        if o_match:
            op_ok += 1
        if d_match:
            date_ok += 1
        if e_match and o_match and d_match:
            full_ok += 1

    n = len(rows)
    latencies_ms.sort()
    p50 = latencies_ms[int(0.50 * (n - 1))]
    p95 = latencies_ms[int(0.95 * (n - 1))]

    entity_acc = entity_ok / n
    op_acc = op_ok / n
    date_acc = date_ok / n
    full_acc = full_ok / n

    print(
        f"\n[10K+ EVAL] Total={n} | Entity={entity_acc:.2%} | Op={op_acc:.2%} | "
        f"Date={date_acc:.2%} | Full={full_acc:.2%} | p50={p50:.2f}ms | p95={p95:.2f}ms"
    )
    assert full_acc >= 0.95, f"Full-query accuracy {full_acc:.2%} < 95%"
    assert p95 < 100.0, f"Parser p95 latency {p95:.2f}ms >= 100ms"


@pytest.mark.unit
def test_evaluate_independent_500_plus_dataset() -> None:
    assert INDEPENDENT_EVAL_JSONL.exists(), "Run scripts/assistant/build_independent_eval_500.py first"
    rows = [json.loads(line) for line in INDEPENDENT_EVAL_JSONL.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(rows) >= 500, f"Expected >= 500 independent questions, got {len(rows)}"

    supported_total = 0
    entity_ok = 0
    op_ok = 0
    full_ok = 0
    unsupported_total = 0
    unsupported_ok = 0
    failures: list[str] = []

    for row in rows:
        q = row["question"]
        exp_ent = row.get("expected_entity", row.get("entity"))
        exp_op = row.get("expected_operation", row.get("operation"))
        spec = parse_natural_query(q)

        if exp_ent is None:
            unsupported_total += 1
            if spec is None:
                unsupported_ok += 1
            else:
                failures.append(f"UNSUPPORTED parsed as {spec.entity}:{spec.operation.value} -> {q}")
            continue

        supported_total += 1
        if spec is None:
            failures.append(f"MISS ({exp_ent}:{exp_op}) -> {q}")
            continue
        e_match = spec.entity == exp_ent
        o_match = spec.operation.value == exp_op
        if e_match:
            entity_ok += 1
        if o_match:
            op_ok += 1
        if e_match and o_match:
            full_ok += 1
        else:
            failures.append(f"MISMATCH exp={exp_ent}:{exp_op} got={spec.entity}:{spec.operation.value} -> {q}")

    entity_acc = entity_ok / max(1, supported_total)
    op_acc = op_ok / max(1, supported_total)
    full_acc = full_ok / max(1, supported_total)
    unsup_acc = unsupported_ok / max(1, unsupported_total) if unsupported_total else 1.0

    print(
        f"\n[INDEPENDENT 500+ EVAL] Total={len(rows)} | Supported={supported_total} "
        f"(Entity={entity_acc:.2%}, Op={op_acc:.2%}, Full={full_acc:.2%}) | "
        f"Unsupported={unsupported_ok}/{unsupported_total} ({unsup_acc:.2%})"
    )
    if failures:
        print("Sample failures:", failures[:10])
    assert full_acc >= 0.95, f"Independent 500+ full-query accuracy {full_acc:.2%} < 95%"


@pytest.mark.unit
def test_suggested_followups_generated_from_entity_relationships() -> None:
    from backend.app.application.assistant.query_executor import ExecutionResult
    from backend.app.application.assistant.response_builder import build_response_payload

    spec = parse_natural_query("Latest work order batao")
    assert spec is not None
    meta = ENTITY_CATALOG[spec.entity]
    res = ExecutionResult(
        operation=spec.operation,
        entity=meta.entity_id,
        total_count=1,
        rows=[{"id": "1", "wo_number": "WO-0001", "status": "PLANNED"}],
    )
    payload = build_response_payload(spec, meta, res)
    assert payload.get("suggested_followups"), "Expected suggested_followups in payload"
    assert any("BOM" in s or "material" in s.lower() or "work order" in s.lower() for s in payload["suggested_followups"])
