"""Composable natural-language query parser with hybrid rule + TF-IDF + fuzzy recognition."""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache

from backend.app.domain.assistant.date_parser import build_date_range_spec, parse_date_expression
from backend.app.domain.assistant.entity_catalog import ENTITY_CATALOG, EntityMetadata
from backend.app.domain.assistant.intent import normalize
from backend.app.domain.assistant.metric_registry import METRIC_REGISTRY, MetricDefinition
from backend.app.domain.assistant.query_spec import (
    FilterOperator,
    OperationType,
    QueryFilter,
    QuerySpec,
    RelationshipStep,
    SortSpec,
)

# ── Operation & Phrase Lexicons (English, Hindi, Hinglish) ───────────────────

COUNT_PHRASES = (
    "how many", "total number", "total count", "count of", "number of", "count",
    "kitne", "kitni", "kitna number", "kul kitne", "total kitne", "kitne hain", "kitni hain",
    "कितने", "कितनी", "कुल", "गिनती", "संख्या",
)
LATEST_PHRASES = (
    "latest", "last created", "most recent", "newest", "last added", "abhi wala",
    "recent wala", "sabse naya", "sabse nayi", "naya wala", "nayi wali", "haal hi",
    "सबसे नया", "सबसे नई", "नवीनतम", "अभी वाला",
)
OLDEST_PHRASES = (
    "oldest", "first created", "earliest", "sabse purana", "sabse purani", "pehle wala",
    "सबसे पुराना", "सबसे पुरानी",
)
SUM_PHRASES = (
    "total value", "total amount", "sum of", "total revenue", "kitni hai", "kitna hai",
    "total worth", "कुल राशि", "कुल मूल्य",
)
AVG_PHRASES = ("average", "avg", "mean", "ausat", "औसत")
MIN_PHRASES = ("minimum", "lowest", "cheapest", "smallest", "sabse kam", "न्यूनतम")
MAX_PHRASES = ("maximum", "highest", "largest", "costliest", "sabse zyada", "sabse jyada", "अधिकतम")
EXISTS_PHRASES = ("is there any", "are there any", "exists", "kya koi", "क्या कोई")
DISTINCT_COUNT_PHRASES = ("distinct", "unique", "alag alag", "how many different")
TREND_PHRASES = ("trend", "monthly trend", "weekly trend", "over time", "month wise", "month-wise")
COMPARE_PHRASES = ("compare", "comparison", "versus", "vs", "tulna", "तुलना")

LIST_PHRASES = (
    "show", "display", "list", "give", "fetch", "pull", "get", "which", "who",
    "dikhao", "dikha", "batao", "bata", "kaunse", "kaunsi", "kaunsa", "kaun", "mujhe chahiye",
    "दिखाओ", "दिखाइए", "बताओ", "बताइए", "कौनसे", "कौन", "सूची",
)

TOP_N_RE = re.compile(r"\b(?:top|highest|best|sabse\s+zyada)\s+(\d+|one|two|three|four|five|ten)\b", re.I)
BOTTOM_N_RE = re.compile(r"\b(?:bottom|lowest|worst|sabse\s+kam)\s+(\d+|one|two|three|four|five|ten)\b", re.I)
_WORD_NUMBERS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "ten": 10}

# Status keywords across English / Hindi / Hinglish
STATUS_KEYWORDS: dict[str, tuple[str, ...]] = {
    "pending": ("pending", "awaiting", "waiting", "unapproved", "baaki", "baki", "लंबित", "बाकी"),
    "active": ("active", "approved", "running", "live", "chalu", "सक्रिय"),
    "completed": ("completed", "complete", "finished", "done", "poora", "pura", "पूर्ण"),
    "draft": ("draft", "kachcha"),
    "released": ("released",),
    "started": ("started", "in progress", "ongoing", "chal raha"),
    "on_hold": ("on hold", "hold", "paused", "ruka"),
    "cancelled": ("cancelled", "canceled", "radd"),
    "overdue": ("overdue", "late", "past due", "delayed"),
    "unpaid": ("unpaid", "due", "outstanding", "baki"),
    "paid": ("paid", "settled"),
    "passed": ("passed", "pass"),
    "failed": ("failed", "fail", "rejected"),
    "waiting_grn": ("waiting for grn", "awaiting grn", "pending grn", "grn pending"),
}

