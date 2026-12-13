"""Persist isolated, ordered conversations separately from the knowledge corpus."""
import json
import re
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from herbie.records import canonical_json

APPLICATION_ID = 0x48455243
SCHEMA_VERSION = 2
TITLE_LIMIT = 80


def question_title(question: str) -> str:
    title = " ".join(question.split())
    return title if len(title) <= TITLE_LIMIT else title[: TITLE_LIMIT - 1].rstrip() + "…"

def conversation_title(
    question: str,
    response_json: str | None = None,
) -> str:
    text = " ".join(question.split())
    framework = {}

    if response_json:
        try:
            payload = json.loads(response_json)

            if isinstance(payload, dict):
                framework = payload.get("framework") or {}

            if not isinstance(framework, dict):
                framework = {}

        except (ValueError, TypeError):
            framework = {}

    headline = framework.get("headline")

    subjects = [
        item["name"].split(" (", 1)[0].strip()
        for item in framework.get("subjects", [])
        if isinstance(item, dict)
        and item.get("role") == "primary"
        and isinstance(item.get("name"), str)
    ]

    subjects = list(dict.fromkeys(subjects))

    if isinstance(headline, str) and headline.strip():
        title = headline.strip()

        if len(subjects) == 1 and title.casefold() == subjects[0].casefold():
            title = f"{subjects[0]} Overview"

        return question_title(title)

    if len(subjects) >= 2:
        if re.search(
            r"\b(compare|versus|vs|difference|stronger)\b",
            text,
            re.IGNORECASE,
        ):
            return question_title(" vs ".join(subjects[:3]))

    if len(subjects) == 1:
        subject = subjects[0]

        facets = [
            (r"\b(philosophy|ideology|worldview)\b", "Philosophy"),
            (r"\b(origin|origins|backstory)\b", "Origins"),
            (r"\b(powers|abilities|strength)\b", "Powers and Abilities"),
            (r"\b(evolution|history|timeline)\b", "History"),
            (r"\b(creator|created|creation)\b", "Creation"),
            (r"\b(relationship|lineage|offspring)\b", "Relationships"),
        ]

        for pattern, label in facets:
            if re.search(pattern, text, re.IGNORECASE):
                return question_title(f"{subject}: {label}")

        if re.match(
            r"^(tell me about|who is|explain|explore)",
            text,
            re.IGNORECASE,
        ):
            return question_title(f"{subject} Overview")

    if re.fullmatch(
        r"(hi|hello|hey|good morning|good evening)[!. ]*",
        text,
        re.IGNORECASE,
    ):
        return "Getting Started"

    title = re.sub(
        r"^(please\s+)?"
        r"(tell me about|explain to me|explain|"
        r"i want to know about|"
        r"take me into the rabbit hole of)\s+",
        "",
        text,
        flags=re.IGNORECASE,
    ).strip(" ?.!")

    if title:
        title = title[0].upper() + title[1:]

    return question_title(title or "New Conversation")


class ConversationError(ValueError):
    """An unknown conversation, incompatible store, or stale turn."""


class ConversationNotFound(ConversationError):
    """No conversation exists at the requested identity."""


class ConversationConflict(ConversationError):
    """The conversation advanced since the turn's snapshot."""


@dataclass(frozen=True)
class Conversation:
    id: str
    created_at: str
    revision: int
    title: str | None = None


@dataclass(frozen=True)
class StoredMessage:
    id: str
    conversation_id: str
    position: int
    role: str
    text: str
    created_at: str
    effective_query: str | None
    continuity: str | None
    status: str | None
    response_json: str | None = None


@dataclass(frozen=True)
class HistoryBudget:
    turns: int = 8
    bytes: int = 4096

    def __post_init__(self):
        if not 0 <= self.turns <= 100 or not 0 <= self.bytes <= 65536:
            raise ValueError("history budget must be 0–100 turns and 0–65,536 bytes")


