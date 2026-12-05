"""Regenerate `tests/golden/upstream/` from org-admin-api's identity mail builders (read-only).

Stdlib only; not collected by pytest and not run in CI. Run from the repo root:

    python3 -I -B tests/tools/gen_identity_golden.py --source /path/to/org-admin-api

`-B` keeps org-admin-api free of `__pycache__`. The upstream module is loaded by file path under a
private name; org-admin-api's `app` package is never imported. All links and tokens are synthetic.
"""

import argparse
import hashlib
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "tests" / "golden" / "upstream"
_TOKEN = "test-token-not-real-" + "0" * 23  # 43 base64url chars, low entropy, not a secret
_BASE = "https://admin.example.test"

# name -> (mail type, builder name, data). The single source of truth: the tests read cases.json.
CASES = (
    ("IDENTITY_VERIFY_EMAIL", "IDENTITY_VERIFY_EMAIL", "verification_message",
     {"link": f"{_BASE}/verify-email#token={_TOKEN}"}),
    ("IDENTITY_PASSWORD_RESET", "IDENTITY_PASSWORD_RESET", "reset_message",
     {"link": f"{_BASE}/reset-password#token={_TOKEN}"}),
    ("IDENTITY_ORG_INVITATION", "IDENTITY_ORG_INVITATION", "invitation_message",
     {"link": f"{_BASE}/accept-invitation#token={_TOKEN}",
      "app_name": "Stoktok & <Co>", "org_name": "Công ty Ánh Dương"}),
    ("IDENTITY_ORG_INVITATION.no_org", "IDENTITY_ORG_INVITATION", "invitation_message",
     {"link": f"{_BASE}/accept-invitation#token={_TOKEN}",
      "app_name": "Calechip", "org_name": None}),
)  # fmt: skip


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load(path: Path):  # type: ignore[no-untyped-def]
    spec = importlib.util.spec_from_file_location("_upstream_identity_messages", path)
    if spec is None or spec.loader is None:
        raise SystemExit("cannot load upstream messages.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses need the module registered before exec
    spec.loader.exec_module(module)
    return module


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True, type=Path, help="org-admin-api checkout")
    source = parser.parse_args().source.resolve()
    email_dir = source / "app" / "modules" / "email"
    messages_py = email_dir / "messages.py"
    logo = email_dir / "assets" / "logo-text.png"
    upstream = _load(messages_py)

    OUT.mkdir(parents=True, exist_ok=True)
    cases = []
    for name, mail_type, builder, data in CASES:
        content = getattr(upstream, builder)(**data)
        # Exact bytes as returned (no final newline added); newline="" avoids any translation.
        for suffix, value in (("subject.txt", content.subject), ("html", content.html),
                              ("txt", content.text)):  # fmt: skip
            with (OUT / f"{name}.{suffix}").open("w", encoding="utf-8", newline="") as fh:
                fh.write(value)
        cases.append({"name": name, "type": mail_type, "data": data})
    (OUT / "cases.json").write_text(
        json.dumps({"cases": cases}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    commit = subprocess.run(
        ["git", "-C", str(source), "rev-parse", "HEAD"],  # noqa: S607
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    (OUT / "SOURCE").write_text(
        f"org-admin-api commit: {commit}\n"
        f"app/modules/email/messages.py sha256: {_sha256(messages_py)}\n"
        f"app/modules/email/assets/logo-text.png sha256: {_sha256(logo)}\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