# Context follow-up markers
FOLLOWUP_ONLY_RE = re.compile(
    r"^(?:sirf|only|just|inme se|among these|unme se|aur|and|now|ab|uska|iska|unke|iske)\b",
    re.I,
)
RESET_CONTEXT_RE = re.compile(r"^(?:reset|clear|start over|new topic|naya sawal)\b", re.I)

# Document codes (WO-001, SO-2026-01, PO-104, BOM v1.2, etc.)
CODE_RE = re.compile(r"\b([A-Za-z]{2,4}[-/]\d[\w/-]*)\b")

# Language detection
_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
_HINGLISH_MARKERS = {
    "kitne", "kitni", "kitna", "batao", "dikhao", "kaunsa", "kaunse", "kaunsi",
    "kaun", "hain", "hai", "bana", "bane", "ban", "hafte", "mahine", "saal",
    "aaj", "kal", "sirf", "wale", "wali", "iska", "uska", "maal", "samaan",
    "khatam", "hone", "wala", "kam", "hua", "hui", "aaye", "chahiye", "kul",
}


def detect_language(text: str) -> str:
    if _DEVANAGARI_RE.search(text):
        return "hi"
    words = set(normalize(text).split())
    if words & _HINGLISH_MARKERS:
        return "hinglish"
    return "en"


def _damerau_one_or_two(a: str, b: str) -> int:
    if a == b:
        return 0
    la, lb = len(a), len(b)
    if abs(la - lb) > 2 or min(la, lb) < 4:
        return 99
    # Standard DP edit distance with max 2
    dp = list(range(lb + 1))
    for i, ca in enumerate(a, 1):
        prev = dp[0]
        dp[0] = i
        for j, cb in enumerate(b, 1):
            cur = dp[j]
            if ca == cb:
                dp[j] = prev
            else:
                dp[j] = 1 + min(prev, dp[j], dp[j - 1])
            prev = cur
    return dp[lb]


def _ngram_set(text: str, n: int = 3) -> set[str]:
    padded = f" {text} "
    if len(padded) < n:
        return {padded}
    return {padded[i:i + n] for i in range(len(padded) - n + 1)}


def _jaccard_3gram(a: str, b: str) -> float:
    sa, sb = _ngram_set(a, 3), _ngram_set(b, 3)
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


@dataclass(frozen=True)
class AliasIndex:
    exact: dict[str, tuple[str, int]]  # alias -> (entity_id, priority)
    tokens: tuple[tuple[str, str], ...]  # (normalized_alias, entity_id)


@lru_cache(maxsize=1)
def _build_alias_index() -> AliasIndex:
    exact: dict[str, tuple[str, int]] = {}
    tokens: list[tuple[str, str]] = []
    # Higher priority for more specific entities
    priority_order = {
        "BOM_COMPONENT": 90,
        "WORK_ORDER": 85,
        "SALES_ORDER": 85,
        "PURCHASE_ORDER": 85,
        "SUPPLIER_INVOICE": 88,
        "SUPPLIER_QUOTATION": 88,
        "SUPPLIER_PRICE_AGREEMENT": 90,
        "MATERIAL_COST_HISTORY": 90,
        "STANDARD_COST_REVISION": 90,
        "MATERIAL_SHORTAGE": 88,
        "MATERIAL_REQUEST": 88,
        "STOCK_RESERVATION": 88,
        "INVENTORY_TRANSACTION": 88,
        "PRODUCTION_OPERATION": 85,
        "QUALITY_INSPECTION": 85,
        "SUBCONTRACT_ORDER": 88,
        "PRODUCT_VARIANT": 86,
        "FINISHED_GOOD": 84,
        "RAW_MATERIAL": 80,
        "BOM": 82,
        "GRN": 82,
        "INVOICE": 80,
        "PAYMENT": 80,
        "CUSTOMER": 80,
        "SUPPLIER": 80,
        "PRODUCT": 78,
        "WAREHOUSE": 80,
        "CATEGORY": 78,
        "DELIVERY": 80,
        "NCR": 82,
        "MRP_SUGGESTION": 82,
        "RFQ": 82,
        "DIE": 80,
        "WORKSTATION": 80,
    }
    for eid, meta in ENTITY_CATALOG.items():
        prio = priority_order.get(eid, 75)
        for raw_alias in (*meta.singular_aliases, *meta.plural_aliases, *meta.hi_aliases):
            norm = normalize(raw_alias)
            if not norm:
                continue
            prev = exact.get(norm)
            if prev is None or prio > prev[1]:
                exact[norm] = (eid, prio)
            tokens.append((norm, eid))
    return AliasIndex(exact=exact, tokens=tuple(tokens))


