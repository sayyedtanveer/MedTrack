"""Compose ERP commands from their operation, subject, and record name or code."""

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Literal

from backend.app.domain.assistant.intent import normalize
from backend.app.domain.assistant.registry import REGISTRY

READ = set("""show find search look lookup list view check get tell see display fetch pull open track status where
    dikha dikhao dikhaao dikhaiye dikhaye dikhana dekho dekhna bata batao btao bataye batana khojo dhundo dhoondo
    dikhae bataiye dikhade batade kitna kitne kitni दिखाओ दिखाइए दिखाएं देखो दिखाना देखना देखें बताओ बताइए
    बताएं खोजो खोजें ढूंढो ढूँढो ढूंढें कितना कितने कितनी क्या खोलो खोलें स्थिति""".split())
WRITE = set("""create make draft prepare generate raise new banao bana banaye banaiye banana banwa naya nayi
    बनाओ बनाएं बनाइए बनाना बनाए तैयार नया नई""".split())
UNSUPPORTED = set("""cancel delete remove approve reject release submit update edit pay close undo
    hata hatao radd रद्द हटाओ हटाएं मंजूर अस्वीकार""".split())
NEGATION = {"not", "never", "dont", "don't", "नहीं", "मत", "mat", "nahi", "nahin"}
FILLER = set("""please kindly can could would you me i want need to the a an of for about with is are do what
    how many much any some all current available availability remaining left quantity now my give bring details detail up on in from our we were was
    mujhe muje mere mera meri zara jara kar karo kardo krdo de do hai hain ka ki ke ko liye ek kya bacha bachi bache
    मुझे मेरा मेरी ज़रा जरा का की के को लिए लिये है हैं एक कृपया कर करो करके दो देना करें पर में से और बचा बची and""".split())
_COMMAND_WORDS = READ | WRITE
PARTY_MODIFIERS = {"clients", "suppliers"}
QUALIFIERS = {"for", "with", "ke", "लिए", "लिये", "के"}
SUBJECT_PARTICLES = {"ka", "ki", "ke", "का", "की", "के"}

# A recognized document code can identify the ERP module on its own.
CODE_ACTIONS = {
    "so": "sales", "po": "procurement", "wo": "manufacturing", "mat": "inventory",
    "inv": "finance", "grn": "receipts", "rfq": "rfqs", "bom": "bom",
    "sup": "suppliers", "fg": "products", "die": "dies",
}
_QUOTED = re.compile(r'["“]([^"”]+)["”]')
_CODE = re.compile(r"(?<![\w-])([A-Za-z]{2,3})(?:\s*[-/]\s*|\s+)(\d[\w/-]*)\b")
_TERM = re.compile(r'["“][^"”]+["”]|\S+')
_PUNCTUATION = " \t\n!?.,:;।"
SalesPeriod = Literal["all", "today", "this_month", "last_month", "this_year"]
_SALES_METRICS = {"sales", "sale", "revenue", "turnover", "bikri", "बिक्री", "राजस्व"}
_SALES_VOLUME = {"sell", "sold", "becha", "biki", "बेचा", "बिकी"}
_REPORT_WORDS = _SALES_METRICS | _SALES_VOLUME | {
    "total", "summary", "overview", "report", "reports", "did", "have", "had", "has",
    "hua", "hui", "huyi", "कुल", "हुई",
}
_PERIODS: tuple[tuple[str, SalesPeriod], ...] = (
    ("last month", "last_month"), ("pichle mahine", "last_month"), ("पिछले महीने", "last_month"),
    ("this month", "this_month"), ("is mahine", "this_month"), ("इस महीने", "this_month"),
    ("this year", "this_year"), ("is saal", "this_year"), ("इस साल", "this_year"),
    ("today", "today"), ("aaj", "today"), ("आज", "today"),
    ("all time", "all"),
)
_WORK_ORDER = re.compile(r"(?<!\S)(?:work\s*orders?|production orders?|wo|कार्य आदेश|उत्पादन आदेश|वर्क ऑर्डर)(?!\S)")
_WORK_PROGRESS = re.compile(r"(?<!\S)(?:progress|status|stage|pragati|kitna hua|kahan tak|प्रगति|स्थिति|कहाँ तक)(?!\S)")
_NEXT_STEP = re.compile(r"(?<!\S)(?:next (?:step|stey|action)|what next|what do i do next|ab kya|aage kya|अब क्या|आगे क्या|अगला कदम)(?!\S)")
_HOW_TO_WORK = set("where how kaha kahan kaise कहाँ कहां कैसे".split())
_CREATE_WORK = WRITE | {"banau", "banaun", "banaye", "बनाऊ", "बनाऊं", "बनाएँ"}
_HOW_TO = re.compile(
    r"(?<!\S)(?:how (?:to|do i|can i|does|is)|what (?:is|are)|where (?:do i|can i)|"
    r"guide (?:me|to)|help (?:with|using)|kaise|kaha se|kahan se|kya hota hai|कैसे|कहाँ से|क्या होता है)(?!\S)"
)
_BOM_VERSION = re.compile(r"(?<![\w.-])(?:version\s+([\w]+(?:[.-][\w]+)*)|(v\d+(?:[.-]\w+)*))(?![\w.-])", re.IGNORECASE)
_BOM_DETAIL_TERMS = set(
    "active current version versions revision revisions history details components component materials material "
    "cost costs costing price breakdown used use laga lage lagta lagti kaunsa kaunse konse konsi istemal materail "
    "संस्करण वर्जन लागत खर्च सामग्री पुर्जे इस्तेमाल कौन सा सी".split()
)
_BOM_CONNECTORS = FILLER | READ | _BOM_DETAIL_TERMS | set(
    "bom bill product this that ye yeh is iss uska uski wala wali mein me per unit kitna kya konsa konsi "
    "sab purane list historical versioning hua hui huye hote tha कौन कौनसा किस इस उसका उसकी यह वाला में का है बताओ".split()
)

