"""Secure SQLAlchemy async query executor for validated PlannedQuery."""

from __future__ import annotations

import importlib
from dataclasses import dataclass, field
from datetime import date, datetime, time, timezone
from decimal import Decimal
from functools import lru_cache
from typing import Any
from uuid import UUID

from sqlalchemy import Date, DateTime, String, case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.application.assistant.query_planner import PlannedQuery
from backend.app.domain.assistant.entity_catalog import ENTITY_CATALOG, EntityMetadata
from backend.app.domain.assistant.metric_registry import METRIC_REGISTRY
from backend.app.domain.assistant.query_spec import FilterOperator, OperationType, QueryFilter


@dataclass
class ExecutionResult:
    operation: OperationType
    entity: str
    total_count: int = 0
    rows: list[dict[str, Any]] = field(default_factory=list)
    aggregate_value: float | int | None = None
    grouped_rows: list[dict[str, Any]] = field(default_factory=list)
    unit_kind: str = "count"
    currency_code: str = "INR"
    adapter_name: str = "sqlalchemy_generic_adapter"


@lru_cache(maxsize=64)
def _load_model(model_path: str) -> Any:
    module_path, _, class_name = model_path.rpartition(".")
    mod = importlib.import_module(module_path)
    return getattr(mod, class_name)


def _serialize_val(val: Any) -> Any:
    if val is None:
        return None
    if isinstance(val, UUID):
        return str(val)
    if isinstance(val, Decimal):
        return float(val)
    if isinstance(val, (datetime, date)):
        return val.isoformat()
    return val


def _apply_date_filter(col: Any, dr_start: date | None, dr_end: date | None, op: FilterOperator) -> list[Any]:
    col_type = getattr(col, "type", None)
    is_dt = isinstance(col_type, DateTime)
    is_str = isinstance(col_type, String)
    conds: list[Any] = []

    def _bound_start(d: date) -> Any:
        if is_dt:
            return datetime.combine(d, time.min)
        if is_str:
            return d.isoformat()
        return d

    def _bound_end(d: date) -> Any:
        if is_dt:
            return datetime.combine(d, time.max)
        if is_str:
            return d.isoformat()
        return d

    if op in {FilterOperator.IN_DATE_RANGE, FilterOperator.BETWEEN}:
        if dr_start is not None:
            conds.append(col >= _bound_start(dr_start))
        if dr_end is not None:
            conds.append(col <= _bound_end(dr_end))
    elif op == FilterOperator.BEFORE and dr_end is not None:
        conds.append(col < _bound_start(dr_end))
    elif op == FilterOperator.AFTER and dr_start is not None:
        conds.append(col > _bound_end(dr_start))
    return conds