@lru_cache(maxsize=1)
def _tfidf_entity_vectors() -> tuple[dict[str, dict[str, float]], dict[str, float]]:
    """Build cached TF-IDF vectors (char 3-5 grams + word 1-2 grams) per entity."""
    docs: dict[str, Counter[str]] = {}
    df: Counter[str] = Counter()
    for eid, meta in ENTITY_CATALOG.items():
        bag: Counter[str] = Counter()
        phrases = (*meta.singular_aliases, *meta.plural_aliases, *meta.hi_aliases, meta.display_name, meta.plural_name)
        for p in phrases:
            norm = normalize(p)
            words = norm.split()
            for w in words:
                bag[f"w:{w}"] += 1
            for w1, w2 in zip(words, words[1:]):
                bag[f"b:{w1}_{w2}"] += 1
            for n in (3, 4):
                for g in _ngram_set(norm, n):
                    bag[f"c{n}:{g}"] += 1
        docs[eid] = bag
        for feat in bag:
            df[feat] += 1
    n_docs = len(ENTITY_CATALOG)
    idf = {feat: math.log((1 + n_docs) / (1 + cnt)) + 1.0 for feat, cnt in df.items()}
    vectors: dict[str, dict[str, float]] = {}
    for eid, bag in docs.items():
        vec = {feat: (1 + math.log(tf)) * idf[feat] for feat, tf in bag.items()}
        norm_val = math.sqrt(sum(v * v for v in vec.values())) or 1.0
        vectors[eid] = {feat: v / norm_val for feat, v in vec.items()}
    return vectors, idf


def _score_entities(norm_text: str) -> list[tuple[str, float]]:
    idx = _build_alias_index()
    words = norm_text.split()
    scores: dict[str, float] = {}

    # 1. Exact multi-word & single-word alias spans
    for length in (4, 3, 2, 1):
        for i in range(len(words) - length + 1):
            seg = " ".join(words[i:i + length])
            hit = idx.exact.get(seg)
            if hit:
                eid, prio = hit
                bonus = length * 0.35 + (prio / 100.0) * 0.25
                scores[eid] = max(scores.get(eid, 0.0), 0.70 + bonus)

    # 2. Fuzzy single/two-word typo correction (e.g. "workoder", "invioce", "materail", "suppler")
    if not scores:
        for w in words:
            if len(w) < 4:
                continue
            for alias, eid in idx.tokens:
                if " " in alias or abs(len(w) - len(alias)) > 2:
                    continue
                dist = _damerau_one_or_two(w, alias)
                if dist <= 1 or (dist == 2 and len(w) >= 7):
                    sim = 0.72 if dist == 1 else 0.58
                    scores[eid] = max(scores.get(eid, 0.0), sim)

    # 3. TF-IDF cosine similarity fallback
    if not scores:
        vectors, idf = _tfidf_entity_vectors()
        q_bag: Counter[str] = Counter()
        for w in words:
            q_bag[f"w:{w}"] += 1
        for w1, w2 in zip(words, words[1:]):
            q_bag[f"b:{w1}_{w2}"] += 1
        for n in (3, 4):
            for g in _ngram_set(norm_text, n):
                q_bag[f"c{n}:{g}"] += 1
        q_vec = {f: (1 + math.log(tf)) * idf[f] for f, tf in q_bag.items() if f in idf}
        q_norm = math.sqrt(sum(v * v for v in q_vec.values())) or 1.0
        for eid, vec in vectors.items():
            cos = sum((val / q_norm) * vec.get(f, 0.0) for f, val in q_vec.items())
            if cos >= 0.25:
                scores[eid] = max(scores.get(eid, 0.0), min(0.85, cos))

    return sorted(scores.items(), key=lambda x: -x[1])


def _match_metric(norm_text: str) -> MetricDefinition | None:
    best: tuple[MetricDefinition, int] | None = None
    for metric in METRIC_REGISTRY.values():
        for alias in metric.aliases:
            na = normalize(alias)
            if na and na in norm_text:
                if best is None or len(na) > best[1]:
                    best = (metric, len(na))
    return best[0] if best else None


