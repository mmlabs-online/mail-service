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


def test_import_fails_staging_mailpit_without_allowlist() -> None:
    result = _run({"APP_ENV": "staging", "MAIL_TRANSPORT": "mailpit", "MAILPIT_HOST": "mailpit"})
    assert result.returncode != 0
    assert "MAIL_RECIPIENT_ALLOWLIST" in result.stderr


def test_import_fails_production_with_allowlist() -> None:
    result = _run({**PRODUCTION_ENV, "MAIL_RECIPIENT_ALLOWLIST": f'["{SENTINEL}@example.com"]'})
    assert result.returncode != 0
    assert "MAIL_RECIPIENT_ALLOWLIST" in result.stderr
    assert SENTINEL.lower() not in result.stderr.lower()  # entries are lowercased


def test_import_fails_staging_gmail_without_credentials() -> None:
    result = _run(
        {
            "APP_ENV": "staging",
            "MAIL_TRANSPORT": "gmail",
            "MAIL_RECIPIENT_ALLOWLIST": '["a@example.com"]',
            "SMTP_USERNAME": SENTINEL,
        }
    )
    assert result.returncode != 0
    assert "SMTP_PASSWORD" in result.stderr
    assert SENTINEL not in result.stderr


def test_import_fails_non_json_allowlist() -> None:
    result = _run({"MAIL_RECIPIENT_ALLOWLIST": f"{SENTINEL}@x.com"})
    assert result.returncode != 0
    assert "mail_recipient_allowlist" in result.stderr.lower()
    assert SENTINEL not in result.stderr


def test_app_info_logs_reach_stdout() -> None:
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import app.main, logging; logging.getLogger('app.probe').info('probe_line')",
        ],
        env={"PATH": os.environ.get("PATH", "")},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0
    assert "probe_line" in result.stdout
    assert "probe_line" not in result.stderr
