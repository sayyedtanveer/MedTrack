"""Typed, validated structured query specification for MedTrack Smart Assistant."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from enum import Enum
from typing import Any


class OperationType(str, Enum):
    COUNT = "COUNT"
    LIST = "LIST"
    SEARCH = "SEARCH"
    DETAIL = "DETAIL"
    LATEST = "LATEST"
    OLDEST = "OLDEST"
    SUM = "SUM"
    AVERAGE = "AVERAGE"
    MINIMUM = "MINIMUM"
    MAXIMUM = "MAXIMUM"
    GROUP_BY = "GROUP_BY"
    TOP_N = "TOP_N"
    BOTTOM_N = "BOTTOM_N"
    COMPARE = "COMPARE"
    TREND = "TREND"
    EXISTS = "EXISTS"
    DISTINCT_COUNT = "DISTINCT_COUNT"


class FilterOperator(str, Enum):
    EQ = "EQ"
    NEQ = "NEQ"
    GT = "GT"
    GTE = "GTE"
    LT = "LT"
    LTE = "LTE"
    CONTAINS = "CONTAINS"
    IN = "IN"
    NOT_IN = "NOT_IN"
    IN_DATE_RANGE = "IN_DATE_RANGE"
    BEFORE = "BEFORE"
    AFTER = "AFTER"
    BETWEEN = "BETWEEN"
    IS_NULL = "IS_NULL"
    IS_NOT_NULL = "IS_NOT_NULL"


@dataclass(frozen=True)
class QueryFilter:
    field: str
    operator: FilterOperator
    value: Any


@dataclass(frozen=True)
class SortSpec:
    field: str
    direction: str = "DESC"  # ASC | DESC


@dataclass(frozen=True)
class DateRangeSpec:
    label: str  # e.g., TODAY, CURRENT_WEEK, LAST_MONTH, EXPLICIT
    field: str
    start_date: date | None = None
    end_date: date | None = None
    operator: FilterOperator = FilterOperator.IN_DATE_RANGE


@dataclass(frozen=True)
class RelationshipStep:
    target_entity: str
    join_field: str
    target_field: str
    source_id: str | None = None
    source_code: str | None = None


@dataclass
class QuerySpec:
    entity: str
    operation: OperationType
    metric: str | None = None
    filters: list[QueryFilter] = field(default_factory=list)
    date_range: DateRangeSpec | None = None
    sort: SortSpec | None = None
    limit: int = 10
    offset: int = 0
    group_by: str | None = None
    agg_field: str | None = None
    search_text: str = ""
    relationship: RelationshipStep | None = None
    comparison_period: str | None = None
    language: str = "en"
    confidence: float = 1.0
    is_followup: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "entity": self.entity,
            "operation": self.operation.value,
            "metric": self.metric,
            "filters": [
                {"field": f.field, "operator": f.operator.value, "value": f.value}
                for f in self.filters
            ],
            "date_range": {
                "label": self.date_range.label,
                "field": self.date_range.field,
                "start_date": self.date_range.start_date.isoformat() if self.date_range.start_date else None,
                "end_date": self.date_range.end_date.isoformat() if self.date_range.end_date else None,
                "operator": self.date_range.operator.value,
            } if self.date_range else None,
            "sort": {"field": self.sort.field, "direction": self.sort.direction} if self.sort else None,
            "limit": self.limit,
            "offset": self.offset,
            "group_by": self.group_by,
            "agg_field": self.agg_field,
            "search_text": self.search_text,
            "relationship": {
                "target_entity": self.relationship.target_entity,
                "join_field": self.relationship.join_field,
                "target_field": self.relationship.target_field,
                "source_id": self.relationship.source_id,
                "source_code": self.relationship.source_code,
            } if self.relationship else None,
            "comparison_period": self.comparison_period,
            "language": self.language,
            "confidence": round(self.confidence, 4),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "QuerySpec":
        filters = [
            QueryFilter(f["field"], FilterOperator(f["operator"]), f["value"])
            for f in data.get("filters", [])
        ]
        dr = data.get("date_range")
        date_range = DateRangeSpec(
            label=dr["label"],
            field=dr["field"],
            start_date=date.fromisoformat(dr["start_date"]) if dr.get("start_date") else None,
            end_date=date.fromisoformat(dr["end_date"]) if dr.get("end_date") else None,
            operator=FilterOperator(dr.get("operator", "IN_DATE_RANGE")),
        ) if dr else None
        s = data.get("sort")
        sort = SortSpec(s["field"], s.get("direction", "DESC")) if s else None
        rel = data.get("relationship")
        relationship = RelationshipStep(
            target_entity=rel["target_entity"],
            join_field=rel["join_field"],
            target_field=rel["target_field"],
            source_id=rel.get("source_id"),
            source_code=rel.get("source_code"),
        ) if rel else None
        return cls(
            entity=data["entity"],
            operation=OperationType(data["operation"]),
            metric=data.get("metric"),
            filters=filters,
            date_range=date_range,
            sort=sort,
            limit=data.get("limit", 10),
            offset=data.get("offset", 0),
            group_by=data.get("group_by"),
            agg_field=data.get("agg_field"),
            search_text=data.get("search_text", ""),
            relationship=relationship,
            comparison_period=data.get("comparison_period"),
            language=data.get("language", "en"),
            confidence=data.get("confidence", 1.0),
        )
