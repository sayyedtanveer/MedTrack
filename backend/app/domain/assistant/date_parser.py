"""Tenant-timezone-aware natural-language date and time expression parser."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from backend.app.domain.assistant.query_spec import DateRangeSpec, FilterOperator


@dataclass(frozen=True)
class ParsedDatePhrase:
    label: str
    start_date: date | None
    end_date: date | None
    operator: FilterOperator
    matched_span: tuple[int, int]


_MONTH_NAMES = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}

# Ordered longest/most-specific first
_RELATIVE_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(?:last|past|previous)\s+90\s+days\b|\bpichle\s+90\s+din\b", re.I), "LAST_90_DAYS"),
    (re.compile(r"\b(?:last|past|previous)\s+30\s+days\b|\bpichle\s+30\s+din\b", re.I), "LAST_30_DAYS"),
    (re.compile(r"\b(?:last|past|previous)\s+7\s+days\b|\bpichle\s+7\s+din\b", re.I), "LAST_7_DAYS"),
    (re.compile(r"\b(?:last|previous)\s+week\b|\bpichle\s+(?:hafte|week|saptah)\b|पिछले\s+(?:हफ्ते|सप्ताह)", re.I), "LAST_WEEK"),
    (re.compile(r"\b(?:this|current)\s+week\b|\b(?:is|iss|es)\s+(?:hafte|week|saptah)\b|इस\s+(?:हफ्ते|सप्ताह)", re.I), "CURRENT_WEEK"),
    (re.compile(r"\b(?:last|previous)\s+month\b|\bpichle\s+(?:mahine|month|maheene)\b|पिछले\s+महीने", re.I), "LAST_MONTH"),
    (re.compile(r"\b(?:this|current)\s+month\b|\b(?:is|iss|es)\s+(?:mahine|month|maheene)\b|इस\s+महीने", re.I), "CURRENT_MONTH"),
    (re.compile(r"\b(?:last|previous)\s+quarter\b|\bpichle\s+quarter\b", re.I), "LAST_QUARTER"),
    (re.compile(r"\b(?:this|current)\s+quarter\b|\b(?:is|iss)\s+quarter\b", re.I), "CURRENT_QUARTER"),
    (re.compile(r"\b(?:last|previous)\s+year\b|\bpichle\s+(?:saal|year)\b|पिछले\s+साल", re.I), "LAST_YEAR"),
    (re.compile(r"\b(?:this|current)\s+year\b|\b(?:is|iss|es)\s+(?:saal|year)\b|इस\s+साल", re.I), "CURRENT_YEAR"),
    (re.compile(r"\btomorrow(?:'s|s)?\b|\baane\s+wala\s+kal\b", re.I), "TOMORROW"),
    (re.compile(r"\byesterday(?:'s|s)?\b|\bkal\s+(?:ka|ki|ke|ko|wala)?\b|\bbeeta\s+kal\b|बीता\s+कल", re.I), "YESTERDAY"),
    (re.compile(r"\btoday(?:'s|s)?\b|\baaj\b|आज", re.I), "TODAY"),
)

_BETWEEN_ISO = re.compile(
    r"\b(?:between|from)\s+(\d{4}-\d{2}-\d{2})\s+(?:and|to)\s+(\d{4}-\d{2}-\d{2})\b", re.I
)
_BEFORE_ISO = re.compile(r"\b(?:before|prior\s+to|se\s+pehle)\s+(\d{4}-\d{2}-\d{2})\b", re.I)
_AFTER_ISO = re.compile(r"\b(?:after|since|ke\s+baad)\s+(\d{4}-\d{2}-\d{2})\b", re.I)
_EXPLICIT_ISO = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")


def tenant_today(tz_name: str | None = None) -> date:
    if tz_name:
        try:
            return datetime.now(ZoneInfo(tz_name)).date()
        except Exception:
            pass
    return datetime.now(ZoneInfo("Asia/Kolkata")).date()


def resolve_relative_range(label: str, today: date) -> tuple[date, date]:
    if label == "TODAY":
        return today, today
    if label == "YESTERDAY":
        d = today - timedelta(days=1)
        return d, d
    if label == "TOMORROW":
        d = today + timedelta(days=1)
        return d, d
    if label == "CURRENT_WEEK":
        start = today - timedelta(days=today.weekday())
        return start, start + timedelta(days=6)
    if label == "LAST_WEEK":
        start = today - timedelta(days=today.weekday() + 7)
        return start, start + timedelta(days=6)
    if label == "CURRENT_MONTH":
        start = today.replace(day=1)
        next_m = (start.replace(day=28) + timedelta(days=4)).replace(day=1)
        return start, next_m - timedelta(days=1)
    if label == "LAST_MONTH":
        first_this = today.replace(day=1)
        end = first_this - timedelta(days=1)
        return end.replace(day=1), end
    if label == "CURRENT_QUARTER":
        q_start_month = ((today.month - 1) // 3) * 3 + 1
        start = date(today.year, q_start_month, 1)
        end_m = q_start_month + 2
        next_m = (date(today.year, end_m, 28) + timedelta(days=4)).replace(day=1)
        return start, next_m - timedelta(days=1)
    if label == "LAST_QUARTER":
        q_idx = (today.month - 1) // 3
        if q_idx == 0:
            return date(today.year - 1, 10, 1), date(today.year - 1, 12, 31)
        q_start_month = (q_idx - 1) * 3 + 1
        start = date(today.year, q_start_month, 1)
        next_m = (date(today.year, q_start_month + 2, 28) + timedelta(days=4)).replace(day=1)
        return start, next_m - timedelta(days=1)
    if label == "CURRENT_YEAR":
        return date(today.year, 1, 1), date(today.year, 12, 31)
    if label == "LAST_YEAR":
        return date(today.year - 1, 1, 1), date(today.year - 1, 12, 31)
    if label == "LAST_7_DAYS":
        return today - timedelta(days=6), today
    if label == "LAST_30_DAYS":
        return today - timedelta(days=29), today
    if label == "LAST_90_DAYS":
        return today - timedelta(days=89), today
    return today, today


def parse_date_expression(text: str, tz_name: str | None = None) -> ParsedDatePhrase | None:
    today = tenant_today(tz_name)

    m = _BETWEEN_ISO.search(text)
    if m:
        try:
            s, e = date.fromisoformat(m.group(1)), date.fromisoformat(m.group(2))
            if s <= e:
                return ParsedDatePhrase("EXPLICIT_RANGE", s, e, FilterOperator.BETWEEN, m.span())
        except ValueError:
            pass

    m = _BEFORE_ISO.search(text)
    if m:
        try:
            d = date.fromisoformat(m.group(1))
            return ParsedDatePhrase("BEFORE_DATE", None, d, FilterOperator.BEFORE, m.span())
        except ValueError:
            pass

    m = _AFTER_ISO.search(text)
    if m:
        try:
            d = date.fromisoformat(m.group(1))
            return ParsedDatePhrase("AFTER_DATE", d, None, FilterOperator.AFTER, m.span())
        except ValueError:
            pass

    m = _EXPLICIT_ISO.search(text)
    if m:
        try:
            d = date.fromisoformat(m.group(1))
            return ParsedDatePhrase("EXPLICIT_DATE", d, d, FilterOperator.IN_DATE_RANGE, m.span())
        except ValueError:
            pass

    for pattern, label in _RELATIVE_PATTERNS:
        m = pattern.search(text)
        if m:
            s, e = resolve_relative_range(label, today)
            return ParsedDatePhrase(label, s, e, FilterOperator.IN_DATE_RANGE, m.span())

    return None


def build_date_range_spec(parsed: ParsedDatePhrase, field: str) -> DateRangeSpec:
    return DateRangeSpec(
        label=parsed.label,
        field=field,
        start_date=parsed.start_date,
        end_date=parsed.end_date,
        operator=parsed.operator,
    )