def _detect_operation(norm_text: str, words: set[str], has_metric: MetricDefinition | None) -> tuple[OperationType, int | None]:
    # Check TOP_N / BOTTOM_N
    m_top = TOP_N_RE.search(norm_text)
    if m_top:
        raw_n = m_top.group(1).lower()
        n = int(raw_n) if raw_n.isdigit() else _WORD_NUMBERS.get(raw_n, 5)
        return OperationType.TOP_N, n
    m_bot = BOTTOM_N_RE.search(norm_text)
    if m_bot:
        raw_n = m_bot.group(1).lower()
        n = int(raw_n) if raw_n.isdigit() else _WORD_NUMBERS.get(raw_n, 5)
        return OperationType.BOTTOM_N, n

    if any(p in norm_text for p in DISTINCT_COUNT_PHRASES):
        return OperationType.DISTINCT_COUNT, None
    if any(p in norm_text for p in EXISTS_PHRASES) or re.search(r"\bkoi\b.*\bkya\b", norm_text):
        return OperationType.EXISTS, None
    if any(p in norm_text for p in AVG_PHRASES):
        return OperationType.AVERAGE, None
    if any(p in norm_text for p in MIN_PHRASES):
        return OperationType.MINIMUM, None
    if any(p in norm_text for p in MAX_PHRASES):
        return OperationType.MAXIMUM, None
    if any(re.search(rf"\b{re.escape(p)}\b", norm_text) for p in SUM_PHRASES) or ({"value", "amount", "worth", "revenue", "valuation"} & words and not ({"show", "list", "top"} & words)):
        return OperationType.SUM, None
    if (
        any(p in norm_text for p in COUNT_PHRASES)
        and not ({"value", "amount", "worth", "revenue", "valuation"} & words)
    ) or (
        "total" in words
        and not ({"value", "amount", "worth", "revenue", "valuation", "production", "stock", "quantity", "qty", "shortage"} & words)
        and not ("sales" in words and not ({"order", "orders"} & words))
    ):
        return OperationType.COUNT, None
    if any(p in norm_text for p in LATEST_PHRASES):
        return OperationType.LATEST, 1
    if any(p in norm_text for p in OLDEST_PHRASES):
        return OperationType.OLDEST, 1
    if any(p in norm_text for p in TREND_PHRASES):
        return OperationType.TREND, None
    if any(p in norm_text for p in COMPARE_PHRASES):
        return OperationType.COMPARE, None
    if re.search(r"\b(?:by|wise|per|group\s+by)\s+(?:\w+\s+)?(?:status|supplier|vendor|customer|client|warehouse|location|product|priority|category)\b", norm_text):
        return OperationType.GROUP_BY, None
    if has_metric and has_metric.operation == OperationType.SUM and (
        not any(p in norm_text for p in LIST_PHRASES)
        or ({"stock", "production", "quantity", "qty", "shortage"} & words and has_metric.metric_id != "material_shortage")
        or (has_metric.metric_id == "material_shortage" and bool({"quantity", "qty", "total"} & words))
    ):
        return OperationType.SUM, None
    if any(p in norm_text for p in LIST_PHRASES):
        return OperationType.LIST, None
    if has_metric and has_metric.operation in {OperationType.SUM, OperationType.COUNT, OperationType.GROUP_BY}:
        return has_metric.operation, None
    return OperationType.LIST, None


def _detect_grouping(norm_text: str, meta: EntityMetadata) -> str | None:
    m = re.search(r"\b(?:by|wise|per|group\s+by)\s+(?:\w+\s+)?(status|supplier|vendor|customer|client|warehouse|location|product|priority|category)\b", norm_text)
    if not m:
        return None
    raw_g = m.group(1).lower()
    mapping = {
        "status": meta.status_field or "status",
        "supplier": "supplier_id",
        "vendor": "supplier_id",
        "customer": "client_id",
        "client": "client_id",
        "warehouse": "location_id",
        "location": "location_id",
        "product": "product_id",
        "priority": "priority",
        "category": "category_id",
    }
    candidate = mapping.get(raw_g, raw_g)
    return candidate if candidate in meta.groupable_fields else None


