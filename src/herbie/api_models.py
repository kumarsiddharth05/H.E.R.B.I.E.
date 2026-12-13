"""Public FastAPI contracts and server-owned runtime settings."""

import json
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import UUID4, BaseModel, ConfigDict, Field, field_validator

from herbie.assistant_response import AssistantResponse
from herbie.conversation import TITLE_LIMIT
from herbie.llm_config import environment
from herbie.provider_registry import MODELS, ProviderName
from herbie.query_resolution import continuity, normalize

StageSeconds = Annotated[float, Field(gt=0, le=120)]


class ApiSettings(BaseModel):
    engine: Literal["v1", "v2"] = "v1"
    knowledge_db: Path = Path("data/knowledge.sqlite")
    conversation_db: Path = Path("data/conversations.sqlite")
    cors_origins: tuple[str, ...] = ()
    request_timeout: float = Field(60, gt=0, le=300)
    upstream_timeout: float = Field(20, gt=0, le=120)
    model_timeouts: dict[str, tuple[StageSeconds, StageSeconds]] = Field(default_factory=dict)
    readiness_timeout: float = Field(5, gt=0, le=30)
    max_in_flight: int = Field(4, ge=1, le=16)
    editorial_images: bool = False
    image_provider: Literal["serpkite", "serper", "serpapi", "wikimedia"] = "serpkite"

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

    @field_validator("model_timeouts")
    @classmethod
    def validate_model_timeouts(cls, values):
        supported = {f"{provider}:{model}" for provider, model in MODELS}
        if values.keys() - supported:
            raise ValueError("Model timeouts require exact registered provider:model pairs")
        return values

    @classmethod
    def from_environment(cls):
        env = environment()
        defaults = {
            "engine": ("HERBIE_ENGINE", "v1"),
            "knowledge_db": ("HERBIE_API_KNOWLEDGE_DB", "data/knowledge.sqlite"),
            "conversation_db": ("HERBIE_API_CONVERSATION_DB", "data/conversations.sqlite"),
            "cors_origins": ("HERBIE_API_CORS_ORIGINS", ""),
            "request_timeout": ("HERBIE_API_REQUEST_TIMEOUT", "60"),
            "upstream_timeout": ("HERBIE_API_UPSTREAM_TIMEOUT", "20"),
            "readiness_timeout": ("HERBIE_API_READINESS_TIMEOUT", "5"),
            "max_in_flight": ("HERBIE_API_MAX_IN_FLIGHT", "4"),
            "editorial_images": ("HERBIE_EDITORIAL_IMAGES", "true"),
            "image_provider": ("HERBIE_IMAGE_PROVIDER", "serpkite"),
        }
        return cls.model_validate(
            {
                **{name: env.get(key, default) for name, (key, default) in defaults.items()},
                "model_timeouts": json.loads(env.get("HERBIE_API_MODEL_TIMEOUTS") or "{}"),
            }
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


class ProviderModelOption(BaseModel):
    id: str
    label: str | None = None
    standalone_verified: bool = False
    standalone_latency_seconds: float | None = None
    application_qualified: bool = False
    experimental: bool = False
    reasoning_control: str | None = None
    decide_tokens: int | None = None
    compose_tokens: tuple[int, int, int] | None = None
    stage_timeout_seconds: float | None = None
    compose_timeout_seconds: float | None = None
    upstream_streaming: bool = False
    returned_model: str | None = None
    available: bool
    availability_state: str
    cooldown_seconds: int = 0
    reason: str
    routing_mode: Literal["native", "prompt"]
    compatibility: Literal["verified", "unverified"]
    answer_quality: Literal["passed", "review_required", "unverified"]
    free_confirmed: bool
    authenticated: bool | None = None
    model_available: bool | None = None
    structured_routing: bool | None = None
    natural_language: bool | None = None
    recent_failure: str | None = None
    last_latency_ms: float | None = None
    quota_headers: dict[str, str] = Field(default_factory=dict)


class ProviderOption(BaseModel):
    id: ProviderName
    available: bool
    qualification: Literal["primary", "manual_preview", "qualified", "blocked", "rejected"]
    cooldown_seconds: int
    label: str = ""
    model: str = ""
    models: list[ProviderModelOption] = Field(default_factory=list)
    configured: bool = False
    availability_state: str = "unverified"
    authenticated: bool | None = None
    model_available: bool | None = None
    free_confirmed: bool = False
    structured_routing: bool | None = None
    natural_language: bool | None = None
    reasoning_efforts: tuple[str, ...] = ()
    quota_headers: dict[str, str] = Field(default_factory=dict)
    last_latency_ms: float | None = None
    last_failure: str | None = None
    reason: str = ""


class Capabilities(BaseModel):
    engine: Literal["v1", "v2"]
    providers: list[ProviderOption] = Field(default_factory=list)


class TurnProgress(BaseModel):
    preview: str = ""
    phase: Literal["starting", "decide", "retrieval", "compose", "validation", "cancelling"]


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=8191, examples=["What does Thor carry?"])
    conversation_id: UUID4 | None = Field(default=None, description="Omit for a stateless turn.")
    continuity: str | None = Field(default=None, max_length=32, examples=["mcu", "Earth-616"])
    provider: ProviderName | None = None
    model: str | None = Field(default=None, min_length=1, max_length=120)

    regenerate_message_id: UUID4 | None = None
    qualify_model: bool = False  # Legacy client compatibility.
    progress_id: UUID4 | None = None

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
    title: str | None


class ConversationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ConversationRename(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=TITLE_LIMIT)

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        value = " ".join(value.split())
        if not value:
            raise ValueError("Title must contain visible text")
        return value


class MessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID4
    role: Literal["user", "assistant"]
    text: str
    position: int
    created_at: datetime
    status: str | None
    response: AssistantResponse | None = None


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


class ChatResponse(AssistantResponse):
    answer: str
    conversation_id: UUID4 | None = None
    user_message_id: UUID4 | None = None
    assistant_message_id: UUID4 | None = None