_COUNT_SCOPES = {"bom", "manufacturing", "inventory", "sales", "procurement"}
_COUNT_WORDS = {"count", "many", "number", "kitne", "kitni", "कितने", "कितनी", "गिनती", "कुल"}
_REPORT_ALIASES = {
    "production_summary": ("production", "manufacturing", "work order", "उत्पादन"),
    "inventory_summary": ("inventory", "stock", "material", "स्टॉक", "भंडार"),
    "procurement_summary": ("procurement", "purchase", "purchase order", "खरीद"),
    "quality_summary": ("quality", "qc", "inspection", "गुणवत्ता"),
    "finance_summary": ("finance", "financial", "वित्त"),
}
_REPORT_METRICS = {
    "pending_sales_orders": re.compile(r"\b(?:pending (?:sales )?orders?|(?:sales )?orders? (?:awaiting|pending) approval|approval pending sales orders|sales orders? pending)\b"),
    "overdue_invoices": re.compile(r"\b(?:(?:overdue|past due|late) (?:customer )?invoices?|invoices? (?:overdue|past due))\b"),
    "inventory_low_stock": re.compile(
        r"(?<!\S)(?:low\s+stocks?|(?:stock|inventory) (?:is |running )?low|"
        r"(?:at or )?below (?:the )?reorder (?:level|point)|reorder risks?|"
        r"(?:stock|maal|samaan) (?:bahut )?kam|kam (?:stock|maal|samaan)|"
        r"स्टॉक कम|कम स्टॉक|स्टॉक की कमी|पुनः ऑर्डर स्तर से नीचे)(?!\S)"
    ),
}
_METRIC_WORDS = _COUNT_WORDS | set(
    "count counts total item items material materials inventory stock level levels names name code codes records more "
    "report summary status risk name number numbers has kaunsa kaunse kaun hai hain naam kitne kitni currently "
    "bta batao dikha do sirf only below reorder point mein ye yeh sab saare sare aur कितने कितनी कौन कौनसे कौनसी गिनती संख्या नाम सामग्री आइटम कम स्टॉक वाली वाले"
    .split()
)


@dataclass(frozen=True)
class ParsedCommand:
    action_id: str | None
    query: str = ""
    choices: tuple[str, ...] = ()
    unsupported: bool = False
    period: SalesPeriod = "all"
    bom_version: str | None = None