def _build_conditions(
    model: Any,
    meta: EntityMetadata,
    tenant_id: UUID,
    filters: list[QueryFilter],
    search_text: str,
    date_range: Any,
    metric_id: str | None,
) -> list[Any]:
    conditions: list[Any] = [model.tenant_id == tenant_id]
    if meta.has_soft_delete and hasattr(model, "is_deleted"):
        conditions.append(model.is_deleted.is_(False))

    for col_name, val in meta.default_filters:
        if hasattr(model, col_name):
            conditions.append(getattr(model, col_name) == val)

    for f in filters:
        if not hasattr(model, f.field):
            continue
        col = getattr(model, f.field)
        if f.operator == FilterOperator.EQ:
            conditions.append(col == f.value)
        elif f.operator == FilterOperator.NEQ:
            conditions.append(col != f.value)
        elif f.operator == FilterOperator.IN:
            conditions.append(col.in_(f.value))
        elif f.operator == FilterOperator.NOT_IN:
            conditions.append(~col.in_(f.value))
        elif f.operator == FilterOperator.GT:
            conditions.append(col > f.value)
        elif f.operator == FilterOperator.GTE:
            conditions.append(col >= f.value)
        elif f.operator == FilterOperator.LT:
            conditions.append(col < f.value)
        elif f.operator == FilterOperator.LTE:
            conditions.append(col <= f.value)
        elif f.operator == FilterOperator.CONTAINS:
            conditions.append(col.ilike(f"%{f.value}%"))
        elif f.operator == FilterOperator.IS_NULL:
            conditions.append(col.is_(None))
        elif f.operator == FilterOperator.IS_NOT_NULL:
            conditions.append(col.is_not(None))

    if date_range is not None and hasattr(model, date_range.field):
        col = getattr(model, date_range.field)
        conditions.extend(_apply_date_filter(col, date_range.start_date, date_range.end_date, date_range.operator))

    if search_text and meta.searchable_fields:
        pattern = f"%{search_text}%"
        search_clauses = [
            getattr(model, sf).ilike(pattern)
            for sf in meta.searchable_fields
            if hasattr(model, sf)
        ]
        if search_clauses:
            conditions.append(or_(*search_clauses))

    # Special metric rules
    metric_def = METRIC_REGISTRY.get(metric_id) if metric_id else None
    if metric_def and metric_def.special_rule:
        rule = metric_def.special_rule
        if rule == "low_stock" and hasattr(model, "current_stock") and hasattr(model, "reorder_level"):
            avail = func.coalesce(model.current_stock, 0) - func.coalesce(model.reserved_stock, 0)
            conditions.append(avail <= func.coalesce(model.reorder_level, 0))
            conditions.append(func.coalesce(model.reorder_level, 0) > 0)
        elif rule == "out_of_stock" and hasattr(model, "current_stock"):
            avail = func.coalesce(model.current_stock, 0) - func.coalesce(model.reserved_stock, 0)
            conditions.append(avail <= 0)
        elif rule in {"outstanding_receivable", "outstanding_payable"} and hasattr(model, "grand_total"):
            if hasattr(model, "status"):
                conditions.append(~model.status.in_(["PAID", "CANCELLED"]))
            conditions.append((func.coalesce(model.grand_total, 0) - func.coalesce(model.paid_amount, 0)) > 0)

    return conditions


