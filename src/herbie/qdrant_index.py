"""Qdrant Managed Cloud access. All Document inference is server-side."""

import math
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from time import sleep
from urllib.parse import urlsplit

import httpx
from qdrant_client import QdrantClient, models
from qdrant_client.http.exceptions import ResponseHandlingException, UnexpectedResponse

from herbie.index_corpus import (
    DENSE_DIMENSION,
    DENSE_MODEL,
    DENSE_TOKEN_LIMIT,
    INDEX_SCHEMA_VERSION,
    SPARSE_MODEL,
    TOKENIZER_HASH,
    point_id,
)
from herbie.records import sha256
from herbie.vector_store import CloudError as CloudError
from herbie.wikipedia import MAX_RETRY_WAIT, retry_delay

DENSE = "dense"
SPARSE = "sparse"
RETRYABLE = {408, 429, 500, 502, 503, 504}
READ_CONSISTENCY = models.ReadConsistencyType.ALL
WRITE_ORDER = models.WriteOrdering.STRONG


@dataclass(frozen=True)
class CloudSettings:
    url: str
    api_key: str = field(repr=False)
    collection: str

    @classmethod
    def from_env(cls, env) -> "CloudSettings":
        names = ("HERBIE_QDRANT_URL", "HERBIE_QDRANT_API_KEY", "HERBIE_QDRANT_COLLECTION")
        values = [env.get(name, "").strip() for name in names]
        missing = [name for name, value in zip(names, values, strict=True) if not value]
        if missing:
            raise CloudError("Missing Qdrant configuration: " + ", ".join(missing))
        url, key, collection = values
        try:
            endpoint = urlsplit(url)
            host = endpoint.hostname or ""
            valid = (
                endpoint.scheme == "https"
                and re.fullmatch(r"(?:[a-z0-9-]+\.)+cloud\.qdrant\.io", host)
                and endpoint.username is None
                and endpoint.password is None
                and endpoint.port in (None, 443, 6333)
                and endpoint.path in ("", "/")
                and not endpoint.query
                and not endpoint.fragment
                and not any(char.isspace() for char in url)
            )
        except ValueError:
            valid = False
        if not valid:
            raise CloudError("HERBIE_QDRANT_URL must be an HTTPS Managed Cloud cluster endpoint")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", collection):
            raise CloudError("HERBIE_QDRANT_COLLECTION must be a simple collection name")
        if not key.isascii() or not key.isprintable() or any(char.isspace() for char in key):
            raise CloudError("HERBIE_QDRANT_API_KEY contains invalid characters")
        return cls(url, key, collection)


def collection_metadata(owner: str | None) -> dict:
    return {
        "herbie": {
            "index_schema_version": INDEX_SCHEMA_VERSION,
            "corpus_id": owner,
            "dense_model": DENSE_MODEL,
            "sparse_model": SPARSE_MODEL,
            "tokenizer_sha256": TOKENIZER_HASH,
            "dense_token_limit": DENSE_TOKEN_LIMIT,
        }
    }


def validate_collection(info: models.CollectionInfo, owner: str | None) -> None:
    dense = info.config.params.vectors
    sparse = info.config.params.sparse_vectors or {}
    if (
        not isinstance(dense, dict)
        or set(dense) != {DENSE}
        or dense[DENSE].size != DENSE_DIMENSION
        or dense[DENSE].distance != models.Distance.COSINE
        or dense[DENSE].multivector_config is not None
        or set(sparse) != {SPARSE}
        or sparse[SPARSE].modifier != models.Modifier.IDF
    ):
        raise CloudError("Incompatible Qdrant collection: expected dense cosine 384 and sparse IDF")
    if (
        owner is None
        or (info.config.metadata or {}).get("herbie") != collection_metadata(owner)["herbie"]
    ):
        raise CloudError("Qdrant collection model or corpus ownership metadata does not match")


def new_client(settings: CloudSettings, timeout: int) -> QdrantClient:
    return QdrantClient(
        url=settings.url,
        api_key=settings.api_key,
        cloud_inference=True,
        prefer_grpc=False,
        timeout=timeout,
        check_compatibility=False,
        follow_redirects=False,
    )


