from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from backend.app.infrastructure.assistant.speech import VoiceLanguage


class AssistantVoiceOptions(BaseModel):
    languages: list[VoiceLanguage]


class AssistantTranscript(BaseModel):
    transcript: str


class AssistantActionResponse(BaseModel):
    id: str
    label: str
    kind: Literal["search", "navigate", "guide", "report"]


class AssistantCommandRequest(BaseModel):
    text: str = Field(min_length=1, max_length=320)
    previous_action: str | None = Field(default=None, max_length=40)
    previous_query: str = Field(default="", max_length=320)
    awaiting_query: bool = False
    current_work_order_id: UUID | None = None
    catalog_context: bool = False
    previous_bom_version: str | None = Field(default=None, max_length=50)


class AssistantClarificationRequest(BaseModel):
    action_id: str = Field(min_length=1, max_length=40)
    remember: bool = False


class AssistantResponse(BaseModel):
    kind: Literal["action", "answer", "clarify", "unrecognized", "unavailable", "expired"]
    action: AssistantActionResponse | None = None
    query: str = ""
    bom_version: str | None = None
    answer: str | None = None
    clarification_id: UUID | None = None
    choices: list[AssistantActionResponse] = Field(default_factory=list)
    search_scopes: list[str] = Field(default_factory=list)
    model_version: UUID | None = None
    learned: bool = False
    learning_available: bool = True


class KnowledgeRequest(BaseModel):
    kind: Literal["pattern", "synonym", "article"]
    phrase: str = Field(min_length=1, max_length=320)
    value: str = Field(min_length=1, max_length=2000)


class ReviewRequest(BaseModel):
    action_id: str | None = Field(default=None, min_length=1, max_length=40)
    dismiss: bool = False

    @model_validator(mode="after")
    def require_decision(self) -> "ReviewRequest":
        if self.dismiss == (self.action_id is not None):
            raise ValueError("Supply either an action or dismiss the entry")
        return self


class AssistantModelResponse(BaseModel):
    version: UUID
    algorithm: str
    sample_count: int


class KnowledgeEntry(BaseModel):
    phrase: str
    value: str


class UnrecognizedEntry(BaseModel):
    id: UUID
    phrase: str
    status: str
    choices: list[str]
    action_id: str | None = None
    created_at: datetime


class AssistantAdminResponse(BaseModel):
    actions: list[AssistantActionResponse]
    patterns: list[KnowledgeEntry]
    synonyms: list[KnowledgeEntry]
    articles: list[KnowledgeEntry]
    unrecognized: list[UnrecognizedEntry]
    models: list[AssistantModelResponse]
