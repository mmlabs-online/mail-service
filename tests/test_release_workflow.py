"""Structure and behaviour of the release-log job in `.github/workflows/release.yml` (MAIL-014).

The two steps are run with GitHub's default shell flags and a stub `curl`: no network, fake
credential only. The credential must never reach curl's argument list or any output (R1).
"""

import os
import shutil
import stat
import subprocess
import time
from pathlib import Path
from typing import Any

import pytest
import yaml  # type: ignore[import-untyped]

_ROOT = Path(__file__).resolve().parents[1]
_WORKFLOW = yaml.safe_load((_ROOT / ".github" / "workflows" / "release.yml").read_text())
_JOBS: dict[str, Any] = _WORKFLOW["jobs"]
_JOB: dict[str, Any] = _JOBS["release-log"]
_FAKE = "fake-credential-SENTINEL"
_TAG = "v1.2.3"


def _step(job: dict[str, Any], name: str) -> dict[str, Any]:
    found = [s for s in job["steps"] if s.get("name") == name]
    assert len(found) == 1, name
    step: dict[str, Any] = found[0]
    return step


_BUILD = _step(_JOB, "build the release log body")
_SEND = _step(_JOB, "send the release log write (warning only)")


def test_release_log_job_wiring() -> None:
    assert _JOB["needs"] == ["prepare", "image", "deploy-pr"]
    assert _JOB["if"] == "success()"
    assert _JOB["environment"] == "release"
    assert _JOB["continue-on-error"] is True
    assert _JOB["timeout-minutes"] <= 10
    assert _JOB["permissions"] == {"contents": "read", "pull-requests": "read"}

    checkout = _JOB["steps"][0]
    assert checkout["uses"] == _JOBS["prepare"]["steps"][0]["uses"]
    assert "@3d3c42e5aac5ba805825da76410c181273ba90b1" in checkout["uses"]
    assert checkout["with"] == {"fetch-depth": 0, "persist-credentials": False}

    build_env, send_env = _BUILD["env"], _SEND["env"]
    assert build_env["GH_TOKEN"] == "${{ github.token }}"
    assert "MMLABS_RELEASE_CREDENTIAL" not in build_env
    assert build_env["TAG"] == "${{ needs.prepare.outputs.tag }}"
    assert build_env["DIGEST"] == "${{ needs.image.outputs.digest }}"
    assert build_env["DEPLOYMENT_PR"] == "${{ needs.deploy-pr.outputs.url }}"
    assert send_env["MMLABS_RELEASE_CREDENTIAL"] == "${{ secrets.MMLABS_RELEASE_CREDENTIAL }}"
    assert send_env["APP_KEY"] == "mail-service"
    assert "GH_TOKEN" not in send_env
    assert build_env["BODY"] == send_env["BODY"]

    for step in _JOB["steps"]:
        assert "${{ secrets." not in step.get("run", "")
    build_run, send_run = _BUILD["run"], _SEND["run"]
    assert '--image "$IMAGE@$DIGEST"' in build_run
    assert build_run.count("--image") == 1
    assert "--proto '=https'" in send_run
    for banned in (" -L", " -v", "--trace", "set -x", "add-mask"):
        assert banned not in send_run + build_run

    secrets_step = _step(_JOBS["prepare"], "secrets present")
    assert "MMLABS_RELEASE_CREDENTIAL" not in yaml.safe_dump(secrets_step)


def test_deploy_pr_exposes_validated_url() -> None:
    job = _JOBS["deploy-pr"]
    assert job["outputs"] == {"url": "${{ steps.pr.outputs.url }}"}
    step = _step(job, "pull request on the deployment repo")
    assert step["id"] == "pr"
    run = step["run"]
    regex = r"^https://github\.com/mmlabs-online/deployment/pull/[1-9][0-9]*$"
    assert regex in run
    assert run.index(regex) < run.index('echo "url=$pr"')


class _Env:
    def __init__(self, tmp_path: Path) -> None:
        self.tmp = tmp_path
        self.bin = tmp_path / "bin"
        self.bin.mkdir()
        self.calls = tmp_path / "curl-calls.txt"
        self.header_seen = tmp_path / "curl-header.txt"
        self.mode_seen = tmp_path / "curl-header-mode.txt"
        self.body = tmp_path / "body.json"
        stub = self.bin / "curl"
        stub.write_text(
            "#!/bin/bash\n"
            'printf "%s\\n" "$@" >> "$STUB_CALLS"\n'
            'for a in "$@"; do\n'
            '  case "$a" in @*) f="${a#@}"; head -c 14 "$f" | grep -q "^Authorization" || continue;'
            ' cp "$f" "$STUB_HEADER"; stat -c %a "$f" > "$STUB_MODE";; esac\n'
            "done\n"
            'printf "%s" "$STUB_CODE"\n'
        )
        stub.chmod(0o755)

    def run(self, step: dict[str, Any], **env: str) -> subprocess.CompletedProcess[str]:
        script = self.tmp / "step.sh"
        script.write_text(step["run"])
        full = {
            "PATH": f"{self.bin}:/usr/bin:/bin",
            "HOME": str(self.tmp),
            "TMPDIR": str(self.tmp),
            "STUB_CALLS": str(self.calls),
            "STUB_HEADER": str(self.header_seen),
            "STUB_MODE": str(self.mode_seen),
            "STUB_CODE": "201",
            "TAG": _TAG,
            "BODY": str(self.body),
            "APP_KEY": "mail-service",
            "RELEASE_LOG_API": "https://api.example.test/api/v1",
            **env,
        }
        return subprocess.run(
            ["/usr/bin/env", "bash", "--noprofile", "--norc", "-eo", "pipefail", str(script)],
            env=full,
            cwd=_ROOT,
            capture_output=True,
            text=True,
            timeout=60,
        )


