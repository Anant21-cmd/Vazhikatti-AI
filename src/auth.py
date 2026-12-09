"""Local SQLite authentication and per-user checklist/preference persistence."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import hmac
import importlib
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
from typing import Any


DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "users.db"
PBKDF2_ITERATIONS = 200_000
USERNAME_RE = re.compile(r"^[a-z0-9._@+-]{3,64}$")


@dataclass(frozen=True)
class UserProfile:
    """Authenticated user profile and persisted preferences."""

    username: str
    full_name: str
    preferred_lang: str = "ta"
    preferred_state: str = "Not specified"
    checked_docs: dict[str, bool] | None = None
    chat_history: list[dict[str, Any]] | None = None
    active_service_id: str | None = None
    active_subtype_id: str | None = None
    life_event_id: str = "turned_18"
    household_assets: list[str] | None = None
    is_guest: bool = False


@dataclass(frozen=True)
class AuthResult:
    """Outcome of a login or registration attempt."""

    ok: bool
    message: str
    user: UserProfile | None = None


def _hash_password(password: str, salt: bytes | None = None) -> str:
    salt_bytes = salt if salt is not None else secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt_bytes, PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt_bytes.hex()}${digest.hex()}"


def _verify_password(password: str, stored_hash: str) -> bool:
    try:
        algo, iter_str, salt_hex, digest_hex = stored_hash.split("$", 3)
        if algo != "pbkdf2_sha256":
            return False
        iterations = int(iter_str)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
    except (ValueError, TypeError):
        return False
    candidate = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(candidate, expected)


class LocalAuthStore:
    """Manages user accounts and saved progress in local SQLite or optional PostgreSQL (DATABASE_URL)."""

    def __init__(self, db_path: Path | str = DEFAULT_DB_PATH, database_url: str | None = None) -> None:
        self.db_path = Path(db_path)
        env_url = (database_url if database_url is not None else os.getenv("DATABASE_URL", "")).strip()
        self.database_url = env_url
        self._pg_mod: Any = None
        if self.database_url.startswith(("postgres://", "postgresql://")):
            try:
                self._pg_mod = importlib.import_module("psycopg")
            except ImportError:
                self._pg_mod = None
        self.backend = "postgres" if self._pg_mod is not None else "sqlite"
        if self.backend == "sqlite":
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> Any:
        if self.backend == "postgres":
            rows_mod = importlib.import_module("psycopg.rows")
            return self._pg_mod.connect(self.database_url, row_factory=rows_mod.dict_row)
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _sql(self, query: str) -> str:
        return query.replace("?", "%s") if self.backend == "postgres" else query

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    username TEXT PRIMARY KEY,
                    full_name TEXT NOT NULL,
                    password_hash TEXT NOT NULL,
                    preferred_lang TEXT NOT NULL DEFAULT 'ta',
                    preferred_state TEXT NOT NULL DEFAULT 'Not specified',
                    checked_docs_json TEXT NOT NULL DEFAULT '{}',
                    chat_history_json TEXT NOT NULL DEFAULT '[]',
                    active_service_id TEXT,
                    active_subtype_id TEXT,
                    life_event_id TEXT NOT NULL DEFAULT 'turned_18',
                    household_assets_json TEXT NOT NULL DEFAULT '[]',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            migrations = {
                "chat_history_json": "TEXT NOT NULL DEFAULT '[]'",
                "active_service_id": "TEXT",
                "active_subtype_id": "TEXT",
                "life_event_id": "TEXT NOT NULL DEFAULT 'turned_18'",
                "household_assets_json": "TEXT NOT NULL DEFAULT '[]'",
            }
            if self.backend == "postgres":
                for col_name, col_def in migrations.items():
                    conn.execute(f"ALTER TABLE users ADD COLUMN IF NOT EXISTS {col_name} {col_def}")
            else:
                existing_cols = {
                    row["name"] for row in conn.execute("PRAGMA table_info(users)").fetchall()
                }
                for col_name, col_def in migrations.items():
                    if col_name not in existing_cols:
                        conn.execute(f"ALTER TABLE users ADD COLUMN {col_name} {col_def}")
            conn.commit()

    def register_user(
        self,
        username: str,
        password: str,
        full_name: str = "",
        preferred_lang: str = "ta",
        preferred_state: str = "Not specified",
    ) -> AuthResult:
        """Create a new local user account with salted PBKDF2 password hash."""
        clean_user = username.strip().lower()
        clean_name = full_name.strip() or clean_user.split("@")[0]

        if not USERNAME_RE.fullmatch(clean_user):
            return AuthResult(
                ok=False,
                message="Username/email must be 3–64 characters (letters, digits, ., _, -, +, @).",
            )
        if len(password) < 6:
            return AuthResult(ok=False, message="Password must be at least 6 characters.")

        pw_hash = _hash_password(password)
        try:
            with self._connect() as conn:
                conn.execute(
                    self._sql(
                        """
                        INSERT INTO users (username, full_name, password_hash, preferred_lang, preferred_state, checked_docs_json)
                        VALUES (?, ?, ?, ?, ?, ?)
                        """
                    ),
                    (clean_user, clean_name, pw_hash, preferred_lang, preferred_state, "{}"),
                )
                conn.commit()
        except Exception as exc:
            if "unique" in str(exc).lower() or isinstance(exc, sqlite3.IntegrityError):
                return AuthResult(ok=False, message="An account with this username/email already exists.")
            raise

        return AuthResult(
            ok=True,
            message="Account created successfully.",
            user=UserProfile(
                username=clean_user,
                full_name=clean_name,
                preferred_lang=preferred_lang,
                preferred_state=preferred_state,
                checked_docs={},
            ),
        )

    def authenticate_user(self, username: str, password: str) -> AuthResult:
        """Verify username and password and load saved user preferences."""
        clean_user = username.strip().lower()
        if not clean_user or not password:
            return AuthResult(ok=False, message="Please enter both username/email and password.")

        with self._connect() as conn:
            row = conn.execute(
                self._sql(
                    """
                    SELECT username, full_name, password_hash, preferred_lang, preferred_state,
                           checked_docs_json, chat_history_json, active_service_id, active_subtype_id,
                           life_event_id, household_assets_json
                    FROM users WHERE username = ?
                    """
                ),
                (clean_user,),
            ).fetchone()

        if row is None or not _verify_password(password, row["password_hash"]):
            return AuthResult(ok=False, message="Incorrect username/email or password.")

        try:
            raw_docs = json.loads(row["checked_docs_json"] or "{}")
            checked_docs = {str(k): bool(v) for k, v in raw_docs.items()} if isinstance(raw_docs, dict) else {}
        except ValueError:
            checked_docs = {}

        try:
            raw_chat = json.loads(row["chat_history_json"] or "[]")
            chat_history = [m for m in raw_chat if isinstance(m, dict)] if isinstance(raw_chat, list) else []
        except ValueError:
            chat_history = []

        try:
            raw_assets = json.loads(row["household_assets_json"] or "[]")
            household_assets = [str(a) for a in raw_assets] if isinstance(raw_assets, list) else []
        except ValueError:
            household_assets = []

        return AuthResult(
            ok=True,
            message="Signed in successfully.",
            user=UserProfile(
                username=row["username"],
                full_name=row["full_name"],
                preferred_lang=row["preferred_lang"],
                preferred_state=row["preferred_state"],
                checked_docs=checked_docs,
                chat_history=chat_history,
                active_service_id=row["active_service_id"],
                active_subtype_id=row["active_subtype_id"],
                life_event_id=row["life_event_id"] or "turned_18",
                household_assets=household_assets,
            ),
        )

    def save_user_state(
        self,
        username: str,
        preferred_lang: str,
        preferred_state: str,
        checked_docs: dict[str, Any],
        chat_history: list[dict[str, Any]] | None = None,
        active_service_id: str | None = None,
        active_subtype_id: str | None = None,
        life_event_id: str = "turned_18",
        household_assets: list[str] | None = None,
    ) -> None:
        """Persist user's language, State/UT, checklist, chat history, and roadmap progress."""
        clean_docs = {str(k): bool(v) for k, v in checked_docs.items() if v}
        clean_chat = (chat_history or [])[-30:]
        clean_assets = list(household_assets or [])
        with self._connect() as conn:
            conn.execute(
                self._sql(
                    """
                    UPDATE users
                    SET preferred_lang = ?, preferred_state = ?, checked_docs_json = ?,
                        chat_history_json = ?, active_service_id = ?, active_subtype_id = ?,
                        life_event_id = ?, household_assets_json = ?
                    WHERE username = ?
                    """
                ),
                (
                    preferred_lang,
                    preferred_state,
                    json.dumps(clean_docs),
                    json.dumps(clean_chat),
                    active_service_id,
                    active_subtype_id,
                    life_event_id,
                    json.dumps(clean_assets),
                    username,
                ),
            )
            conn.commit()
