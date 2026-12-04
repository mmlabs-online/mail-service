import os
import subprocess
import sys

from tests.conftest import PRODUCTION_ENV

SENTINEL = "SENTINEL-do-not-leak-9f3a"


def _run(env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-c", "import app.main"],
        env={"PATH": os.environ.get("PATH", ""), **env},
        capture_output=True,
        text=True,
        check=False,
    )


def test_import_fails_in_production_without_keys() -> None:
    env = {**PRODUCTION_ENV, "SMTP_PASSWORD": SENTINEL}
    del env["SMTP_USERNAME"]
    result = _run(env)
    assert result.returncode != 0
    assert "SMTP_USERNAME" in result.stderr
    assert SENTINEL not in result.stderr


def test_import_ok_by_default() -> None:
    assert _run({}).returncode == 0


def test_import_fails_local_gmail() -> None:
    result = _run({"APP_ENV": "local", "MAIL_TRANSPORT": "gmail", "SMTP_PASSWORD": SENTINEL})
    assert result.returncode != 0
    assert "MAIL_TRANSPORT" in result.stderr
    assert SENTINEL not in result.stderr


def test_import_fails_gmail_when_app_env_unset() -> None:
    # APP_ENV unset means local, where real mail is refused (interlock; see D4).
    result = _run({"MAIL_TRANSPORT": "gmail", "SMTP_PASSWORD": SENTINEL})
    assert result.returncode != 0
    assert "MAIL_TRANSPORT" in result.stderr
    assert SENTINEL not in result.stderr
