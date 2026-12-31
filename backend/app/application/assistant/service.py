import re
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from typing import Protocol
from uuid import UUID, uuid4

from backend.app.domain.assistant.intent import IntentClassifier, normalize, synonymize
from backend.app.domain.assistant.language import SalesPeriod, learning_key, parse_command, parse_metric_request, report_followup
from backend.app.domain.assistant.registry import Action, REGISTRY, match_example, search_term


class Record(Protocol):
    key: str
    scope: str
    payload: dict
    created_at: datetime


class Repository(Protocol):
    async def find(self, kind: str, scope: str, key: str, *, lock: bool = False) -> Record | None: ...
    async def list(self, kind: str, *, scope: str | None, limit: int = 100) -> Sequence[Record]: ...
    async def save(self, kind: str, scope: str, key: str, payload: dict, *, overwrite: bool = True) -> bool: ...
    def archive(self, record: Record) -> None: ...


TENANT_SCOPE = "tenant"
ALGORITHM = "multinomial-naive-bayes-v1"
REPORT_PAGE_SIZE = 10
FOLLOW_UP = {
    "it", "that", "same", "same one", "show it", "find it", "show those",
    "wo dikhao", "wahi dikhao", "वही दिखाओ", "उसे दिखाओ",
}


class AssistantService:
    def __init__(self, repository: Repository | None, user_id: UUID, actions: Mapping[str, Action]) -> None:
        self.repository = repository
        self.personal_scope = str(user_id)
        self.actions = actions

    def _run(
        self, action_id: str, query: str = "", *, learned: bool = False, period: SalesPeriod = "all",
        bom_version: str | None = None,
    ) -> dict:
        if action_id == "workflow_help" and query and query not in self.actions:
            return {"kind": "unavailable"}
        return {
            "kind": "action",
            "action": asdict(self.actions[action_id]),
            "query": query,
            "learned": learned,
            "period": period,
            "bom_version": bom_version,
            "search_scopes": [
                action.id for action in self.actions.values()
                if action.kind == "search" and action.id != "search"
            ] if action_id == "search" else list(self.actions) if action_id == "workflow_help" else [action_id],
        }

    def _available(self, action_ids: Sequence[str]) -> list[dict]:
        return [asdict(self.actions[action_id]) for action_id in action_ids if action_id in self.actions]

    async def resolve(
        self,
        text: str,
        previous_action: str | None = None,
        previous_query: str = "",
        awaiting_query: bool = False,
        current_work_order_id: UUID | None = None,
        catalog_context: bool = False,
        previous_bom_version: str | None = None,
    ) -> dict:
        phrase = normalize(text)
        if not phrase or len(phrase) > 320:
            return {"kind": "unrecognized", "choices": []}

        # Explicit metrics take precedence over older saved navigation patterns.
        metric = parse_metric_request(text)
        if previous_action == "inventory_low_stock" and previous_action in self.actions:
            if phrase in {"show more", "next page", "list more", "aur dikhao", "और दिखाओ"} or (
                metric and not metric.query and phrase.startswith(("show more ", "list more "))
            ):
                start, divider, filters = previous_query.partition("|")
                offset = int(start) if re.fullmatch(r"[0-9]{1,7}", start) else None
                return self._run(previous_action, f"{offset + REPORT_PAGE_SIZE}{divider}{filters}" if offset is not None else "end")
            if phrase in {"names", "show names", "list them", "naam batao", "नाम बताओ"}:
                return self._run(previous_action)
            if phrase in {"count", "how many", "count only", "kitne", "कितने"}:
                return self._run(previous_action, "count")
        if metric and metric.action_id:
            if metric.action_id not in self.actions:
                return {"kind": "unavailable"}
            return self._run(metric.action_id, metric.query)

        repository = self.repository
        synonyms: dict[str, str] = {}
        if repository:
            for scope in (self.personal_scope, TENANT_SCOPE):
                for key in dict.fromkeys([phrase, learning_key(phrase)]):
                    learned = await repository.find("pattern", scope, key)
                    if learned:
                        action_id = learned.payload["action_id"]
                        if action_id in self.actions:
                            return self._run(action_id, learned.payload.get("query", ""), learned=True)
                        return {"kind": "unavailable"}
            article = await repository.find("article", TENANT_SCOPE, phrase)
            if article:
                return {"kind": "answer", "answer": article.payload["value"]}
            synonyms = {row.key: row.payload["value"] for row in await repository.list("synonym", scope=TENANT_SCOPE, limit=500)}

        if previous_action in self.actions and self.actions[previous_action].kind == "search" and phrase in FOLLOW_UP:
            return self._run(previous_action, previous_query)
        if previous_action == "sales_summary" and previous_action in self.actions:
            period = report_followup(text)
            if period:
                return self._run(previous_action, previous_query, period=period)

        canonical = synonymize(phrase, synonyms)
        bom_actions = {"bom_details", "bom_versions"}
        parsed = parse_command(
            text if canonical == phrase else canonical,
            work_order_context=bool(current_work_order_id)
            or previous_action in {"manufacturing", "work_progress", "create_work"},
            catalog_context=catalog_context or previous_action in bom_actions,
        )
        if parsed and parsed.unsupported:
            return {"kind": "answer", "answer": "Say which ERP record you want to find or which draft you want to start."}
        if awaiting_query and previous_action == "work_progress" and "work_progress" in self.actions:
            if parsed and parsed.action_id == "manufacturing" and parsed.query and normalize(parsed.query) == phrase:
                return self._run("work_progress", parsed.query)
        if awaiting_query and previous_action in bom_actions and previous_action in self.actions:
            new_intent = parsed and (parsed.action_id not in {"bom", "products", "search"} or not parsed.query)
            if not new_intent:
                return self._run(previous_action, parsed.query if parsed else text.strip(), bom_version=previous_bom_version)
        example = match_example(canonical) if parsed is None else None
        if (parsed and parsed.action_id) or example:
            if parsed and parsed.action_id:
                action_id = parsed.action_id
                term = parsed.query if canonical == phrase else search_term(text, normalize(parsed.query))
            else:
                assert example is not None
                action_id, query = example
                term = search_term(text, query)
            if action_id not in self.actions:
                return {"kind": "unavailable"}
            if normalize(term) in FOLLOW_UP and previous_action in self.actions:
                term = previous_query
            if action_id == "work_progress" and not term and current_work_order_id is None:
                if previous_action in {"manufacturing", "work_progress"}:
                    term = previous_query
            if action_id in bom_actions and not term and not catalog_context and not current_work_order_id:
                if previous_action in bom_actions:
                    term = previous_query
            return self._run(
                action_id, term, period=parsed.period if parsed else "all",
                bom_version=parsed.bom_version if parsed else None,
            )

        if parsed is None and previous_action in self.actions and self.actions[previous_action].kind == "search":
            if awaiting_query:
                return self._run(previous_action, text.strip())
            followup = re.fullmatch(r"(?:for\s+(.+)|([\w/-]*\d[\w/-]*))", text.strip(), re.IGNORECASE)
            if followup:
                return self._run(previous_action, followup.group(1) or followup.group(2))

        classifier = IntentClassifier(
            (synonymize(sample, synonyms), action_id) for sample, action_id in REGISTRY.samples()
        )
        model_version: str | None = None
        if repository:
            versions = await repository.list("model", scope=TENANT_SCOPE, limit=1)
            if versions and versions[0].payload.get("algorithm") == ALGORITHM:
                classifier = IntentClassifier.restore(versions[0].payload["features"])
                model_version = versions[0].key
            personal = await repository.list("pattern", scope=self.personal_scope, limit=100)
            classifier.add_samples(
                (synonymize(row.key, synonyms), row.payload["action_id"])
                for row in personal if row.payload.get("action_id") in self.actions
            )
        ranked = [action_id for action_id, _ in classifier.rank(canonical, set(self.actions))]
        candidates = parsed.choices if parsed else ()
        choices = list(dict.fromkeys([*(action for action in candidates if action in self.actions), *ranked, *self.actions]))
        if not choices:
            return {"kind": "unavailable"}
        if not repository:
            return {"kind": "unrecognized", "choices": self._available(choices), "learning_available": False}

        clarification_id = str(uuid4())
        await repository.save(
            "clarification",
            self.personal_scope,
            clarification_id,
            {"phrase": phrase, "choices": choices,
             "query": parsed.query if parsed and parsed.choices else search_term(text, ""), "status": "pending"},
            overwrite=False,
        )
        return {
            "kind": "clarify",
            "clarification_id": clarification_id,
            "choices": self._available(choices),
            "model_version": model_version,
            "learning_available": True,
        }

    async def confirm(self, clarification_id: UUID, action_id: str, remember: bool) -> dict:
        assert self.repository is not None
        row = await self.repository.find("clarification", self.personal_scope, str(clarification_id), lock=True)
        if row is None:
            return {"kind": "expired"}
        if datetime.now(timezone.utc) - row.created_at.replace(tzinfo=timezone.utc) > timedelta(minutes=15):
            return {"kind": "expired"}
        if action_id not in self.actions or action_id not in row.payload["choices"]:
            return {"kind": "unavailable"}
        payload = row.payload
        if payload["status"] == "confirmed":
            if payload["action_id"] != action_id:
                return {"kind": "expired"}
            return self._run(action_id, payload["query"], learned=payload["remember"])
        if payload["status"] != "pending":
            return {"kind": "expired"}

        query = payload["query"] if self.actions[action_id].kind in {"search", "guide", "report"} else ""
        if remember:
            pattern = {"action_id": action_id, "query": query}
            await self.repository.save("pattern", self.personal_scope, payload["phrase"], pattern)
            friendly_key = learning_key(payload["phrase"])
            if friendly_key and friendly_key != payload["phrase"]:
                await self.repository.save("pattern", self.personal_scope, friendly_key, pattern, overwrite=False)
        await self.repository.save(
            "clarification", self.personal_scope, str(clarification_id),
            {**payload, "status": "confirmed", "action_id": action_id, "remember": remember, "query": query},
        )
        return self._run(action_id, query, learned=remember)

    async def train(self) -> dict:
        assert self.repository is not None
        patterns = await self.repository.list("pattern", scope=TENANT_SCOPE, limit=500)
        synonyms = {
            row.key: row.payload["value"]
            for row in await self.repository.list("synonym", scope=TENANT_SCOPE, limit=500)
        }
        samples = REGISTRY.samples()
        samples.extend((row.key, row.payload["action_id"]) for row in patterns if row.payload["action_id"] in REGISTRY.actions)
        classifier = IntentClassifier((synonymize(phrase, synonyms), action_id) for phrase, action_id in samples)
        version = str(uuid4())
        metrics = {"algorithm": ALGORITHM, "sample_count": len(samples)}
        await self.repository.save(
            "model", TENANT_SCOPE, version, {**metrics, "features": classifier.export()}, overwrite=False
        )
        return {"version": version, **metrics}
