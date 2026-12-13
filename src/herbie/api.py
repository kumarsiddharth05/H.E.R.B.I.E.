"""FastAPI transport for H.E.R.B.I.E. conversations and grounded answers."""

import asyncio
import sqlite3
from collections.abc import Callable
from threading import BoundedSemaphore
from typing import Annotated

from fastapi import FastAPI, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import UUID4
from starlette.exceptions import HTTPException

from herbie.api_models import (
    ApiSettings,
    Capabilities,
    ChatRequest,
    ChatResponse,
    ConversationCreate,
    ConversationDetail,
    ConversationPage,
    ConversationRename,
    ConversationResponse,
    ErrorDetail,
    ErrorResponse,
    HealthResponse,
    MessageResponse,
    PageInfo,
    ReadinessResponse,
    TurnProgress,
    ValidationIssue,
)
from herbie.api_service import ApiError, ApiService, Deadline
from herbie.assistant_response import AssistantResponse
from herbie.conversation import ConversationConflict, ConversationError, ConversationNotFound


def _error(status: int, code: str, message: str, *, issues=(), headers=None) -> JSONResponse:
    detail = ErrorResponse(error=ErrorDetail(code=code, message=message, issues=list(issues)))
    return JSONResponse(detail.model_dump(), status_code=status, headers=headers)


def _page(total: int, limit: int, offset: int, returned: int) -> PageInfo:
    following = offset + returned
    return PageInfo(
        total=total,
        limit=limit,
        offset=offset,
        next_offset=following if returned and following < total else None,
    )


class _Workers:
    def __init__(self, capacity: int):
        self.slots = BoundedSemaphore(capacity)

    async def run[T](
        self, task: Callable[[Deadline], T], timeout: float, *, deadline: Deadline | None = None
    ) -> T:
        if not self.slots.acquire(blocking=False):
            raise ApiError(
                503, "server_busy", "All API execution slots are busy. Try again shortly."
            )
        deadline = deadline or Deadline(timeout)

        def work() -> T:
            try:
                deadline.remaining()
                return task(deadline)
            finally:
                self.slots.release()

        worker = asyncio.create_task(asyncio.to_thread(work))
        # Observe exceptions even if the HTTP request already timed out or disconnected.
        worker.add_done_callback(lambda done: None if done.cancelled() else done.exception())
        try:
            return await asyncio.wait_for(asyncio.shield(worker), timeout=timeout)
        except TimeoutError:
            await asyncio.to_thread(deadline.stop)
            raise ApiError(
                504, "request_timeout", "The request exceeded its execution deadline."
            ) from None
        except asyncio.CancelledError:
            await asyncio.to_thread(deadline.stop)
            raise


