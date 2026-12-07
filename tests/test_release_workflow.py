"""Structure and behaviour of the release-log job in `.github/workflows/release.yml` (MAIL-014).

The two steps are run with GitHub's default shell flags and a stub `curl`: no network, fake
credential only. The credential must never reach curl's argument list or any output (R1).
"""

import itertools
import json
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
_BUILD_JOB: dict[str, Any] = _JOBS["release-log"]
_SEND_JOB: dict[str, Any] = _JOBS["release-log-send"]
_FAKE = "fake-credential-SENTINEL"
_TAG = "v1.2.3"
_CURL = "/usr/bin/curl"


def _step(job: dict[str, Any], name: str) -> dict[str, Any]:
    found = [s for s in job["steps"] if s.get("name") == name]
    assert len(found) == 1, name
    step: dict[str, Any] = found[0]
    return step


_BUILD = _step(_BUILD_JOB, "build the release log body")
_SEND = _step(_SEND_JOB, "send the release log write (warning only)")


def test_release_log_build_job_wiring() -> None:
    job = _BUILD_JOB
    assert job["needs"] == ["prepare", "image", "deploy-pr"]
    assert job["if"] == "success()"
    assert job["continue-on-error"] is True
    assert job["timeout-minutes"] <= 10
    assert job["permissions"] == {"contents": "read", "pull-requests": "read"}
    assert "environment" not in job
    assert job["outputs"] == {
        "body": "${{ steps.build.outputs.body }}",
    }
    assert _BUILD["id"] == "build"

    checkout = job["steps"][0]
    assert checkout["uses"] == _JOBS["prepare"]["steps"][0]["uses"]
    assert "@3d3c42e5aac5ba805825da76410c181273ba90b1" in checkout["uses"]
    assert checkout["with"] == {"fetch-depth": 0, "persist-credentials": False}

    env = _BUILD["env"]
    assert env["GH_TOKEN"] == "${{ github.token }}"
    assert env["TAG"] == "${{ needs.prepare.outputs.tag }}"
    assert env["DIGEST"] == "${{ needs.image.outputs.digest }}"
    assert env["DEPLOYMENT_PR"] == "${{ needs.deploy-pr.outputs.url }}"
    # No credential anywhere in the build job: not in env, not in any run, not in any key.
    assert "MMLABS_RELEASE_CREDENTIAL" not in yaml.safe_dump(job)
    assert "secrets." not in yaml.safe_dump(job)

    run = _BUILD["run"]
    assert '--image "$IMAGE@$DIGEST"' in run
    assert run.count("--image") == 1
    assert '--deployment-pr "$DEPLOYMENT_PR"' in run
    assert '--out "$BODY"' in run
    assert "curl" not in run
    for banned in (" -L", " -v", "--trace", "set -x", "add-mask"):
        assert banned not in run

    secrets_step = _step(_JOBS["prepare"], "secrets present")
    assert "MMLABS_RELEASE_CREDENTIAL" not in yaml.safe_dump(secrets_step)


def test_both_release_log_jobs_run_on_throwaway_runners() -> None:
    # Send is isolated from build only because each hosted-runner job gets a fresh VM.
    assert _BUILD_JOB["runs-on"] == "ubuntu-latest"
    assert _SEND_JOB["runs-on"] == "ubuntu-latest"


def test_release_log_send_job_wiring() -> None:
    job = _SEND_JOB
    assert job["needs"] == ["prepare", "release-log"]
    assert job["if"] == "success()"
    assert job["environment"] == "release"
    assert job["continue-on-error"] is True
    assert job["timeout-minutes"] <= 5
    assert job["permissions"] == {}
    # No checkout, no repo code, no other step: one step that runs only the inline script.
    assert len(job["steps"]) == 1
    assert all("uses" not in step for step in job["steps"])
    assert "checkout" not in yaml.safe_dump(job)
    assert ".github/scripts" not in yaml.safe_dump(job)
    assert "python" not in _SEND["run"]

    env = _SEND["env"]
    assert env["MMLABS_RELEASE_CREDENTIAL"] == "${{ secrets.MMLABS_RELEASE_CREDENTIAL }}"
    assert env["APP_KEY"] == "mail-service"
    assert env["TAG"] == "${{ needs.prepare.outputs.tag }}"
    assert env["BODY_JSON"] == "${{ needs.release-log.outputs.body }}"
    assert "GH_TOKEN" not in env
    assert "GITHUB_TOKEN" not in yaml.safe_dump(job)
    assert "${{ secrets." not in _SEND["run"]