def _extract_statuses(norm_text: str, meta: EntityMetadata) -> list[QueryFilter]:
    if not meta.status_field:
        return []
    matched_values: list[str] = []
    for canonical, phrases in STATUS_KEYWORDS.items():
        if any(re.search(rf"(?<!\S){re.escape(p)}(?!\S)", norm_text) for p in phrases):
            mapped = meta.status_aliases.get(canonical)
            if mapped:
                for val in mapped:
                    if val not in matched_values:
                        matched_values.append(val)
    # Negated completion: "not completed" / "not closed"
    if re.search(r"\b(?:not\s+completed|not\s+closed|incomplete|not\s+done)\b", norm_text):
        if meta.entity_id == "WORK_ORDER":
            return [QueryFilter("status", FilterOperator.NOT_IN, ["COMPLETED", "CLOSED", "REJECTED"])]
        if meta.entity_id == "SALES_ORDER":
            return [QueryFilter("status", FilterOperator.NOT_IN, ["DELIVERED", "CANCELLED"])]

    if not matched_values:
        return []
    if meta.status_field == "is_active":
        bool_val = matched_values[0].lower() == "true"
        return [QueryFilter("is_active", FilterOperator.EQ, bool_val)]
    if len(matched_values) == 1:
        return [QueryFilter(meta.status_field, FilterOperator.EQ, matched_values[0])]
    return [QueryFilter(meta.status_field, FilterOperator.IN, matched_values)]


def _extract_search_text(raw_text: str, norm_text: str, meta: EntityMetadata, date_span: tuple[int, int] | None) -> str:
    quoted = re.search(r'["“]([^"”]+)["”]', raw_text)
    if quoted:
        return quoted.group(1).strip()
    codes = CODE_RE.findall(raw_text)
    if codes:
        return codes[0]
    # Look for "for <entity/name>" or "<name> ka stock"
    m_for = re.search(r"\b(?:for|named|called|of)\s+([A-Za-z0-9][A-Za-z0-9\s&.-]{1,40})$", raw_text.strip(), re.I)
    if m_for:
        cand = normalize(m_for.group(1))
        stop = {"me", "this", "it", "today", "this week", "this month", "last month", "aaj", "is hafte"}
        if cand and cand not in stop and not _match_metric(cand) and not _score_entities(cand):
            return m_for.group(1).strip(" ?!.,:;")
    m_ka = re.search(r"^([A-Za-z0-9][A-Za-z0-9\s.-]{1,30}?)\s+(?:ka|ki|ke)\s+(?:stock|bom|order|invoice|price|cost)\b", raw_text.strip(), re.I)
    if m_ka:
        cand = normalize(m_ka.group(1))
        if cand not in {"aaj", "kal", "is", "iss", "this", "last", "uska", "iska", "total", "pending"}:
            return m_ka.group(1).strip()
    return ""


def _detect_cross_module_relationship(norm_text: str, primary_entity: str) -> RelationshipStep | None:
    # "which work orders belong to this sales order" / "sales order SO-101 ke work orders"
    codes = CODE_RE.findall(norm_text)
    code_val = codes[0].upper() if codes else None
    if primary_entity == "WORK_ORDER" and ("sales order" in norm_text or (code_val and code_val.startswith("SO-"))):
        return RelationshipStep("SALES_ORDER", "sales_order_id", "id", source_code=code_val)
    if primary_entity == "BOM" and ("work order" in norm_text or (code_val and code_val.startswith("WO-"))):
        return RelationshipStep("WORK_ORDER", "id", "bom_id", source_code=code_val)
    if primary_entity == "PURCHASE_ORDER" and ("work order" in norm_text or (code_val and code_val.startswith("WO-"))):
        return RelationshipStep("WORK_ORDER", "id", "work_order_id", source_code=code_val)
    return None