class CloudIndex:
    def __init__(self, client: QdrantClient, collection: str, retries: int):
        self.client = client
        self.collection = collection
        self.retries = retries

    def embed(self, points: dict[str, dict]) -> None:
        self.put(
            [
                models.PointStruct(
                    id=key, vector=inference_vectors(payload["text"]), payload=payload
                )
                for key, payload in points.items()
            ]
        )

    def reuse(self, points: dict[str, tuple[dict, str]]) -> None:
        vectors = self.vectors(sorted({donor for _, donor in points.values()}))
        self.put(
            [
                models.PointStruct(id=key, vector=vectors[donor], payload=payload)
                for key, (payload, donor) in points.items()
            ]
        )

    def confirm(self, owner: str, desired: dict[str, dict]) -> None:
        # Qdrant writes already require a completed acknowledgement.
        pass

    def call[T](self, operation: str, request: Callable[[], T]) -> T:
        for attempt in range(self.retries + 1):
            retry_after = None
            status = None
            try:
                return request()
            except UnexpectedResponse as exc:
                status = exc.status_code
                if status in (401, 403):
                    raise CloudError(
                        f"{operation}: Qdrant denied access (HTTP {status})", status
                    ) from None
                failure = f"{operation}: Qdrant returned HTTP {status}"
                if status not in RETRYABLE:
                    raise CloudError(failure, status) from None
                retry_after = exc.headers.get("Retry-After")
            except ResponseHandlingException as exc:
                if not isinstance(exc.source, httpx.TransportError):
                    raise CloudError(f"{operation}: unreadable Qdrant response") from None
                failure = f"{operation}: Qdrant connection failed or timed out"
            except httpx.TransportError:
                failure = f"{operation}: Qdrant connection failed or timed out"
            if attempt == self.retries:
                raise CloudError(failure, status)
            delay = retry_delay(retry_after, attempt)
            if delay > MAX_RETRY_WAIT:
                raise CloudError(f"{failure}; server requested a longer retry wait", status)
            sleep(delay)
        raise AssertionError("retry count must be non-negative")

    def ensure_collection(self, owner: str | None, *, create: bool) -> bool:
        try:
            info = self.call("Read collection", lambda: self.client.get_collection(self.collection))
        except CloudError as exc:
            if exc.status != 404:
                raise
            if not create:
                return False
            try:
                self.call(
                    "Create collection",
                    lambda: self.client.create_collection(
                        self.collection,
                        vectors_config={
                            DENSE: models.VectorParams(
                                size=DENSE_DIMENSION, distance=models.Distance.COSINE
                            )
                        },
                        sparse_vectors_config={
                            SPARSE: models.SparseVectorParams(modifier=models.Modifier.IDF)
                        },
                        metadata=collection_metadata(owner),
                    ),
                )
            except CloudError as create_error:
                if create_error.status != 409:
                    raise
            info = self.call("Read collection", lambda: self.client.get_collection(self.collection))
        validate_collection(info, owner)
        return True

    def manifest(self, owner: str) -> dict[str, dict]:
        points = {}
        offset = None
        seen_offsets = set()
        while True:
            page, offset = self.call(
                "Read point manifest",
                lambda offset=offset: self.client.scroll(
                    self.collection,
                    limit=128,
                    offset=offset,
                    with_payload=True,
                    with_vectors=False,
                    consistency=READ_CONSISTENCY,
                ),
            )
            for point in page:
                payload = point.payload or {}
                key = str(point.id)
                chunk_id = payload.get("chunk_id")
                text = payload.get("text")
                if (
                    payload.get("corpus_id") != owner
                    or payload.get("index_schema_version") != INDEX_SCHEMA_VERSION
                    or not isinstance(chunk_id, str)
                    or key != point_id(chunk_id)
                    or key in points
                    or not isinstance(text, str)
                    or payload.get("content_hash") != sha256(text)
                ):
                    raise CloudError("Collection contains an invalid or unmanaged point")
                points[key] = payload
            if offset is None:
                return points
            if str(offset) in seen_offsets:
                raise CloudError("Qdrant returned a repeated pagination offset")
            seen_offsets.add(str(offset))

    def vectors(self, keys: list[str]) -> dict[str, dict]:
        records = self.call(
            "Read reusable vectors",
            lambda: self.client.retrieve(
                self.collection,
                ids=keys,
                with_payload=False,
                with_vectors=[DENSE, SPARSE],
                consistency=READ_CONSISTENCY,
            ),
        )
        result = {}
        for record in records:
            vector = record.vector
            if not isinstance(vector, dict):
                raise CloudError("Qdrant returned an incompatible vector record")
            dense, sparse = vector.get(DENSE), vector.get(SPARSE)
            if (
                not isinstance(dense, list)
                or len(dense) != DENSE_DIMENSION
                or not all(
                    isinstance(value, int | float) and math.isfinite(value) for value in dense
                )
                or not isinstance(sparse, models.SparseVector)
                or len(sparse.indices) != len(sparse.values)
                or not all(math.isfinite(value) for value in sparse.values)
            ):
                raise CloudError("Qdrant returned incompatible dense or sparse vectors")
            result[str(record.id)] = {DENSE: dense, SPARSE: sparse}
        if result.keys() != set(keys):
            raise CloudError("Qdrant could not return every reusable vector")
        return result

    def put(self, points: list[models.PointStruct]) -> None:
        attempted = False

        def write() -> models.UpdateResult | None:
            nonlocal attempted
            pending = points
            if attempted:
                existing = self.client.retrieve(
                    self.collection,
                    ids=[point.id for point in points],
                    with_payload=True,
                    with_vectors=False,
                    consistency=READ_CONSISTENCY,
                )
                by_id = {str(point.id): point.payload for point in existing}
                pending = [point for point in points if by_id.get(str(point.id)) != point.payload]
            if not pending:
                return None
            attempted = True
            return self.client.upsert(
                self.collection, points=pending, wait=True, ordering=WRITE_ORDER
            )

        result = self.call("Upsert points", write)
        if result is not None:
            self.require_completed(result)

    def remove(self, keys: list[str]) -> None:
        result = self.call(
            "Delete stale points",
            lambda: self.client.delete(
                self.collection,
                points_selector=models.PointIdsList(points=keys),
                wait=True,
                ordering=WRITE_ORDER,
            ),
        )
        self.require_completed(result)

    @staticmethod
    def require_completed(result: models.UpdateResult) -> None:
        if result.status != models.UpdateStatus.COMPLETED:
            raise CloudError("Qdrant did not confirm completion; rerun to reconcile")


def inference_vectors(text: str) -> dict[str, models.Document]:
    return {
        DENSE: models.Document(text=text, model=DENSE_MODEL),
        SPARSE: models.Document(text=text, model=SPARSE_MODEL, options={"language": "english"}),
    }
