"""Provider-independent operations needed by index reconciliation."""

from dataclasses import dataclass
from typing import Literal, Protocol

SearchMode = Literal["hybrid", "dense", "sparse"]
Fusion = Literal["rrf", "dbsf"]


@dataclass(frozen=True)
class SearchHit:
    point_id: str
    score: float
    metadata: dict | None
    text: str | None


class VectorReader(Protocol):
    def search(
        self, text: str, *, filter_expression: str, top_k: int, mode: SearchMode, fusion: Fusion
    ) -> list[SearchHit]: ...


class CloudError(Exception):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class VectorStore(Protocol):
    def ensure_collection(self, owner: str | None, *, create: bool) -> bool: ...
    def manifest(self, owner: str) -> dict[str, dict]: ...
    def embed(self, points: dict[str, dict]) -> None: ...
    def reuse(self, points: dict[str, tuple[dict, str]]) -> None: ...
    def remove(self, keys: list[str]) -> None: ...
    def confirm(self, owner: str, desired: dict[str, dict]) -> None: ...


class RetrievalVectorStore(VectorStore, VectorReader, Protocol):
    """Combined interface for providers supporting indexing and retrieval."""