def parse_natural_query(
    raw_text: str,
    *,
    previous_spec: QuerySpec | None = None,
    tenant_timezone: str | None = None,
) -> QuerySpec | None:
    """Decompose a natural-language ERP question into a structured QuerySpec."""
    cleaned_text = re.sub(r"['’]s\b", "", raw_text)
    norm = normalize(cleaned_text)
    if not norm or len(norm) > 320:
        return None
    if RESET_CONTEXT_RE.search(norm):
        return None

    lang = detect_language(raw_text)
    words = set(norm.split())
    # Defer write/creation requests to the guided transaction creator
    write_words = {"create", "draft", "make", "prepare", "generate", "raise", "new", "banao", "banaye", "banaiye", "बनाओ", "बनाएं", "बनाइए"}
    if not any(p in norm for p in LATEST_PHRASES):
        write_words = write_words | {"naya", "nayi"}
    is_read_question = bool(words & {"how", "many", "kitne", "kitni", "which", "kaunsa", "kaunse", "show", "list", "dikhao", "batao", "hue", "hui", "hua", "bana", "bane", "ban", "were", "was", "are"})
    if not is_read_question and ((words & write_words) or re.search(r"\bbana\s+(?:do|de|dena)\b", norm)):
        return None
    date_phrase = parse_date_expression(cleaned_text, tz_name=tenant_timezone)
    metric = _match_metric(norm)
    entity_scores = _score_entities(norm)

    if previous_spec is not None and re.search(r"\b(?:iska|whose|its)\s+bom\b", norm) and previous_spec.entity == "WORK_ORDER":
        return QuerySpec(
            entity="BOM",
            operation=OperationType.DETAIL,
            relationship=RelationshipStep("WORK_ORDER", "id", "bom_id"),
            limit=1,
            language=lang,
            confidence=0.95,
            is_followup=True,
        )

    # Contextual follow-up handling when no new entity is explicitly named
    if previous_spec is not None and (not entity_scores or entity_scores[0][1] < 0.70):
        # e.g., "Sirf pending wale", "Is hafte ke", "Total kitne hain?", "Latest wala open karo", "Iska BOM dikhao"
        if re.search(r"\b(?:iska|whose|its)\s+bom\b|\bbom\s+dikhao\b", norm) and previous_spec.entity == "WORK_ORDER":
            return QuerySpec(
                entity="BOM",
                operation=OperationType.DETAIL,
                relationship=RelationshipStep("WORK_ORDER", "id", "bom_id"),
                limit=1,
                language=lang,
                confidence=0.95,
                is_followup=True,
            )

        is_count = any(p in norm for p in COUNT_PHRASES)
        is_latest = any(p in norm for p in LATEST_PHRASES)
        prev_meta = ENTITY_CATALOG.get(previous_spec.entity)
        if prev_meta and (date_phrase or _extract_statuses(norm, prev_meta) or is_count or is_latest or FOLLOWUP_ONLY_RE.search(norm)):
            new_filters = list(previous_spec.filters)
            extra_statuses = _extract_statuses(norm, prev_meta)
            if extra_statuses:
                new_filters = [f for f in new_filters if f.field != prev_meta.status_field] + extra_statuses
            new_dr = (
                build_date_range_spec(date_phrase, prev_meta.default_date_field)
                if date_phrase else previous_spec.date_range
            )
            new_op = OperationType.COUNT if is_count else (OperationType.LATEST if is_latest else previous_spec.operation)
            new_limit = 1 if new_op == OperationType.LATEST else previous_spec.limit
            new_sort = SortSpec(prev_meta.default_sort_field, "DESC") if new_op == OperationType.LATEST else previous_spec.sort
            return QuerySpec(
                entity=previous_spec.entity,
                operation=new_op,
                metric=previous_spec.metric,
                filters=new_filters,
                date_range=new_dr,
                sort=new_sort,
                limit=new_limit,
                group_by=previous_spec.group_by,
                agg_field=previous_spec.agg_field,
                search_text=previous_spec.search_text,
                language=lang,
                confidence=0.92,
                is_followup=True,
            )

    # Determine primary entity
    entity_id: str | None = None
    confidence = 0.0
    if metric and (not entity_scores or entity_scores[0][1] < 1.35):
        entity_id = metric.entity
        confidence = 0.94
    elif entity_scores:
        entity_id, confidence = entity_scores[0]
    elif CODE_RE.search(raw_text):
        code = CODE_RE.search(raw_text).group(1).upper()
        prefix_map = {
            "WO-": "WORK_ORDER", "SO-": "SALES_ORDER", "PO-": "PURCHASE_ORDER",
            "GRN-": "GRN", "INV-": "INVOICE", "RFQ-": "RFQ", "DEL-": "DELIVERY",
        }
        for pfx, eid in prefix_map.items():
            if code.startswith(pfx):
                entity_id, confidence = eid, 0.95
                break

    if not entity_id or entity_id not in ENTITY_CATALOG:
        return None

    meta = ENTITY_CATALOG[entity_id]
    op, explicit_limit = _detect_operation(norm, words, metric)

    # Special: "overdue work orders" or "overdue invoices"
    filters = _extract_statuses(norm, meta)
    if metric and metric.default_status_filter and not filters and meta.status_field:
        if meta.status_field == "is_active":
            filters.append(QueryFilter("is_active", FilterOperator.EQ, metric.default_status_filter[0] == "true" or metric.default_status_filter[0] == "active"))
        elif len(metric.default_status_filter) == 1:
            filters.append(QueryFilter(meta.status_field, FilterOperator.EQ, metric.default_status_filter[0]))
        else:
            filters.append(QueryFilter(meta.status_field, FilterOperator.IN, list(metric.default_status_filter)))

    # "which work orders are waiting for materials" / "blocked due to material shortage"
    if entity_id == "WORK_ORDER" and re.search(r"\b(?:waiting\s+for\s+materials?|blocked\s+due\s+to\s+(?:material\s+)?shortage|shortage|material\s+ki\s+wajah\s+se|due\s+to\s+material)\b", norm):
        entity_id = "MATERIAL_SHORTAGE"
        meta = ENTITY_CATALOG[entity_id]
        op = OperationType.LIST
        filters = [QueryFilter("status", FilterOperator.EQ, "OPEN")]

    # "which POs are waiting for GRN"
    if entity_id == "PURCHASE_ORDER" and re.search(r"\b(?:waiting\s+for\s+grn|awaiting\s+grn|pending\s+grn)\b", norm):
        filters = [QueryFilter("status", FilterOperator.IN, ["APPROVED", "SENT", "PARTIALLY_RECEIVED"])]

    # "which customers have outstanding invoices"
    if entity_id == "CUSTOMER" and re.search(r"\b(?:outstanding\s+invoices?|unpaid\s+invoices?|overdue\s+invoices?)\b", norm):
        entity_id = "INVOICE"
        meta = ENTITY_CATALOG[entity_id]
        op = OperationType.GROUP_BY
        filters = [QueryFilter("status", FilterOperator.IN, ["DRAFT", "SENT", "PARTIALLY_PAID", "OVERDUE"])]

    # Date field selection (distinguish order_date vs due_date vs created_at)
    date_field = meta.default_date_field
    if "due" in norm and "due_date" in meta.date_fields:
        date_field = "due_date"
    elif ("created" in norm or "bana" in norm or "bane" in norm or "added" in norm) and "created_at" in meta.date_fields:
        date_field = "created_at"
    elif "order date" in norm and "order_date" in meta.date_fields:
        date_field = "order_date"
    elif ("delivery" in norm or "expected" in norm) and "expected_delivery" in meta.date_fields:
        date_field = "expected_delivery"

    date_range = build_date_range_spec(date_phrase, date_field) if date_phrase else None

    # Sorting & limits
    sort: SortSpec | None = None
    limit = explicit_limit if explicit_limit is not None else 10
    if op == OperationType.LATEST:
        sort = SortSpec(meta.default_sort_field, "DESC")
        limit = 1
    elif op == OperationType.OLDEST:
        sort = SortSpec(meta.default_sort_field, "ASC")
        limit = 1
    elif op in {OperationType.TOP_N, OperationType.BOTTOM_N}:
        agg_f = (metric.agg_field if metric and metric.agg_field else None) or meta.default_agg_field or meta.default_sort_field
        sort = SortSpec(agg_f, "DESC" if op == OperationType.TOP_N else "ASC")
    elif op == OperationType.LIST:
        sort = SortSpec(meta.default_sort_field, "DESC")

    group_by = _detect_grouping(norm, meta)
    if op == OperationType.GROUP_BY and not group_by:
        group_by = meta.groupable_fields[0] if meta.groupable_fields else None

    agg_field = (metric.agg_field if metric else None) or meta.default_agg_field
    search_text = _extract_search_text(raw_text, norm, meta, date_phrase.matched_span if date_phrase else None)
    if search_text and op == OperationType.LIST and not filters and not date_range:
        op = OperationType.SEARCH

    rel = _detect_cross_module_relationship(norm, entity_id)

    return QuerySpec(
        entity=entity_id,
        operation=op,
        metric=metric.metric_id if metric else None,
        filters=filters,
        date_range=date_range,
        sort=sort,
        limit=limit,
        group_by=group_by,
        agg_field=agg_field,
        search_text=search_text,
        relationship=rel,
        language=lang,
        confidence=confidence,
    )