def parse_metric_request(raw: str) -> ParsedCommand | None:
    phrase = normalize(raw)
    words = set(phrase.split())
    if words & (WRITE | UNSUPPORTED | NEGATION) or re.search(r"\bdon['’]t\b", raw, re.IGNORECASE):
        return None
    for action_id, metric in _REPORT_METRICS.items():
        if not metric.search(phrase):
            continue
        if action_id != "inventory_low_stock":
            dates = re.search(r"\bfrom (\d{4}-\d{2}-\d{2}) to (\d{4}-\d{2}-\d{2})\b", raw, re.I)
            remaining = metric.sub(" ", normalize(raw[:dates.start()] + raw[dates.end():]) if dates else phrase)
            if set(remaining.split()) - (READ | FILLER | _METRIC_WORDS | {"which", "pending", "overdue", "due", "approval"}):
                return ParsedCommand(action_id, "scope_needed")
            return ParsedCommand(action_id, f"{dates[1]}/{dates[2]}" if dates else "")
        filters = list(re.finditer(r'\b(?:in\s+)?(category|warehouse)\s+"([^"\r\n]{1,100})"', raw, re.I))
        if filters:
            remainder = raw
            for span in reversed(filters):
                remainder = remainder[:span.start()] + " " + remainder[span.end():]
            tail = set(metric.sub(" ", normalize(remainder)).split())
            options = {span[1].lower(): span[2].strip() for span in filters}
            if len(options) == len(filters) and all(options.values()) and not tail - (READ | FILLER | _METRIC_WORDS | {"which"}):
                encoded = "0|" + json.dumps(options, ensure_ascii=False, separators=(",", ":"))
                return ParsedCommand(action_id, encoded if len(encoded) <= 300 else "scope_needed")
        remainder = set(metric.sub(" ", phrase).split())
        if remainder - (READ | FILLER | _METRIC_WORDS | {"which"}):
            return ParsedCommand(action_id, "scope_needed")
        count_only = bool(remainder & {"only", "sirf", "सिर्फ"} and remainder & {"count", "गिनती", "संख्या"})
        return ParsedCommand(action_id, "count" if count_only else "")
    return None


@dataclass(frozen=True)
class Term:
    value: str
    start: int
    end: int


@dataclass(frozen=True)
class Subject:
    action_id: str
    start: int
    end: int


def learning_key(phrase: str) -> str:
    """Group courtesy variants of a confirmed phrase without guessing verbs or record names."""
    phrase = re.sub(r"^(?:(?:please|kindly|could you|can you|would you|kripya|कृपया)\s+)+", "", phrase)
    return re.sub(r"(?:\s+(?:please|kindly|for me|thank you|धन्यवाद))+$", "", phrase)


def report_followup(raw: str) -> SalesPeriod | None:
    phrase = normalize(raw)
    phrase = re.sub(r"^(?:what about|how about|and|aur|और)\s+", "", phrase)
    return dict(_PERIODS).get(phrase)


def _sales_report(raw: str, terms: list[Term], subjects: list[Subject]) -> ParsedCommand | None:
    words = [term.value for term in terms]
    word_set = set(words)
    volume_question = word_set & _SALES_VOLUME and word_set & {"how", "kitna", "kitni", "कितना", "कितनी"}
    if not (word_set & _SALES_METRICS or volume_question) or word_set & (WRITE | NEGATION | UNSUPPORTED):
        return None
    metric_index = next(index for index, word in enumerate(words) if word in _SALES_METRICS | _SALES_VOLUME)
    if any(
        subject.action_id not in {"sales", "reports"} and subject.start < metric_index
        and any(word in READ for word in words[:subject.start])
        for subject in subjects
    ):
        return None
    if word_set & {"orders", "order", "ऑर्डर", "आदेश"} and not word_set & {
        "total", "summary", "revenue", "turnover", "कुल", "kitni", "कितनी",
    }:
        return None
    if any(subject.action_id in {"manufacturing", "procurement", "receipts", "supplier_invoices"} for subject in subjects):
        return None
    if any(subject.action_id == "reports" for subject in subjects) and word_set & {"open", "खोलो", "खोलें"}:
        return None
    taken = {index for index, word in enumerate(words) if word in _REPORT_WORDS}
    period: SalesPeriod = "all"
    for wording, candidate in _PERIODS:
        parts = wording.split()
        start = next((index for index in range(len(words)) if words[index:index + len(parts)] == parts), None)
        if start is not None:
            taken.update(range(start, start + len(parts)))
            period = candidate
            break
    query = _query(raw, terms, taken, [], len(terms), -1)
    if not query and period == "all" and not word_set & {
        "total", "summary", "revenue", "turnover", "what", "how", "kitni", "कितनी", "कुल",
    }:
        return None
    return ParsedCommand("sales_summary", query, period=period)