@pytest.fixture
def sandbox(tmp_path: Path) -> _Env:
    return _Env(tmp_path)


def _assert_no_credential(result: subprocess.CompletedProcess[str], env: _Env) -> None:
    assert _FAKE not in result.stdout + result.stderr
    if env.calls.exists():
        assert _FAKE not in env.calls.read_text()


def test_build_step_notice_without_credential(sandbox: _Env) -> None:
    result = sandbox.run(_BUILD, HAS_CREDENTIAL="false")
    assert result.returncode == 0
    assert "::notice::MMLABS_RELEASE_CREDENTIAL is not set" in result.stdout
    assert not sandbox.body.exists()


def test_build_step_warns_on_body_error(sandbox: _Env) -> None:
    result = sandbox.run(
        _BUILD,
        HAS_CREDENTIAL="true",
        TAG="bad",
        DIGEST="sha256:" + "0" * 64,
        DEPLOYMENT_PR="",
        IMAGE="example/mail-service",
        GITHUB_SHA="a" * 40,
        GITHUB_REPOSITORY="mmlabs-online/mail-service",
    )
    assert result.returncode == 0
    assert "::warning::Release log: could not build the body" in result.stdout
    assert not sandbox.body.exists()


def _send(sandbox: _Env, **env: str) -> subprocess.CompletedProcess[str]:
    return sandbox.run(_SEND, MMLABS_RELEASE_CREDENTIAL=_FAKE, **env)


@pytest.mark.parametrize("code", ["201", "200"])
def test_send_step_recorded(sandbox: _Env, code: str) -> None:
    sandbox.body.write_text("{}")
    result = _send(sandbox, STUB_CODE=code)
    assert result.returncode == 0
    assert f"Release log: mail-service {_TAG} recorded (HTTP {code})." in result.stdout
    assert stat.S_IMODE(int(sandbox.mode_seen.read_text().strip(), 8)) == 0o600
    assert sandbox.header_seen.read_text() == f"Authorization: Bearer {_FAKE}\n"
    args = sandbox.calls.read_text().splitlines()
    assert (
        args[-1] == f"https://api.example.test/api/v1/apps/mail-service/releases/production/{_TAG}"
    )
    assert f"@{sandbox.body}" in args
    assert "--proto" in args and "=https" in args
    _assert_no_credential(result, sandbox)
    assert not sandbox.body.exists()
    leftovers = [p for p in sandbox.tmp.iterdir() if p.name.startswith("tmp.")]
    assert leftovers == []


@pytest.mark.parametrize("code", ["401", "500", "000", ""])
def test_send_step_warns_on_non_2xx(sandbox: _Env, code: str) -> None:
    sandbox.body.write_text("{}")
    result = _send(sandbox, STUB_CODE=code)
    assert result.returncode == 0
    expected = (
        f"::warning::Release log write for mail-service {_TAG} failed (HTTP {code or 'none'})"
    )
    assert expected in result.stdout
    _assert_no_credential(result, sandbox)


@pytest.mark.skipif(shutil.which("curl") is None, reason="curl not installed")
def test_send_step_closed_port(sandbox: _Env) -> None:
    sandbox.body.write_text("{}")
    (sandbox.bin / "curl").unlink()
    real = shutil.which("curl")
    assert real is not None
    (sandbox.bin / "curl").symlink_to(real)
    started = time.monotonic()
    result = _send(
        sandbox,
        RELEASE_LOG_API="https://127.0.0.1:9/api/v1",
        CURL_CA_BUNDLE=os.environ.get("CURL_CA_BUNDLE", ""),
    )
    assert time.monotonic() - started < 20
    assert result.returncode == 0
    assert "::warning::Release log write for mail-service" in result.stdout
    assert "failed (HTTP 000)" in result.stdout
    _assert_no_credential(result, sandbox)


def test_send_step_invalid_tag(sandbox: _Env) -> None:
    sandbox.body.write_text("{}")
    result = _send(sandbox, TAG="v1.2.3/../x")
    assert result.returncode == 0
    assert "::warning::Release log: invalid release tag" in result.stdout
    assert not sandbox.calls.exists()
    _assert_no_credential(result, sandbox)


def test_send_step_skips_silently(sandbox: _Env) -> None:
    sandbox.body.write_text("{}")
    no_credential = sandbox.run(_SEND, MMLABS_RELEASE_CREDENTIAL="")
    sandbox.body.unlink()
    no_body = _send(sandbox)
    sandbox.body.write_text("")
    empty_body = _send(sandbox)
    for result in (no_credential, no_body, empty_body):
        assert result.returncode == 0
        assert result.stdout == ""
    assert not sandbox.calls.exists()
