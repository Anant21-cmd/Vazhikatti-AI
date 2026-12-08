"""Local SQLite authentication and per-user checklist/preference persistence."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import hmac
import json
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
    """Manages local user accounts and saved document checklists in SQLite."""

    def __init__(self, db_path: Path | str = DEFAULT_DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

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
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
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
                    """
                    INSERT INTO users (username, full_name, password_hash, preferred_lang, preferred_state, checked_docs_json)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (clean_user, clean_name, pw_hash, preferred_lang, preferred_state, "{}"),
                )
                conn.commit()
        except sqlite3.IntegrityError:
            return AuthResult(ok=False, message="An account with this username/email already exists.")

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
                "SELECT username, full_name, password_hash, preferred_lang, preferred_state, checked_docs_json FROM users WHERE username = ?",
                (clean_user,),
            ).fetchone()

        if row is None or not _verify_password(password, row["password_hash"]):
            return AuthResult(ok=False, message="Incorrect username/email or password.")

        try:
            raw_docs = json.loads(row["checked_docs_json"] or "{}")
            checked_docs = {str(k): bool(v) for k, v in raw_docs.items()} if isinstance(raw_docs, dict) else {}
        except ValueError:
            checked_docs = {}

        return AuthResult(
            ok=True,
            message="Signed in successfully.",
            user=UserProfile(
                username=row["username"],
                full_name=row["full_name"],
                preferred_lang=row["preferred_lang"],
                preferred_state=row["preferred_state"],
                checked_docs=checked_docs,
            ),
        )

    def save_user_state(
        self,
        username: str,
        preferred_lang: str,
        preferred_state: str,
        checked_docs: dict[str, Any],
    ) -> None:
        """Persist user's language, State/UT, and checklist progress."""
        clean_docs = {str(k): bool(v) for k, v in checked_docs.items() if v}
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE users
                SET preferred_lang = ?, preferred_state = ?, checked_docs_json = ?
                WHERE username = ?
                """,
                (preferred_lang, preferred_state, json.dumps(clean_docs), username),
            )
            conn.commit()
