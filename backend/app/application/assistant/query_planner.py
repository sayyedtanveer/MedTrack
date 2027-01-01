"""Secure query planner validating QuerySpec against catalog, permissions, and limits."""

from __future__ import annotations

from dataclasses import dataclass

from typing import Protocol

from backend.app.domain.assistant.entity_catalog import ENTITY_CATALOG, EntityMetadata
from backend.app.domain.assistant.metric_registry import METRIC_REGISTRY
from backend.app.domain.assistant.query_spec import OperationType, QuerySpec


class PermissionChecker(Protocol):
    def allows(self, permission: str) -> bool: ...


@dataclass(frozen=True)
class PlannedQuery:
    spec: QuerySpec
    meta: EntityMetadata
    authorized: bool
    rejection_reason: str | None = None
    missing_permission: str | None = None


MAX_QUERY_LIMIT = 50


def plan_query(spec: QuerySpec, permissions: PermissionChecker) -> PlannedQuery:
    meta = ENTITY_CATALOG.get(spec.entity)
    if meta is None:
        return PlannedQuery(spec, ENTITY_CATALOG["WORK_ORDER"], False, f"Unsupported entity: {spec.entity}")

    # 1. Permission check (entity + optional metric + optional relationship target)
    if not permissions.allows(meta.required_permission.value):
        return PlannedQuery(
            spec, meta, False,
            f"Access denied: missing permission '{meta.required_permission.value}' for {meta.plural_name}.",
            missing_permission=meta.required_permission.value,
        )

    if spec.metric:
        metric_def = METRIC_REGISTRY.get(spec.metric)
        if metric_def and not permissions.allows(metric_def.required_permission.value):
            return PlannedQuery(
                spec, meta, False,
                f"Access denied: missing permission '{metric_def.required_permission.value}' for {metric_def.display_name}.",
                missing_permission=metric_def.required_permission.value,
            )

    if spec.relationship:
        rel_def = meta.allowed_relationships.get(spec.relationship.target_entity)
        if rel_def is None:
            return PlannedQuery(
                spec, meta, False,
                f"Relationship from {meta.display_name} to {spec.relationship.target_entity} is not supported.",
            )
        target_meta = ENTITY_CATALOG.get(rel_def.target_entity)
        if target_meta and not permissions.allows(target_meta.required_permission.value):
            return PlannedQuery(
                spec, meta, False,
                f"Access denied: missing permission '{target_meta.required_permission.value}'.",
                missing_permission=target_meta.required_permission.value,
            )

    # 2. Operation validation
    if spec.operation not in meta.supported_operations:
        # Gracefully downgrade unsupported aggregate/trend if possible, else reject
        return PlannedQuery(
            spec, meta, False,
            f"Operation {spec.operation.value} is not supported for {meta.plural_name}.",
        )

    # 3. Field allowlist validation
    for f in spec.filters:
        if f.field not in meta.filterable_fields and f.field != meta.status_field:
            return PlannedQuery(spec, meta, False, f"Field '{f.field}' cannot be filtered on {meta.plural_name}.")

    if spec.date_range and spec.date_range.field not in meta.date_fields:
        return PlannedQuery(spec, meta, False, f"Date field '{spec.date_range.field}' is not valid for {meta.plural_name}.")

    if spec.sort and spec.sort.field not in meta.sortable_fields:
        return PlannedQuery(spec, meta, False, f"Field '{spec.sort.field}' cannot be sorted on {meta.plural_name}.")

    if spec.group_by and spec.group_by not in meta.groupable_fields:
        return PlannedQuery(spec, meta, False, f"Grouping by '{spec.group_by}' is not supported on {meta.plural_name}.")

    if spec.operation in {OperationType.SUM, OperationType.AVERAGE, OperationType.MINIMUM, OperationType.MAXIMUM}:
        if spec.agg_field and spec.agg_field not in meta.aggregation_fields:
            return PlannedQuery(
                spec, meta, False,
                f"Aggregation on '{spec.agg_field}' is not supported for {meta.plural_name}.",
            )

    # 4. Clamp pagination limits
    spec.limit = max(1, min(spec.limit, MAX_QUERY_LIMIT))
    spec.offset = max(0, spec.offset)

    return PlannedQuery(spec=spec, meta=meta, authorized=True)
