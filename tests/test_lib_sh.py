"""Tests for scripts/lib.sh: run bash functions with stubbed commands on PATH."""
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def bash(script: str, tmp_path: Path, stubs: dict[str, str] | None = None, env_file: str = "") -> subprocess.CompletedProcess:
    bindir = tmp_path / "bin"
    bindir.mkdir(exist_ok=True)
    for name, body in (stubs or {}).items():
        stub = bindir / name
        stub.write_text(f"#!/usr/bin/env bash\n{body}\n")
        stub.chmod(0o755)
    (tmp_path / ".env").write_text(env_file)
    env = dict(os.environ, PATH=f"{bindir}:{os.environ['PATH']}", LAB_ROOT=str(tmp_path), NO_COLOR="1")
    return subprocess.run(["bash", "-c", f"source {ROOT}/scripts/lib.sh; {script}"],
                          capture_output=True, text=True, env=env)


def test_report_counts_and_exit_code(tmp_path):
    result = bash('pass "a"; warn "b" "hint"; fail "c" "why"; report_summary', tmp_path)
    assert result.returncode == 1
    assert "PASS  a" in result.stdout and "WARN  b" in result.stdout and "FAIL  c" in result.stdout
    assert "1 failed, 1 warnings, 1 passed" in result.stdout


def test_report_summary_zero_when_no_failures(tmp_path):
    assert bash('pass "a"; report_summary', tmp_path).returncode == 0


def test_lab_env_reads_value(tmp_path):
    result = bash("lab_env LAB_HOST", tmp_path, env_file="LAB_HOST=10.0.0.5\nOTHER=x\n")
    assert result.stdout.strip() == "10.0.0.5"


def test_set_env_value_replaces_and_appends(tmp_path):
    bash("set_env_value LAB_HOST 10.0.0.9; set_env_value NEW_KEY abc", tmp_path, env_file="LAB_HOST=1.1.1.1\n")
    content = (tmp_path / ".env").read_text()
    assert "LAB_HOST=10.0.0.9" in content and "1.1.1.1" not in content
    assert "NEW_KEY=abc" in content


def test_candidate_ips_skips_docker_and_loopback(tmp_path):
    ip_output = "\n".join([
        "1: lo    inet 127.0.0.1/8 scope host lo",
        "2: enp3s0    inet 10.20.30.40/24 brd 10.20.30.255 scope global dynamic enp3s0",
        "3: wlp4s0    inet 192.168.50.10/24 brd 192.168.50.255 scope global wlp4s0",
        "4: docker0    inet 172.17.0.1/16 scope global docker0",
        "5: br-1a2b3c    inet 172.18.0.1/16 scope global br-1a2b3c",
    ])
    result = bash("candidate_ips", tmp_path, stubs={"ip": f"cat <<'EOF'\n{ip_output}\nEOF"})
    assert result.stdout.split() == ["enp3s0", "10.20.30.40", "wlp4s0", "192.168.50.10"]


def test_compose_adds_override_files_per_mode(tmp_path):
    stubs = {"docker": 'echo "$@"'}
    gpu = bash("compose ps", tmp_path, stubs, env_file="LAB_MODE=gpu\n").stdout
    dev = bash("compose ps", tmp_path, stubs, env_file="LAB_MODE=dev\n").stdout
    assert "compose.cpu.yml" not in gpu
    assert "compose.cpu.yml" in dev and "compose.dev.yml" in dev


def test_require_env_fails_without_env_file(tmp_path):
    result = bash('rm -f "$LAB_ROOT/.env"; require_env; echo reached', tmp_path)
    assert result.returncode == 1
    assert "No .env - run ./setup.sh first" in result.stderr
    assert "reached" not in result.stdout


def test_require_env_passes_with_env_file(tmp_path):
    result = bash("require_env; echo reached", tmp_path, env_file="LAB_HOST=x\n")
    assert result.returncode == 0 and "reached" in result.stdout