async def execute_query_spec(
    session: AsyncSession,
    tenant_id: UUID,
    planned: PlannedQuery,
    *,
    previous_record_id: str | None = None,
) -> ExecutionResult:
    spec = planned.spec
    meta = planned.meta
    model = _load_model(meta.model_path)
    metric_def = METRIC_REGISTRY.get(spec.metric) if spec.metric else None
    unit_kind = metric_def.unit_kind if metric_def else "count"

    conditions = _build_conditions(
        model, meta, tenant_id, spec.filters, spec.search_text, spec.date_range, spec.metric,
    )

    # Cross-module relationship filter resolution
    if spec.relationship:
        rel = spec.relationship
        target_meta = ENTITY_CATALOG[rel.target_entity]
        target_model = _load_model(target_meta.model_path)
        t_conds = [target_model.tenant_id == tenant_id]
        if target_meta.has_soft_delete and hasattr(target_model, "is_deleted"):
            t_conds.append(target_model.is_deleted.is_(False))
        if rel.source_code and target_meta.code_field and hasattr(target_model, target_meta.code_field):
            t_conds.append(getattr(target_model, target_meta.code_field).ilike(rel.source_code))
        elif previous_record_id and hasattr(target_model, "id"):
            try:
                t_conds.append(target_model.id == UUID(previous_record_id))
            except ValueError:
                t_conds.append(target_model.id == previous_record_id)
        if hasattr(target_model, rel.target_field) and hasattr(model, rel.join_field):
            subq = select(getattr(target_model, rel.target_field)).where(*t_conds)
            conditions.append(getattr(model, rel.join_field).in_(subq))

    # 1. COUNT / EXISTS / DISTINCT_COUNT
    if spec.operation in {OperationType.COUNT, OperationType.EXISTS}:
        total = await session.scalar(select(func.count()).select_from(model).where(*conditions))
        return ExecutionResult(
            operation=spec.operation,
            entity=meta.entity_id,
            total_count=int(total or 0),
            aggregate_value=int(total or 0),
            unit_kind="count",
        )

    if spec.operation == OperationType.DISTINCT_COUNT:
        col = getattr(model, meta.code_field or meta.name_field or "id")
        total = await session.scalar(select(func.count(func.distinct(col))).where(*conditions))
        return ExecutionResult(
            operation=spec.operation,
            entity=meta.entity_id,
            total_count=int(total or 0),
            aggregate_value=int(total or 0),
            unit_kind="count",
        )

    # 2. AGGREGATIONS (SUM, AVERAGE, MINIMUM, MAXIMUM)
    if spec.operation in {OperationType.SUM, OperationType.AVERAGE, OperationType.MINIMUM, OperationType.MAXIMUM}:
        agg_expr: Any
        if metric_def and metric_def.special_rule == "available_stock":
            diff = func.coalesce(model.current_stock, 0) - func.coalesce(model.reserved_stock, 0)
            agg_expr = func.sum(case((diff > 0, diff), else_=0))
        elif metric_def and metric_def.special_rule == "inventory_valuation":
            agg_expr = func.sum(func.coalesce(model.current_stock, 0) * func.coalesce(model.current_cost, 0))
        elif metric_def and metric_def.special_rule in {"outstanding_receivable", "outstanding_payable"}:
            agg_expr = func.sum(func.coalesce(model.grand_total, 0) - func.coalesce(model.paid_amount, 0))
        else:
            col_name = spec.agg_field or meta.default_agg_field or "id"
            col = getattr(model, col_name)
            fn = {
                OperationType.SUM: func.sum,
                OperationType.AVERAGE: func.avg,
                OperationType.MINIMUM: func.min,
                OperationType.MAXIMUM: func.max,
            }[spec.operation]
            agg_expr = fn(col)

        row_count = await session.scalar(select(func.count()).select_from(model).where(*conditions))
        val = await session.scalar(select(agg_expr).where(*conditions))
        return ExecutionResult(
            operation=spec.operation,
            entity=meta.entity_id,
            total_count=int(row_count or 0),
            aggregate_value=float(val) if val is not None else 0.0,
            unit_kind=unit_kind,
        )

    # 3. GROUP_BY
    if spec.operation == OperationType.GROUP_BY and spec.group_by and hasattr(model, spec.group_by):
        gcol = getattr(model, spec.group_by)
        agg_f = spec.agg_field or meta.default_agg_field
        if agg_f and hasattr(model, agg_f):
            stmt = (
                select(gcol, func.count().label("cnt"), func.sum(getattr(model, agg_f)).label("val"))
                .where(*conditions)
                .group_by(gcol)
                .order_by(func.sum(getattr(model, agg_f)).desc())
                .limit(spec.limit)
            )
            res = await session.execute(stmt)
            grouped = [
                {"group": _serialize_val(r[0]), "count": int(r[1]), "value": float(r[2] or 0)}
                for r in res.all()
            ]
        else:
            stmt = (
                select(gcol, func.count().label("cnt"))
                .where(*conditions)
                .group_by(gcol)
                .order_by(func.count().desc())
                .limit(spec.limit)
            )
            res = await session.execute(stmt)
            grouped = [{"group": _serialize_val(r[0]), "count": int(r[1]), "value": None} for r in res.all()]

        return ExecutionResult(
            operation=spec.operation,
            entity=meta.entity_id,
            total_count=sum(g["count"] for g in grouped),
            grouped_rows=grouped,
            unit_kind=unit_kind,
        )

    # 4. LIST / SEARCH / DETAIL / LATEST / OLDEST / TOP_N / BOTTOM_N
    total = await session.scalar(select(func.count()).select_from(model).where(*conditions))
    sort_field = spec.sort.field if spec.sort and hasattr(model, spec.sort.field) else meta.default_sort_field
    sort_col = getattr(model, sort_field) if hasattr(model, sort_field) else model.id
    order_expr = sort_col.asc() if (spec.sort and spec.sort.direction == "ASC") else sort_col.desc()

    cols_to_select = [c for c in meta.result_columns if hasattr(model, c)]
    if "id" not in cols_to_select and hasattr(model, "id"):
        cols_to_select.insert(0, "id")
    select_cols = [getattr(model, c) for c in cols_to_select]

    stmt = (
        select(*select_cols)
        .where(*conditions)
        .order_by(order_expr, model.id.desc())
        .offset(spec.offset)
        .limit(spec.limit)
    )
    res = await session.execute(stmt)
    rows = [
        {col_name: _serialize_val(val) for col_name, val in zip(cols_to_select, row)}
        for row in res.all()
    ]

    return ExecutionResult(
        operation=spec.operation,
        entity=meta.entity_id,
        total_count=int(total or 0),
        rows=rows,
        unit_kind=unit_kind,
    )