def create_app(
    settings: ApiSettings | None = None, *, service: ApiService | None = None
) -> FastAPI:
    settings = settings or (
        service.settings if service is not None else ApiSettings.from_environment()
    )
    service = service or ApiService(settings)
    workers = _Workers(settings.max_in_flight)
    previews: dict[UUID4, str] = {}
    active_turns: dict[UUID4, tuple[Deadline, str]] = {}
    app = FastAPI(
        title="H.E.R.B.I.E. API",
        version="1.0.0",
        description="Grounded Marvel knowledge and local conversation management.",
    )

    @app.middleware("http")
    async def unexpected_error(request: Request, call_next) -> Response:
        try:
            return await call_next(request)
        except Exception:
            # Handle unexpected exceptions before the ASGI server logs their messages.
            return _error(500, "internal_error", "The request could not be completed.")

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Content-Type"],
        expose_headers=["Retry-After"],
    )

    @app.exception_handler(ApiError)
    async def service_error(_request: Request, exc: ApiError) -> JSONResponse:
        headers = {"Retry-After": str(exc.retry_after)} if exc.retry_after is not None else None
        return _error(exc.status, exc.code, exc.message, headers=headers)

    @app.exception_handler(RequestValidationError)
    async def bad_request(_request: Request, exc: RequestValidationError) -> JSONResponse:
        issues = [
            ValidationIssue(location=list(error["loc"]), type=error["type"])
            for error in exc.errors()
        ]
        return _error(422, "validation_error", "Request validation failed.", issues=issues)

    @app.exception_handler(HTTPException)
    async def http_error(_request: Request, exc: HTTPException) -> JSONResponse:
        code, message = {
            404: ("not_found", "The resource was not found."),
            405: ("method_not_allowed", "The HTTP method is not allowed for this resource."),
        }.get(exc.status_code, ("request_failed", "The request could not be completed."))
        return _error(exc.status_code, code, message, headers=exc.headers)

    @app.exception_handler(ConversationNotFound)
    async def missing_conversation(_request: Request, _exc: ConversationNotFound) -> JSONResponse:
        return _error(404, "conversation_not_found", "The conversation was not found.")

    @app.exception_handler(ConversationConflict)
    async def stale_conversation(_request: Request, _exc: ConversationConflict) -> JSONResponse:
        return _error(409, "conversation_conflict", "The conversation advanced. Retry the turn.")

    @app.exception_handler(ConversationError)
    @app.exception_handler(sqlite3.Error)
    async def store_error(_request: Request, _exc: Exception) -> JSONResponse:
        return _error(503, "store_unavailable", "The conversation store is unavailable.")

    @app.get("/health", response_model=HealthResponse, tags=["operations"])
    async def health() -> HealthResponse:
        """Report application liveness without probing providers."""
        return HealthResponse()

    @app.get(
        "/ready",
        response_model=ReadinessResponse,
        tags=["operations"],
        responses={
            503: {"model": ReadinessResponse | ErrorResponse},
            504: {"model": ErrorResponse},
        },
    )
    async def ready(response: Response) -> ReadinessResponse:
        """Check SQLite, the configured Upstash index and local inference configuration."""
        result = await workers.run(service.readiness, settings.readiness_timeout)
        if result.status != "ready":
            response.status_code = 503
        return result

    @app.get("/api/v1/capabilities", response_model=Capabilities, tags=["chat"])
    def capabilities() -> Capabilities:
        """Report the active engine and locally configured provider options."""
        return service.capabilities()

    @app.post(
        "/api/v1/chat",
        response_model=ChatResponse,
        tags=["chat"],
        responses={
            status: {"model": ErrorResponse} for status in (404, 409, 422, 429, 502, 503, 504)
        },
    )
    async def chat(payload: ChatRequest) -> ChatResponse:
        """Return a grounded agent turn, optionally persisted to an existing conversation."""
        if not payload.progress_id or settings.engine != "v2":
            return await workers.run(
                lambda deadline: service.chat(payload, deadline), settings.request_timeout
            )
        key = payload.progress_id
        if key in active_turns:
            raise ApiError(409, "turn_in_progress", "This request is already active.")
        deadline = Deadline(settings.request_timeout)
        active_turns[key] = (deadline, "starting")
        loop = asyncio.get_running_loop()

        def publish(phase: str) -> None:
            if (
                (entry := active_turns.get(key))
                and entry[0] is deadline
                and not deadline.cancelled.is_set()
            ):
                active_turns[key] = (deadline, phase)

        deadline.progress = lambda phase: loop.call_soon_threadsafe(publish, phase)

        def preview(text: str) -> None:
            if (entry := active_turns.get(key)) and entry[0] is deadline:
                previews[key] = text

        deadline.preview = lambda text: loop.call_soon_threadsafe(preview, text)
        try:
            return await workers.run(
                lambda deadline: service.chat(payload, deadline),
                settings.request_timeout,
                deadline=deadline,
            )
        finally:
            del active_turns[key]
            previews.pop(key, None)

    @app.get("/api/v1/chat/progress/{key}", response_model=TurnProgress, tags=["chat"])
    async def chat_progress(key: UUID4, response: Response):
        """Return the current phase for an active turn using its private request ID."""
        entry = active_turns.get(key)
        if entry is None:
            raise ApiError(404, "turn_not_active", "The turn is not active.")
        response.headers["Cache-Control"] = "no-store"
        return {
            "phase": "cancelling" if entry[0].cancelled.is_set() else entry[1],
            "preview": previews.get(key, ""),
        }

    @app.delete("/api/v1/chat/progress/{key}", status_code=204, tags=["chat"])
    async def stop_chat(key: UUID4) -> Response:
        """Stop an active turn before further steps or persistence."""
        entry = active_turns.get(key)
        if entry is None:
            raise ApiError(404, "turn_not_active", "The turn is not active.")
        await asyncio.to_thread(entry[0].stop)
        return Response(status_code=204)

    @app.post(
        "/api/v1/conversations",
        response_model=ConversationResponse,
        status_code=201,
        tags=["conversations"],
        responses={422: {"model": ErrorResponse}, 503: {"model": ErrorResponse}},
    )
    def create_conversation(_payload: ConversationCreate | None = None) -> ConversationResponse:
        """Create an empty conversation."""
        return ConversationResponse.model_validate(service.conversations.create())

    @app.get(
        "/api/v1/conversations",
        response_model=ConversationPage,
        tags=["conversations"],
        responses={422: {"model": ErrorResponse}, 503: {"model": ErrorResponse}},
    )
    def list_conversations(
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
        offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
        q: Annotated[str, Query(max_length=80)] = "",
    ) -> ConversationPage:
        """List or search conversation titles from newest to oldest."""
        rows, total = service.conversations.list_conversations(
            limit=limit, offset=offset, query=q.strip()
        )
        return ConversationPage(
            conversations=[ConversationResponse.model_validate(row) for row in rows],
            pagination=_page(total, limit, offset, len(rows)),
        )

    @app.get(
        "/api/v1/conversations/{id}",
        response_model=ConversationDetail,
        tags=["conversations"],
        responses={status: {"model": ErrorResponse} for status in (404, 422, 503)},
    )
    def get_conversation(
        id: UUID4,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
        offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
    ) -> ConversationDetail:
        """Read a message page. Offset counts back from the newest message."""
        conversation, rows = service.conversations.read(str(id), limit=limit, offset=offset)
        messages = []
        for row in rows:
            message = MessageResponse.model_validate(row)
            if message.role == "assistant" and message.status == "technical_failure":
                message.text = "The request did not produce a grounded answer."
            elif message.role == "assistant" and row.response_json:
                message.response = AssistantResponse.model_validate_json(row.response_json)
            messages.append(message)
        return ConversationDetail(
            conversation=ConversationResponse.model_validate(conversation),
            messages=messages,
            pagination=_page(conversation.revision * 2, limit, offset, len(rows)),
        )

    @app.patch(
        "/api/v1/conversations/{id}",
        response_model=ConversationResponse,
        tags=["conversations"],
        responses={status: {"model": ErrorResponse} for status in (404, 422, 503)},
    )
    def rename_conversation(id: UUID4, payload: ConversationRename) -> ConversationResponse:
        """Set a persistent conversation title without generation."""
        return ConversationResponse.model_validate(
            service.conversations.rename(str(id), payload.title)
        )

    @app.delete(
        "/api/v1/conversations/{id}",
        status_code=204,
        tags=["conversations"],
        responses={status: {"model": ErrorResponse} for status in (404, 422, 503)},
    )
    def delete_conversation(id: UUID4) -> Response:
        """Delete the conversation and its message history atomically."""
        service.conversations.delete(str(id))
        return Response(status_code=204)

    return app


app = create_app()
