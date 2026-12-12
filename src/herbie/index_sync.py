"""Reconcile the derived index with an authoritative SQLite snapshot."""

from collections.abc import Sequence
from dataclasses import dataclass

from herbie.vector_store import CloudError, VectorStore


@dataclass
class IndexPlan:
    new: int
    modified: int
    unchanged: int
    removed: int
    embedding_inputs: int
    vector_reuses: int


def batches[T](items: Sequence[T], size: int):
    for start in range(0, len(items), size):
        yield items[start : start + size]


def synchronize(
    cloud: VectorStore,
    desired: dict[str, dict],
    owner: str | None,
    *,
    batch_size: int,
    dry_run: bool = False,
) -> IndexPlan:
    if not dry_run and owner is None:
        raise CloudError("SQLite corpus has no persisted ownership ID")
    exists = cloud.ensure_collection(owner, create=not dry_run)
    remote = cloud.manifest(owner) if exists and owner is not None else {}
    cached = {payload["content_hash"]: key for key, payload in remote.items()}
    changed = [key for key, payload in desired.items() if remote.get(key) != payload]
    removed = sorted(remote.keys() - desired.keys())
    new = len(desired.keys() - remote.keys())
    fresh = []
    reuse = []
    for key in changed:
        digest = desired[key]["content_hash"]
        if key in remote and remote[key]["content_hash"] != digest:
            raise CloudError("Remote point ID matches a chunk with different content")
        donor = cached.setdefault(digest, key)
        if donor == key and key not in remote:
            fresh.append(key)
        else:
            reuse.append((key, donor))
    plan = IndexPlan(
        new=new,
        modified=len(changed) - new,
        unchanged=len(desired) - len(changed),
        removed=len(removed),
        embedding_inputs=len(fresh),
        vector_reuses=len(reuse),
    )
    if dry_run:
        return plan

    for group in batches(fresh, batch_size):
        cloud.embed({key: desired[key] for key in group})
    for group in batches(reuse, batch_size):
        cloud.reuse({key: (desired[key], donor) for key, donor in group})
    for group in batches(removed, batch_size):
        cloud.remove(list(group))
    if owner is not None and (changed or removed):
        cloud.confirm(owner, desired)
    return plan
