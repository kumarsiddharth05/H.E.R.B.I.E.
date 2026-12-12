"""Public FastAPI contracts and server-owned runtime settings."""

from datetime import datetime
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import UUID4, BaseModel, ConfigDict, Field, field_validator

from herbie.llm_config import environment
from herbie.query_resolution import continuity, normalize


class ApiSettings(BaseModel):
    knowledge_db: Path = Path("data/knowledge.sqlite")
    conversation_db: Path = Path("data/conversations.sqlite")
    cors_origins: tuple[str, ...] = ()
    request_timeout: float = Field(60, gt=0, le=300)
    upstream_timeout: float = Field(20, gt=0, le=120)
    readiness_timeout: float = Field(5, gt=0, le=30)
    max_in_flight: int = Field(4, ge=1, le=16)

    @field_validator("cors_origins", mode="before")
    @classmethod
    def validate_origins(cls, origins):
        if isinstance(origins, str):
            origins = (origin.strip() for origin in origins.split(",") if origin.strip())
        result = []
        for origin in origins:
            url = urlsplit(origin)
            if (
                url.scheme not in {"http", "https"}
                or not url.hostname
                or url.path
                or url.query
                or url.fragment
                or url.username is not None
                or url.password is not None
                or "*" in url.netloc
                or any(c.isspace() for c in origin)
            ):
                raise ValueError("CORS origins must be exact HTTP or HTTPS origins")
            _ = url.port
            result.append(origin)
        return tuple(dict.fromkeys(result))

    @classmethod
    def from_environment(cls):
        env = environment()
        defaults = {
            "knowledge_db": ("HERBIE_API_KNOWLEDGE_DB", "data/knowledge.sqlite"),
            "conversation_db": ("HERBIE_API_CONVERSATION_DB", "data/conversations.sqlite"),
            "cors_origins": ("HERBIE_API_CORS_ORIGINS", ""),
            "request_timeout": ("HERBIE_API_REQUEST_TIMEOUT", "60"),
            "upstream_timeout": ("HERBIE_API_UPSTREAM_TIMEOUT", "20"),
            "readiness_timeout": ("HERBIE_API_READINESS_TIMEOUT", "5"),
            "max_in_flight": ("HERBIE_API_MAX_IN_FLIGHT", "4"),
        }
        return cls.model_validate(
            {name: env.get(key, default) for name, (key, default) in defaults.items()}
        )


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"


class ReadinessChecks(BaseModel):
    conversation_store: Literal["ready", "unavailable"]
    knowledge_store: Literal["ready", "unavailable"]
    vector_index: Literal["ready", "unavailable", "blocked"]
    inference_config: Literal["ready", "unavailable"]


class ReadinessResponse(BaseModel):
    status: Literal["ready", "not_ready"]
    checks: ReadinessChecks


class ValidationIssue(BaseModel):
    location: list[str | int]
    type: str


class ErrorDetail(BaseModel):
    code: str
    message: str
    issues: list[ValidationIssue] = Field(default_factory=list)


class ErrorResponse(BaseModel):
    error: ErrorDetail


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=8191, examples=["What does Thor carry?"])
    conversation_id: UUID4 | None = Field(default=None, description="Omit for a stateless turn.")
    continuity: str | None = Field(default=None, max_length=32, examples=["mcu", "Earth-616"])

    @field_validator("message")
    @classmethod
    def validate_message(cls, value: str) -> str:
        if len(value.encode("utf-8")) > 8191:
            raise ValueError("Message exceeds the UTF-8 size limit")
        normalize(value)
        return value

    @field_validator("continuity")
    @classmethod
    def validate_continuity(cls, value: str | None) -> str | None:
        return continuity("", value).explicit_filter


class ConversationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID4
    created_at: datetime
    revision: int


class ConversationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID4
    role: Literal["user", "assistant"]
    text: str
    position: int
    created_at: datetime
    status: str | None


class PageInfo(BaseModel):
    total: int
    limit: int
    offset: int
    next_offset: int | None


class ConversationPage(BaseModel):
    conversations: list[ConversationResponse]
    pagination: PageInfo


class ConversationDetail(BaseModel):
    conversation: ConversationResponse
    messages: list[MessageResponse]
    pagination: PageInfo


class ContinuityResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    media: tuple[str, ...]
    universes: tuple[str, ...]
    status: str
    explicit_filter: str | None


class CitationResponse(BaseModel):
    id: str
    title: str | None
    source_url: str
    revision_id: int | None
    continuity: str
    section: str | None
    license: str | None
    license_url: str | None
    attribution: str | None
    attribution_url: str | None


class ClaimResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    text: str
    kind: Literal["fact", "inference"]
    refs: tuple[str, ...]


ChatStatus = Literal[
    "supported",
    "partial",
    "insufficient",
    "ambiguous",
    "conflicting",
    "speculative",
    "out_of_domain",
    "clarification_needed",
]


class ChatResponse(BaseModel):
    status: ChatStatus
    answer: str
    conversation_id: UUID4 | None = None
    user_message_id: UUID4 | None = None
    assistant_message_id: UUID4 | None = None
    continuity: ContinuityResponse | None = None
    clarification: str | None = None
    abstained: bool = False
    claims: list[ClaimResponse] = Field(default_factory=list)
    citations: list[CitationResponse] = Field(default_factory=list)
    unanswered: tuple[str, ...] = ()