class ConversationStore:
    def __init__(self, path: Path):
        self.path = path

    @contextmanager
    def _transaction(
        self, *, write: bool = False, initialize: bool = False
    ) -> Iterator[sqlite3.Connection]:
        if not initialize and not self.path.is_file():
            raise ConversationNotFound("Conversation store does not exist")
        mode = "rwc" if initialize else "rw" if write else "ro"
        while True:
            with closing(
                sqlite3.connect(f"{self.path.resolve().as_uri()}?mode={mode}", uri=True)
            ) as db:
                db.row_factory = sqlite3.Row
                db.execute("PRAGMA foreign_keys = ON")
                db.execute("BEGIN" if mode == "ro" else "BEGIN IMMEDIATE")
                with db:
                    app = db.execute("PRAGMA application_id").fetchone()[0]
                    version = db.execute("PRAGMA user_version").fetchone()[0]
                    if (app, version) == (APPLICATION_ID, 1):
                        if mode == "ro":
                            mode = "rw"
                            continue
                        self._upgrade(db)
                    elif (
                        initialize
                        and (app, version) == (0, 0)
                        and not db.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone()
                    ):
                        self._initialize(db)
                    elif (app, version) != (APPLICATION_ID, SCHEMA_VERSION):
                        raise ConversationError("Unsupported H.E.R.B.I.E. conversation store")
                    yield db
                    return

    @staticmethod
    def _initialize(db: sqlite3.Connection) -> None:
        db.execute(f"PRAGMA application_id = {APPLICATION_ID}")
        db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        db.execute("""
            CREATE TABLE conversations (
                id TEXT PRIMARY KEY NOT NULL,
                created_at TEXT NOT NULL,
                revision INTEGER NOT NULL CHECK (revision >= 0),
                title TEXT
            )
        """)
        db.execute("""
            CREATE TABLE messages (
                id TEXT PRIMARY KEY NOT NULL,
                conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
                position INTEGER NOT NULL CHECK (position > 0),
                role TEXT NOT NULL,
                text TEXT NOT NULL,
                created_at TEXT NOT NULL,
                effective_query TEXT,
                continuity TEXT,
                status TEXT,
                response_json TEXT,
                UNIQUE (conversation_id, position),
                CHECK (
                    (role = 'user' AND position % 2 = 1 AND status IS NULL)
                    OR (role = 'assistant' AND position % 2 = 0 AND status IS NOT NULL
                        AND effective_query IS NULL AND continuity IS NULL)
                )
            )
        """)

    @staticmethod
    def _upgrade(db: sqlite3.Connection) -> None:
        db.execute("ALTER TABLE conversations ADD COLUMN title TEXT")
        db.execute("ALTER TABLE messages ADD COLUMN response_json TEXT")
        for row in db.execute("SELECT conversation_id, text FROM messages WHERE position = 1"):
            db.execute(
                "UPDATE conversations SET revision = revision + 1, title = coalesce(title, ?) "
                "WHERE id = ?",
                (
                    conversation_title(question, response_json) or None,
                    current.id,
                ),
            )
        db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    @staticmethod
    def _conversation(db: sqlite3.Connection, conversation_id: str) -> Conversation:
        row = db.execute(
            "SELECT id, created_at, revision, title FROM conversations WHERE id = ?",
            (conversation_id,),
        ).fetchone()
        if row is None:
            raise ConversationNotFound("Conversation was not found")
        return Conversation(**row)

    def initialize(self) -> None:
        with self._transaction(write=True, initialize=True):
            pass

    def create(self) -> Conversation:
        conversation = Conversation(str(uuid4()), datetime.now(UTC).isoformat(), 0)
        with self._transaction(write=True, initialize=True) as db:
            db.execute(
                "INSERT INTO conversations (id, created_at, revision) VALUES (?, ?, ?)",
                (conversation.id, conversation.created_at, conversation.revision),
            )
        return conversation

    def list_conversations(
        self, *, limit: int = 20, offset: int = 0, query: str = ""
    ) -> tuple[list[Conversation], int]:
        if not 1 <= limit <= 100 or offset < 0:
            raise ValueError("invalid conversation page")
        if not self.path.is_file():
            return [], 0
        with self._transaction() as db:
            db.create_function("casefold", 1, str.casefold, deterministic=True)
            predicate = "WHERE instr(casefold(coalesce(title, '')), ?) > 0" if query else ""
            arguments = (query.casefold(),) if query else ()
            total = db.execute(
                f"SELECT count(*) FROM conversations {predicate}", arguments
            ).fetchone()[0]
            rows = db.execute(
                f"SELECT * FROM conversations {predicate} "
                "ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
                (*arguments, limit, offset),
            ).fetchall()
        return [Conversation(**row) for row in rows], total

    def read(
        self, conversation_id: str, *, limit: int = 50, offset: int = 0
    ) -> tuple[Conversation, list[StoredMessage]]:
        if not 1 <= limit <= 200 or offset < 0:
            raise ValueError("invalid transcript page")
        with self._transaction() as db:
            conversation = self._conversation(db, conversation_id)
            rows = db.execute(
                "SELECT * FROM messages WHERE conversation_id = ? "
                "ORDER BY position DESC LIMIT ? OFFSET ?",
                (conversation_id, limit, offset),
            ).fetchall()
        return conversation, [StoredMessage(**row) for row in reversed(rows)]

    def history(
        self, conversation_id: str, budget: HistoryBudget
    ) -> tuple[Conversation, tuple[StoredMessage, ...]]:
        with self._transaction() as db:
            conversation = self._conversation(db, conversation_id)
            rows = db.execute(
                """SELECT id, conversation_id, position, role, text, created_at,
                effective_query, continuity, status
                FROM messages WHERE conversation_id = ? AND role = 'user'
                ORDER BY position DESC LIMIT ?""",
                (conversation_id, budget.turns),
            ).fetchall()
        recent: list[StoredMessage] = []
        remaining = budget.bytes
        for row in rows:
            size = len(canonical_json([row["effective_query"], row["continuity"]]).encode("utf-8"))
            if size > remaining:
                break
            recent.append(StoredMessage(**row))
            remaining -= size
        return conversation, tuple(reversed(recent))

    def append_turn(
        self,
        conversation: Conversation,
        *,
        question: str,
        effective_query: str | None,
        continuity: str | None,
        answer: str,
        status: str,
        response_json: str | None = None,
        check_active: Callable[[], object] | None = None,
    ) -> tuple[StoredMessage, StoredMessage]:
        created_at = datetime.now(UTC).isoformat()
        position = conversation.revision * 2 + 1
        user = StoredMessage(
            str(uuid4()),
            conversation.id,
            position,
            "user",
            question,
            created_at,
            effective_query,
            continuity,
            None,
        )
        assistant = StoredMessage(
            str(uuid4()),
            conversation.id,
            position + 1,
            "assistant",
            answer,
            created_at,
            None,
            None,
            status,
            response_json,
        )
        with self._transaction(write=True) as db:
            if check_active is not None:
                check_active()
            current = self._conversation(db, conversation.id)
            if current.revision != conversation.revision:
                raise ConversationConflict(
                    "Conversation advanced during the request. Retry the turn."
                )
            for message in (user, assistant):
                db.execute(
                    """INSERT INTO messages VALUES
                    (:id, :conversation_id, :position, :role, :text, :created_at,
                     :effective_query, :continuity, :status, :response_json)""",
                    vars(message),
                )
            db.execute(
                "UPDATE conversations SET revision = revision + 1, title = coalesce(title, ?) "
                "WHERE id = ?",
                (
                    conversation_title(question, response_json) or None,
                    current.id,
                ),
            )
            if check_active is not None:
                check_active()
        return user, assistant

    def replace_latest_answer(
        self,
        conversation: Conversation,
        message_id: str,
        *,
        answer: str,
        status: str,
        response_json: str,
        check_active: Callable[[], object],
    ) -> None:
        with self._transaction(write=True) as db:
            check_active()
            current = self._conversation(db, conversation.id)
            latest = db.execute(
                "SELECT id, role FROM messages WHERE conversation_id = ? "
                "ORDER BY position DESC LIMIT 1",
                (conversation.id,),
            ).fetchone()
            if (
                current.revision != conversation.revision
                or not latest
                or (latest["id"], latest["role"]) != (message_id, "assistant")
            ):
                raise ConversationConflict("The conversation's latest answer changed.")
            db.execute(
                "UPDATE messages SET text = ?, status = ?, response_json = ? WHERE id = ?",
                (answer, status, response_json, message_id),
            )
            db.execute(
                "UPDATE conversations SET revision = revision + 1 WHERE id = ?", (current.id,)
            )
            check_active()

    def rename(self, conversation_id: str, title: str) -> Conversation:
        title = " ".join(title.split())
        if not 1 <= len(title) <= TITLE_LIMIT:
            raise ValueError("Title must contain 1–80 characters")
        with self._transaction(write=True) as db:
            if (
                db.execute(
                    "UPDATE conversations SET title = ? WHERE id = ?", (title, conversation_id)
                ).rowcount
                == 0
            ):
                raise ConversationNotFound("Conversation was not found")
            return self._conversation(db, conversation_id)

    def delete(self, conversation_id: str) -> None:
        with self._transaction(write=True) as db:
            if (
                db.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,)).rowcount
                == 0
            ):
                raise ConversationNotFound("Conversation was not found")
