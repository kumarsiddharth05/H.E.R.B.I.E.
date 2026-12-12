"""Upstash Vector hosted hybrid adapter for the authoritative corpus."""

import os
import re
from collections.abc import Callable
from contextlib import contextmanager
from time import sleep
from urllib.parse import urlsplit
from uuid import UUID

import httpx
from dotenv import dotenv_values
from upstash_vector import Index, Vector
from upstash_vector.errors import UpstashError
from upstash_vector.types import Data, FetchResult, FusionAlgorithm, QueryMode

from herbie.index_corpus import INDEX_SCHEMA_VERSION, UPSTASH_TOKEN_LIMIT, point_id
from herbie.records import canonical_json, sha256
from herbie.vector_store import CloudError, Fusion, SearchHit, SearchMode
from herbie.wikipedia import MAX_RETRY_WAIT, retry_delay

DIMENSIONS = 1536
POLL_DELAYS = (1, 2, 4, 5, 5, 5)
RETRYABLE = {408, 429, 500, 502, 503, 504}


def wait_for(check: Callable[[], bool], description: str) -> None:
    for delay in (*POLL_DELAYS, None):
        if check():
            return
        if delay is not None:
            sleep(delay)
    raise CloudError(
        f"Upstash did not confirm {description} within the polling budget. Rerun sync."
    )


@contextmanager
def connect(timeout: float, *, check_active: Callable[[], object] | None = None):
    local = dotenv_values(".env", interpolate=False)
    names = ("UPSTASH_VECTOR_REST_URL", "UPSTASH_VECTOR_REST_TOKEN")
    url, token = [(os.getenv(name, local.get(name) or "")).strip() for name in names]
    if not url or not token:
        raise CloudError("Set UPSTASH_VECTOR_REST_URL and UPSTASH_VECTOR_REST_TOKEN")
    try:
        endpoint = urlsplit(url)
        valid = (
            endpoint.scheme == "https"
            and re.fullmatch(r"(?:[a-z0-9-]+\.)+upstash\.io", endpoint.hostname or "")
            and endpoint.port in (None, 443)
            and endpoint.username is None
            and endpoint.password is None
            and endpoint.path in ("", "/")
            and not endpoint.query
            and not endpoint.fragment
            and not any(char.isspace() for char in url)
        )
    except ValueError:
        valid = False
    if (
        not valid
        or not token.isascii()
        or not token.isprintable()
        or any(char.isspace() for char in token)
    ):
        raise CloudError("Invalid Upstash endpoint or token configuration")
    index = Index(url.rstrip("/"), token, retries=0, allow_telemetry=False)
    # SDK 0.8 has no public timeout or response-hook configuration.
    index._client.timeout = httpx.Timeout(timeout, connect=min(timeout, 10))
    index._client.event_hooks["response"].append(httpx.Response.raise_for_status)
    if check_active is not None:
        index._client.event_hooks["request"].append(lambda _: check_active())
    with index._client:
        yield index


def unpack(point: FetchResult) -> dict:
    if not isinstance(point.metadata, dict) or not isinstance(point.data, str):
        raise CloudError("Upstash returned a record without data or metadata")
    return {**point.metadata, "text": point.data}


def metadata(payload: dict) -> dict:
    result = {key: value for key, value in payload.items() if key != "text"}
    if len(canonical_json(result).encode()) > 48_000:
        raise CloudError("Upstash vector metadata exceeds the 48 KB limit")
    return result


def validate_text(text: str) -> None:
    if not text.strip() or len(text.encode()) > UPSTASH_TOKEN_LIMIT:
        raise CloudError("Upstash embedding input is empty or exceeds the 8191-byte guard")