def _singular(word: str) -> str:
    if word == "dies":
        return "die"
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    if word.endswith("s") and not word.endswith(("ss", "us", "is")) and len(word) > 3:
        return word[:-1]
    return word


def _one_typo(first: str, second: str) -> bool:
    """Recognize an insertion, deletion, replacement, or adjacent swap."""
    if min(len(first), len(second)) < 4 or abs(len(first) - len(second)) > 1:
        return False
    if len(first) > len(second):
        first, second = second, first
    start = next((index for index, char in enumerate(first) if char != second[index]), len(first))
    if len(first) < len(second):
        return first[start:] == second[start + 1:]
    tail_first, tail_second = first[start:], second[start:]
    return bool(tail_first) and (
        tail_first[1:] == tail_second[1:]
        or (len(tail_first) >= 2 and tail_first[:2] == tail_second[:2][::-1] and tail_first[2:] == tail_second[2:])
    )


@lru_cache(maxsize=1)
def _aliases(subjects: tuple[tuple[str, tuple[str, ...]], ...]) -> dict[int, dict[tuple[str, ...], str]]:
    by_length: dict[int, dict[tuple[str, ...], str]] = {}
    for action_id, aliases in subjects:
        for alias in aliases:
            parts = tuple(map(_singular, normalize(alias).split()))
            by_length.setdefault(len(parts), {})[parts] = action_id
    return by_length


def _subjects(terms: list[Term]) -> list[Subject]:
    indices = [index for index, term in enumerate(terms) if term.value not in SUBJECT_PARTICLES]
    words = [_singular(terms[index].value) for index in indices]
    aliases = _aliases(tuple((action.id, action.subjects) for action in REGISTRY.actions.values() if action.subjects))
    matches: list[Subject] = []
    start = 0
    while start < len(words):
        best_end = start
        best_action: str | None = None
        for length in sorted(aliases, reverse=True):
            end = start + length
            segment = tuple(words[start:end])
            if end > len(words) or not all(segment):
                continue
            exact = aliases[length].get(segment)
            if exact:
                if best_action is None:
                    best_action, best_end = exact, end
                break
            # A longer, nearly exact subject ("purcase orders") is more
            # informative than any of its individual words.
            nearby = {
                action for alias, action in aliases[length].items()
                if sum(left != right for left, right in zip(segment, alias)) == 1
                and any(_one_typo(left, right) for left, right in zip(segment, alias) if left != right)
            }
            if len(nearby) == 1 and best_action is None:
                best_action, best_end = next(iter(nearby)), end
        if best_action is None:
            start += 1
        else:
            matches.append(Subject(best_action, indices[start], indices[best_end - 1] + 1))
            start = best_end
    return matches


def _subject_positions(subjects: list[Subject], terms: list[Term]) -> set[int]:
    primary: dict[str, Subject] = {}
    for subject in subjects:
        previous = primary.get(subject.action_id)
        if previous is None:
            primary[subject.action_id] = subject
        elif previous.end == subject.start:
            previous_words = [term.value for term in terms[previous.start:previous.end]]
            next_words = [term.value for term in terms[subject.start:subject.end]]
            if tuple(map(_singular, previous_words)) != tuple(map(_singular, next_words)):
                primary[subject.action_id] = Subject(subject.action_id, previous.start, subject.end)
    return {index for subject in primary.values() for index in range(subject.start, subject.end)}


def _query(
    raw: str, terms: list[Term], taken: set[int], codes: list[re.Match[str]], entity_start: int, suffix: int,
) -> str:
    quoted = _QUOTED.search(raw)
    if quoted:
        return quoted[1].strip()
    if codes:
        code = codes[0]
        separator = "/" if "/" in raw[code.end(1):code.start(2)] else "-"
        return f"{code[1]}{separator}{code[2]}"
    parts: list[str] = []
    previous = 0
    separators = sorted(taken | {
        index for index, term in enumerate(terms)
        if term.value in _COMMAND_WORDS and (index < entity_start or index == suffix)
    })
    for end in (*separators, len(terms)):
        segment = terms[previous:end]
        previous = end + 1
        meaningful = [term for term in segment if term.value not in FILLER]
        if meaningful:
            # Only trim connector words on the edges so names like "ACME and Sons" stay intact.
            parts.append(raw[meaningful[0].start:meaningful[-1].end].strip(_PUNCTUATION))
    return " ".join(parts)