def test_send_step_curl_hardening() -> None:
    run = _SEND["run"]
    # Absolute binaries; -q first so a planted ~/.curlrc is never read.
    assert f"{_CURL} -q -sS " in run
    assert run.count("curl") == run.count(_CURL) == 1
    assert "/usr/bin/mktemp" in run
    call = run[run.index(_CURL) :]
    assert call.split()[1] == "-q"
    for needed in (
        "--proto '=https'",
        "-o /dev/null",
        "-w '%{http_code}'",
        "--data-binary @",
        "--retry 3",
        "--max-time 15",
        "-H @",
    ):
        assert needed in call
    assert "--data @" not in run
    for banned in (
        " -L",
        " -v",
        "--trace",
        "set -x",
        "add-mask",
        "--location",
        " -k",
        "--insecure",
    ):
        assert banned not in run
    assert "umask 077" in run
    assert "trap " in run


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
        self.body_seen = tmp_path / "curl-body.txt"
        self.body_mode_seen = tmp_path / "curl-body-mode.txt"
        self.output = tmp_path / "github-output.txt"
        self.output.write_text("")
        self.stub = self.bin / "stubcurl"
        self.stub.write_text(
            "#!/bin/bash\n"
            'printf "%s\\n" "$@" >> "$STUB_CALLS"\n'
            'for a in "$@"; do\n'
            '  case "$a" in @*) f="${a#@}"; if head -c 14 "$f" | grep -q "^Authorization"; then'
            ' cp "$f" "$STUB_HEADER"; stat -c %a "$f" > "$STUB_MODE";'
            ' else cp "$f" "$STUB_BODY"; stat -c %a "$f" > "$STUB_BODY_MODE"; fi;; esac\n'
            "done\n"
            'printf "%s" "$STUB_CODE"\n'
        )
        self.stub.chmod(0o755)

    def run(
        self, step: dict[str, Any], real_curl: bool = False, **env: str
    ) -> subprocess.CompletedProcess[str]:
        script = self.tmp / "step.sh"
        text: str = step["run"]
        if not real_curl:
            text = text.replace(_CURL, str(self.stub))
        script.write_text(text)
        full = {
            "PATH": f"{self.bin}:/usr/bin:/bin",
            "HOME": str(self.tmp),
            "TMPDIR": str(self.tmp),
            "STUB_CALLS": str(self.calls),
            "STUB_HEADER": str(self.header_seen),
            "STUB_MODE": str(self.mode_seen),
            "STUB_BODY": str(self.body_seen),
            "STUB_BODY_MODE": str(self.body_mode_seen),
            "STUB_CODE": "201",
            "GITHUB_OUTPUT": str(self.output),
            "TAG": _TAG,
            "BODY": str(self.tmp / "body.json"),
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

    def stub_gh(self) -> None:
        gh = self.bin / "gh"
        gh.write_text(
            "#!/bin/sh\n"
            "n=${2##*/}\n"
            'printf \'{"html_url":"https://github.com/mmlabs-online/mail-service/pull/%s",'
            '"title":"MAIL-001: a change","merged_at":"2026-12-01T00:00:00Z",'
            '"labels":[{"name":"risk:low"}]}\' "$n"\n'
        )
        gh.chmod(0o755)

    def output_value(self, key: str) -> str | None:
        for line in self.output.read_text().splitlines():
            if line.startswith(key + "="):
                return line[len(key) + 1 :]
        return None


@pytest.fixture
def sandbox(tmp_path: Path) -> _Env:
    return _Env(tmp_path)


def _assert_no_credential(result: subprocess.CompletedProcess[str], env: _Env) -> None:
    assert _FAKE not in result.stdout + result.stderr
    if env.calls.exists():
        assert _FAKE not in env.calls.read_text()


_BUILD_ENV = {
    "TAG": _TAG,
    "DIGEST": "sha256:" + "0" * 64,
    "DEPLOYMENT_PR": "https://github.com/mmlabs-online/deployment/pull/7",
    "IMAGE": "example/mail-service",
    "GITHUB_REPOSITORY": "mmlabs-online/mail-service",
}


def _head() -> str:
    return subprocess.run(
        ["/usr/bin/git", "rev-parse", "HEAD"], cwd=_ROOT, capture_output=True, text=True, check=True
    ).stdout.strip()


def test_build_step_warns_on_body_error(sandbox: _Env) -> None:
    result = sandbox.run(_BUILD, **{**_BUILD_ENV, "TAG": "bad", "GITHUB_SHA": "a" * 40})
    assert result.returncode == 0
    assert "::warning::Release log: could not build the body" in result.stdout
    assert not (sandbox.tmp / "body.json").exists()
    assert sandbox.output_value("body") is None


def test_build_step_warns_without_deployment_pr(sandbox: _Env) -> None:
    sandbox.stub_gh()
    result = sandbox.run(_BUILD, **{**_BUILD_ENV, "DEPLOYMENT_PR": "", "GITHUB_SHA": _head()})
    assert result.returncode == 0
    assert "::warning::Release log: no deployment PR URL" in result.stdout
    body = json.loads(sandbox.output_value("body") or "")
    assert "deployment_pr" not in body


def test_build_step_warns_on_oversized_body(sandbox: _Env) -> None:
    # Swap the body generator for one that writes a valid JSON body over the 100000-character cap.
    big = 'import json, sys; json.dump({"a": "x" * 100000}, open(sys.argv[-1], "w"))'
    marker = "python3 -I .github/scripts/release_log.py"
    assert marker in _BUILD["run"]
    step = {"run": _BUILD["run"].replace(marker, f"python3 -I -c '{big}'")}
    result = sandbox.run(step, **{**_BUILD_ENV, "GITHUB_SHA": _head()})
    assert result.returncode == 0, result.stdout + result.stderr
    assert "::warning::Release log: the body is not valid JSON or is too large" in result.stdout
    assert sandbox.output_value("body") is None
    assert not (sandbox.tmp / "body.json").exists()


def test_build_then_send(sandbox: _Env) -> None:
    sandbox.stub_gh()
    body_path = sandbox.tmp / "body.json"
    built = sandbox.run(_BUILD, **_BUILD_ENV, GITHUB_SHA=_head())
    assert built.returncode == 0, built.stdout + built.stderr
    assert not body_path.exists()  # removed once it is a job output
    line = sandbox.output_value("body")
    assert line is not None and "\n" not in line
    body = json.loads(line)
    assert body["deployment_pr"] == _BUILD_ENV["DEPLOYMENT_PR"]
    assert body["images"] == [{"name": "example/mail-service", "digest": "sha256:" + "0" * 64}]
    assert body["git_sha"] == _head()

    result = sandbox.run(_SEND, MMLABS_RELEASE_CREDENTIAL=_FAKE, BODY_JSON=line)
    assert result.returncode == 0, result.stdout + result.stderr
    assert f"Release log: mail-service {_TAG} recorded (HTTP 201)." in result.stdout
    assert json.loads(sandbox.body_seen.read_text()) == body
    assert stat.S_IMODE(int(sandbox.body_mode_seen.read_text().strip(), 8)) == 0o600
    _assert_no_credential(result, sandbox)


def test_build_body_is_0600_while_on_disk(sandbox: _Env) -> None:
    sandbox.stub_gh()
    script = sandbox.tmp / "build.sh"
    # Observe the file at the moment the build step is about to delete it.
    text = _BUILD["run"].replace(
        'rm -f -- "$BODY"\necho "body=$line"',
        'stat -c %a "$BODY" > "$TMPDIR/mode"; rm -f -- "$BODY"\necho "body=$line"',
    )
    assert "stat -c" in text
    script.write_text(text)
    result = subprocess.run(
        ["/usr/bin/env", "bash", "--noprofile", "--norc", "-eo", "pipefail", str(script)],
        env={
            "PATH": f"{sandbox.bin}:/usr/bin:/bin",
            "HOME": str(sandbox.tmp),
            "TMPDIR": str(sandbox.tmp),
            "GITHUB_OUTPUT": str(sandbox.output),
            "BODY": str(sandbox.tmp / "body.json"),
            **_BUILD_ENV,
            "GITHUB_SHA": _head(),
        },
        cwd=_ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert (sandbox.tmp / "mode").read_text().strip() == "600"


def _send(sandbox: _Env, **env: str) -> subprocess.CompletedProcess[str]:
    env.setdefault("BODY_JSON", "{}")
    return sandbox.run(_SEND, MMLABS_RELEASE_CREDENTIAL=_FAKE, **env)


@pytest.mark.parametrize("code", ["201", "200"])
def test_send_step_recorded(sandbox: _Env, code: str) -> None:
    result = _send(sandbox, STUB_CODE=code, BODY_JSON='{"a":1}')
    assert result.returncode == 0
    assert f"Release log: mail-service {_TAG} recorded (HTTP {code})." in result.stdout
    assert stat.S_IMODE(int(sandbox.mode_seen.read_text().strip(), 8)) == 0o600
    assert stat.S_IMODE(int(sandbox.body_mode_seen.read_text().strip(), 8)) == 0o600
    assert sandbox.header_seen.read_text() == f"Authorization: Bearer {_FAKE}\n"
    assert sandbox.body_seen.read_text() == '{"a":1}'
    args = sandbox.calls.read_text().splitlines()
    assert args[0] == "-q"
    assert (
        args[-1] == f"https://api.example.test/api/v1/apps/mail-service/releases/production/{_TAG}"
    )
    assert "--data-binary" in args
    assert "--proto" in args and "=https" in args
    assert ("-o", "/dev/null") in list(itertools.pairwise(args))
    assert "%{http_code}" in args
    _assert_no_credential(result, sandbox)
    leftovers = [p for p in sandbox.tmp.iterdir() if p.name.startswith("tmp.")]
    assert leftovers == []


@pytest.mark.parametrize("code", ["401", "500", "000", ""])
def test_send_step_warns_on_non_2xx(sandbox: _Env, code: str) -> None:
    result = _send(sandbox, STUB_CODE=code)
    assert result.returncode == 0
    expected = (
        f"::warning::Release log write for mail-service {_TAG} failed (HTTP {code or 'none'})"
    )
    assert expected in result.stdout
    _assert_no_credential(result, sandbox)


@pytest.mark.skipif(not Path(_CURL).exists(), reason="curl not installed")
def test_send_step_closed_port(sandbox: _Env) -> None:
    started = time.monotonic()
    result = _send(sandbox, real_curl=True, RELEASE_LOG_API="https://127.0.0.1:9/api/v1")
    assert time.monotonic() - started < 20
    assert result.returncode == 0
    assert "::warning::Release log write for mail-service" in result.stdout
    assert "failed (HTTP 000)" in result.stdout
    _assert_no_credential(result, sandbox)


@pytest.mark.skipif(not Path(_CURL).exists(), reason="curl not installed")
def test_planted_curlrc_and_path_do_not_apply(sandbox: _Env) -> None:
    # What a poisoned earlier step could leave behind: ~/.curlrc and a fake curl first on PATH.
    trace = sandbox.tmp / "curlrc-trace.txt"
    (sandbox.tmp / ".curlrc").write_text(f'trace-ascii = "{trace}"\ninsecure\n')
    (sandbox.bin / "curl").write_text(f'#!/bin/sh\necho planted >> "{sandbox.calls}"\n')
    (sandbox.bin / "curl").chmod(0o755)  # sandbox.bin is first on PATH
    result = _send(sandbox, real_curl=True, RELEASE_LOG_API="https://127.0.0.1:9/api/v1")
    assert result.returncode == 0
    assert not trace.exists()  # -q: the rc file was never read
    assert not sandbox.calls.exists()  # PATH is not consulted for curl
    _assert_no_credential(result, sandbox)
    # The structure that guarantees it (see test_send_step_curl_hardening).
    assert _SEND["run"].count(f"{_CURL} -q ") == 1
    # Control: without -q the same rc file is applied (so the probe above is meaningful).
    unguarded = sandbox.tmp / "unguarded.sh"
    unguarded.write_text(f"{_CURL} -sS -o /dev/null -m 5 https://127.0.0.1:9/ || true\n")
    subprocess.run(
        ["/usr/bin/bash", str(unguarded)],
        env={"HOME": str(sandbox.tmp), "PATH": "/usr/bin:/bin"},
        check=True,
        capture_output=True,
        timeout=30,
    )
    assert trace.exists()


def test_send_step_invalid_tag(sandbox: _Env) -> None:
    result = _send(sandbox, TAG="v1.2.3/../x")
    assert result.returncode == 0
    assert "::warning::Release log: invalid release tag" in result.stdout
    assert not sandbox.calls.exists()
    _assert_no_credential(result, sandbox)


@pytest.mark.parametrize("bad", ["abc\ndef", "abc\r\nX-Evil: 1", "abc def", "abc\tdef"])
def test_send_step_rejects_credential_with_control_characters(sandbox: _Env, bad: str) -> None:
    result = sandbox.run(_SEND, MMLABS_RELEASE_CREDENTIAL=bad, BODY_JSON="{}")
    assert result.returncode == 0
    assert "::warning::Release log: the credential contains" in result.stdout
    assert "abc" not in result.stdout + result.stderr
    assert not sandbox.calls.exists()


def test_send_step_notice_and_warning_paths(sandbox: _Env) -> None:
    no_credential = sandbox.run(_SEND, MMLABS_RELEASE_CREDENTIAL="", BODY_JSON="{}")
    assert no_credential.returncode == 0
    assert "::notice::MMLABS_RELEASE_CREDENTIAL is not set" in no_credential.stdout
    no_body = _send(sandbox, BODY_JSON="")
    assert no_body.returncode == 0
    assert "::warning::Release log: no body from the build job" in no_body.stdout
    assert not sandbox.calls.exists()