class UpstashIndex:
    def __init__(self, client: Index, retries: int):
        self.client = client
        self.retries = retries
        self.namespace = ""
        self.request_count = 0

    def call[T](self, operation: str, fn: Callable[[], T]) -> T:
        for attempt in range(self.retries + 1):
            status = None
            after = None
            try:
                self.request_count += 1
                return fn()
            except httpx.HTTPStatusError as exc:
                status = exc.response.status_code
                after = exc.response.headers.get("Retry-After")
                failure = f"{operation}: Upstash returned HTTP {status}"
                if status not in RETRYABLE:
                    raise CloudError(failure, status) from None
            except httpx.TransportError:
                failure = f"{operation}: Upstash connection failed or timed out"
            except (UpstashError, ValueError, KeyError, TypeError):
                raise CloudError(f"{operation}: Upstash rejected the request or response") from None
            if attempt == self.retries:
                raise CloudError(failure, status)
            delay = retry_delay(after, attempt)
            if delay > MAX_RETRY_WAIT:
                raise CloudError(f"{failure}. Retry-After exceeds the retry budget", status)
            sleep(delay)
        raise AssertionError("retry count must be non-negative")

    def ensure_collection(self, owner: str | None, *, create: bool) -> bool:
        info = self.call("Read index configuration", self.client.info)
        dense, sparse = info.dense_index, info.sparse_index
        if (
            dense is None
            or sparse is None
            or dense.dimension != DIMENSIONS
            or dense.similarity_function.upper() != "COSINE"
            or dense.embedding_model.lower().replace("_", "-").removeprefix("openai/")
            != "text-embedding-3-small"
            or sparse.embedding_model.upper() != "BM25"
        ):
            raise CloudError("Expected an Upstash hybrid index with 1536 COSINE, OpenAI, and BM25")
        if owner is None:
            return False
        self.namespace = f"herbie-{UUID(owner).hex}"
        if state := info.namespaces.get(self.namespace):
            if state.pending_vector_count:
                wait_for(self.ready, "completion of previously pending vectors")
        # An empty namespace is created by its first upsert.
        return True

    def ready(self) -> bool:
        info = self.call("Read namespace status", self.client.info)
        state = info.namespaces.get(self.namespace)
        return state is None or state.pending_vector_count == 0

    def manifest(self, owner: str) -> dict[str, dict]:
        points = {}
        cursor = ""
        seen = set()
        while True:
            page = self.call(
                "Read namespace manifest",
                lambda cursor=cursor: self.client.range(
                    cursor=cursor,
                    limit=128,
                    include_metadata=True,
                    include_data=True,
                    namespace=self.namespace,
                ),
            )
            for point in page.vectors:
                payload = unpack(point)
                chunk_id = payload.get("chunk_id")
                if (
                    payload.get("corpus_id") != owner
                    or payload.get("index_schema_version") != INDEX_SCHEMA_VERSION
                    or not isinstance(chunk_id, str)
                    or point.id != point_id(chunk_id)
                    or point.id in points
                    or sha256(payload["text"]) != payload.get("content_hash")
                ):
                    raise CloudError("Upstash namespace contains an invalid or unmanaged record")
                points[point.id] = payload
            cursor = page.next_cursor
            if not cursor:
                return points
            if cursor in seen:
                raise CloudError("Upstash returned a repeated pagination cursor")
            seen.add(cursor)

    def fetch(self, keys: list[str], *, vectors: bool = False) -> dict[str, FetchResult]:
        records = self.call(
            "Fetch records",
            lambda: self.client.fetch(
                ids=keys,
                include_metadata=True,
                include_data=True,
                include_vectors=vectors,
                namespace=self.namespace,
            ),
        )
        return {point.id: point for point in records if point is not None}

    def query(
        self,
        text: str,
        *,
        filter_expression: str,
        top_k: int = 5,
        mode: SearchMode = "hybrid",
        fusion: Fusion | None = None,
        include_data: bool = False,
    ):
        validate_text(text)
        return self.call(
            "Query hosted hybrid index",
            lambda: self.client.query(
                data=text,
                top_k=top_k,
                include_metadata=True,
                include_data=include_data,
                filter=filter_expression,
                query_mode=QueryMode(mode.upper()),
                fusion_algorithm=FusionAlgorithm(fusion.upper()) if fusion else None,
                namespace=self.namespace,
            ),
        )

    def search(
        self, text: str, *, filter_expression: str, top_k: int, mode: SearchMode, fusion: Fusion
    ) -> list[SearchHit]:
        records = self.query(
            text,
            filter_expression=filter_expression,
            top_k=top_k,
            mode=mode,
            fusion=fusion if mode == "hybrid" else None,
            include_data=True,
        )
        if not isinstance(records, list):
            raise CloudError("Malformed Upstash query response")
        return [SearchHit(row.id, row.score, row.metadata, row.data) for row in records]

    def put(self, records: list[Data] | list[Vector], expected: dict[str, dict]) -> None:
        attempted = False

        def matches() -> set[str]:
            return {
                key
                for key, point in self.fetch(list(expected)).items()
                if expected.get(key) == unpack(point)
            }

        def write() -> str:
            nonlocal attempted
            visible = matches() if attempted else set()
            pending = [record for record in records if record.id not in visible]
            if not pending:
                return "Success"
            attempted = True
            return self.client.upsert(vectors=pending, namespace=self.namespace)

        if self.call("Upsert records", write) != "Success":
            raise CloudError("Upstash did not acknowledge upsert")
        wait_for(lambda: matches() == expected.keys(), "upserted records")

    def embed(self, points: dict[str, dict]) -> None:
        for payload in points.values():
            validate_text(payload["text"])
        self.put(
            [
                Data(id=key, data=payload["text"], metadata=metadata(payload))
                for key, payload in points.items()
            ],
            points,
        )

    def reuse(self, points: dict[str, tuple[dict, str]]) -> None:
        donors = self.fetch(sorted({donor for _, donor in points.values()}), vectors=True)
        records = []
        for key, (payload, donor) in points.items():
            original = donors.get(donor)
            if original is None or original.vector is None or len(original.vector) != DIMENSIONS:
                raise CloudError("Upstash did not return the expected dense vector for reuse")
            if original.sparse_vector is None or original.data != payload["text"]:
                raise CloudError(
                    "Upstash did not return matching data and a sparse vector for reuse"
                )
            records.append(
                Vector(
                    id=key,
                    vector=original.vector,
                    sparse_vector=original.sparse_vector,
                    metadata=metadata(payload),
                    data=payload["text"],
                )
            )
        self.put(records, {key: payload for key, (payload, _) in points.items()})

    def remove(self, keys: list[str]) -> None:
        self.call(
            "Delete stale records", lambda: self.client.delete(ids=keys, namespace=self.namespace)
        )
        wait_for(lambda: not self.fetch(keys), "deleted records")

    def confirm(self, owner: str, desired: dict[str, dict]) -> None:
        wait_for(lambda: self.manifest(owner) == desired, "namespace manifest")