def _work_order_request(
    raw: str, terms: list[Term], subjects: list[Subject], codes: list[re.Match[str]], in_context: bool,
) -> ParsedCommand | None:
    phrase = normalize(raw)
    words = {term.value for term in terms}
    mentions_work = bool(_WORK_ORDER.search(phrase))
    if words & NEGATION:
        return None
    if mentions_work and words & _HOW_TO_WORK and words & _CREATE_WORK and not _NEXT_STEP.search(phrase):
        return ParsedCommand("create_work")

    number = next((code for code in codes if CODE_ACTIONS.get(code[1].casefold()) == "manufacturing"), None)
    if not (mentions_work or number or in_context):
        return None
    if not (mentions_work or number) and (subjects or codes):
        return None
    if not _WORK_PROGRESS.search(phrase) and not _NEXT_STEP.search(phrase):
        return None
    if number:
        return ParsedCommand("work_progress", _query(raw, terms, set(), [number], len(terms), -1))

    entity = re.search(r"\bfor\s+(.+)", raw, re.IGNORECASE)
    query = entity[1].strip(_PUNCTUATION) if entity else ""
    if normalize(query) in {"me", "this", "it", "this work order", "my work order"}:
        query = ""
    return ParsedCommand("work_progress", query)


def _bom_request(
    raw: str, terms: list[Term], subjects: list[Subject], codes: list[re.Match[str]], in_context: bool,
) -> ParsedCommand | None:
    words = {term.value for term in terms}
    action_ids = {subject.action_id for subject in subjects}
    mentions_bom = "bom" in action_ids or any(CODE_ACTIONS[code[1].casefold()] == "bom" for code in codes)
    if words & NEGATION or (not mentions_bom and (not in_context or action_ids - {"inventory", "products"} or codes)):
        return None
    quoted = _QUOTED.search(raw)
    version = next(
        (match for match in _BOM_VERSION.finditer(raw)
         if not quoted or not quoted.start() <= match.start() < quoted.end()),
        None,
    )
    phrase = normalize(raw)
    example = REGISTRY.examples.get(phrase)
    bom_words = _subject_positions([subject for subject in subjects if subject.action_id == "bom"], terms)
    detail_words = {term.value for index, term in enumerate(terms) if index not in bom_words}
    if example == "bom" or (not version and not detail_words & _BOM_DETAIL_TERMS):
        return None
    if not version and _HOW_TO.search(normalize(raw)) and words & (WRITE | {"activate", "copy", "update", "calculate"}):
        return None

    lists_versions = example == "bom_versions" or bool(words & {"versions", "revisions", "history", "पुराने", "संस्करणों"})
    action_id = "bom_versions" if lists_versions else "bom_details"
    version_name = (version[1] or version[2]) if version else None
    if version_name and normalize(version_name) in _BOM_CONNECTORS:
        version_name, version = None, None
    ignored = _subject_positions(subjects, terms)
    ignored.update(
        index for index, term in enumerate(terms)
        if term.value in _BOM_CONNECTORS or (version and version.start() <= term.start < version.end())
    )
    query = quoted[1].strip() if quoted else _query(raw, terms, ignored, codes, len(terms), -1)
    return ParsedCommand(action_id, query, bom_version=version_name)


