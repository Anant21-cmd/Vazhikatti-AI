"""Unit tests for local SQLite user authentication and per-user state persistence."""

from __future__ import annotations

from pathlib import Path

from src.auth import LocalAuthStore
from src.i18n import SUPPORTED_LANGUAGES, get_auth_strings


def test_register_authenticate_and_persist_state(tmp_path: Path) -> None:
    db_file = tmp_path / "test_users.db"
    store = LocalAuthStore(db_path=db_file)

    bad_user = store.register_user("a", "secret123")
    assert bad_user.ok is False

    bad_pw = store.register_user("anant", "123")
    assert bad_pw.ok is False

    reg = store.register_user(
        username="Anant@Example.com",
        password="mypassword123",
        full_name="Anant Kumar",
        preferred_lang="ta",
        preferred_state="Tamil Nadu",
    )
    assert reg.ok is True
    assert reg.user is not None
    assert reg.user.username == "anant@example.com"

    dup = store.register_user("anant@example.com", "anotherpw1")
    assert dup.ok is False

    wrong_pw = store.authenticate_user("anant@example.com", "wrongpw")
    assert wrong_pw.ok is False

    store.save_user_state(
        "anant@example.com",
        preferred_lang="en",
        preferred_state="Karnataka",
        checked_docs={"driving_license:learners_licence:age_proof": True, "unused": False},
    )

    auth = store.authenticate_user("ANANT@example.com", "mypassword123")
    assert auth.ok is True
    assert auth.user is not None
    assert auth.user.full_name == "Anant Kumar"
    assert auth.user.preferred_lang == "en"
    assert auth.user.preferred_state == "Karnataka"
    assert auth.user.checked_docs == {"driving_license:learners_licence:age_proof": True}


def test_auth_strings_present_for_all_languages() -> None:
    for lang in SUPPORTED_LANGUAGES:
        if lang.code == "auto":
            continue
        auth_ui = get_auth_strings(lang.code)
        for key in ("welcome", "sign_in_tab", "register_tab", "sign_in_btn", "register_btn", "guest_btn", "sign_out_btn"):
            assert auth_ui.get(key)