def parse_command(
    raw: str, *, work_order_context: bool = False, catalog_context: bool = False,
) -> ParsedCommand | None:
    metric = parse_metric_request(raw)
    if metric:
        return metric
    quoted = tuple(_QUOTED.finditer(raw))
    codes = [
        code for code in _CODE.finditer(raw)
        if code[1].casefold() in CODE_ACTIONS and not any(span.start() <= code.start() < span.end() for span in quoted)
    ]
    terms = [
        Term(
            "" if any(span.start() <= word.start() < span.end() for span in (*quoted, *codes))
            else ("don't" if word[0].casefold() in {"don't", "don’t"} else normalize(word[0])),
            word.start(), word.end(),
        )
        for word in _TERM.finditer(raw)
    ]
    subjects = _subjects(terms)
    phrase = normalize(raw)
    words = {term.value for term in terms}
    if not words & (WRITE | NEGATION | UNSUPPORTED) and not quoted and not codes:
        exact = REGISTRY.examples.get(phrase)
        if exact and (exact.startswith(("count_", "report_")) or exact in _REPORT_ALIASES):
            return ParsedCommand(exact)
        trimmed_report = " ".join(term.value for term in terms if term.value not in READ | FILLER)
        report_action = REGISTRY.examples.get(trimmed_report)
        if report_action and report_action.startswith("report_"):
            return ParsedCommand(report_action)
        if len(subjects) == 1 and subjects[0].action_id in _COUNT_SCOPES:
            subject = subjects[0]
            qualifiers = {term.value for term in (*terms[:subject.start], *terms[subject.end:])}
            count_words = _COUNT_WORDS | {"total"}
            explicit_orders = words & {"order", "orders", "आदेश", "ऑर्डर", "so"}
            if (
                (subject.action_id != "sales" or explicit_orders)
                and qualifiers & count_words
                and qualifiers <= (count_words | READ | FILLER | {"have", "system"})
            ):
                return ParsedCommand(f"count_{subject.action_id}")
        report_words = {"report", "summary", "overview", "रिपोर्ट", "सारांश"}
        if words & report_words:
            subject_phrase = " ".join(term.value for term in terms if term.value not in READ | FILLER | report_words)
            for action_id, aliases in _REPORT_ALIASES.items():
                if subject_phrase in aliases:
                    return ParsedCommand(action_id)
    work_request = _work_order_request(raw, terms, subjects, codes, work_order_context)
    if work_request:
        return work_request
    report = _sales_report(raw, terms, subjects)
    if report:
        return report
    bom_request = _bom_request(raw, terms, subjects, codes, catalog_context)
    if bom_request:
        return bom_request
    if _HOW_TO.search(phrase) and not words & NEGATION:
        topic = subjects[0].action_id if subjects else ""
        if not topic and words & {"receive", "receiving"} and words & {"goods", "delivery", "shipment"}:
            topic = "receipts"
        if len(subjects) == 1 and words & _CREATE_WORK and REGISTRY.actions[topic].create_action:
            return ParsedCommand(REGISTRY.actions[topic].create_action)
        if topic or words & {"medtrack", "erp", "software", "सॉफ्टवेयर"}:
            return ParsedCommand("workflow_help", topic)
    party_qualifier: Subject | None = None
    qualifier = len(terms)
    if subjects:
        first = subjects[0]
        qualifier = next(
            (index for index in range(first.end, len(terms)) if terms[index].value in QUALIFIERS),
            len(terms),
        )
        party_qualifier = next(
            (subject for subject in subjects if subject.action_id in PARTY_MODIFIERS
             and subject.start >= qualifier
             and all(term.value in FILLER for term in terms[qualifier:subject.start])),
            None,
        )
        subjects = [subject for subject in subjects if subject.start < qualifier]
        if len(subjects) > 1 and subjects[0].action_id not in PARTY_MODIFIERS:
            subjects = [subject for subject in subjects if subject.action_id not in PARTY_MODIFIERS]
    action_ids = list(dict.fromkeys(subject.action_id for subject in subjects))
    if action_ids == ["finance"] and party_qualifier and party_qualifier.action_id == "suppliers":
        action_ids = ["supplier_invoices"]
    if not action_ids:
        action_ids = list(dict.fromkeys(CODE_ACTIONS[code[1].casefold()] for code in codes))
    if party_qualifier:
        subjects.append(party_qualifier)
    words = {term.value for term in terms[:qualifier]}
    # In Hinglish, the operation can come after the record name or the qualifier.
    suffix = next((index for index in range(len(terms) - 1, qualifier, -1) if terms[index].value not in FILLER), -1)
    if suffix >= 0 and not words & _COMMAND_WORDS and terms[suffix].value in _COMMAND_WORDS:
        words.add(terms[suffix].value)
    else:
        suffix = -1
    query = _query(
        raw, terms, _subject_positions(subjects, terms),
        codes, qualifier, suffix,
    )
    if words & (NEGATION | UNSUPPORTED):
        return ParsedCommand(None, unsupported=True)
    if words & WRITE:
        choices = tuple(REGISTRY.actions[action].create_action for action in action_ids if REGISTRY.actions[action].create_action)
        if len(action_ids) == 1 and len(choices) == 1 and not words & READ:
            return ParsedCommand(choices[0], query)
        return ParsedCommand(None, query, tuple(dict.fromkeys((*choices, *action_ids))))
    if len(action_ids) == 1:
        return ParsedCommand(action_ids[0], query)
    if action_ids:
        return ParsedCommand(None, query, tuple(action_ids))
    if words & READ or quoted:
        return ParsedCommand("search", query)
    return None
