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


def test_set_env_value_without_trailing_newline(tmp_path):
    (tmp_path / ".env").write_text("A=1")
    bash("set_env_value B 2", tmp_path, env_file="A=1")
    assert (tmp_path / ".env").read_text() == "A=1\nB=2\n"


def test_set_env_value_special_characters(tmp_path):
    result = bash("set_env_value K 'x|y&z\\w'; set_env_value K 'x|y&z\\w'; lab_env K", tmp_path, env_file="K=old\n")
    assert result.stdout.strip() == "x|y&z\\w"


def test_lab_env_strips_quotes_and_crlf(tmp_path):
    env = 'A="hello world"\nB=\'single\'\nC=plain\r\nD="x\r\n'
    assert bash("lab_env A", tmp_path, env_file=env).stdout.strip() == "hello world"
    assert bash("lab_env B", tmp_path, env_file=env).stdout.strip() == "single"
    assert bash("lab_env C", tmp_path, env_file=env).stdout == "plain\n"


def test_lab_env_missing_key_is_empty_and_ok(tmp_path):
    result = bash("set -e; lab_env NOPE; echo done", tmp_path, env_file="A=1\n")
    assert result.stdout.strip() == "done" and result.returncode == 0


def test_compose_cpu_mode_files(tmp_path):
    out = bash("compose ps", tmp_path, {"docker": 'echo "$@"'}, env_file="LAB_MODE=cpu\n").stdout
    assert "compose.cpu.yml" in out and "compose.dev.yml" not in out


def test_compose_unknown_mode_dies(tmp_path):
    result = bash("compose ps", tmp_path, {"docker": 'echo "$@"'}, env_file="LAB_MODE=bogus\n")
    assert result.returncode == 1 and "Unknown LAB_MODE" in result.stderr


def test_wait_for_succeeds_after_retries(tmp_path):
    script = f'WAIT_TRIES=5 WAIT_SLEEP=0 wait_for svc bash -c \'n=$(cat {tmp_path}/n 2>/dev/null || echo 0); echo $((n+1)) > {tmp_path}/n; [ $n -ge 2 ]\'; echo ok'
    result = bash(script, tmp_path)
    assert result.returncode == 0 and "ok" in result.stdout


def test_wait_for_times_out(tmp_path):
    result = bash("WAIT_TRIES=2 WAIT_SLEEP=0 wait_for svc false; echo reached", tmp_path)
    assert result.returncode == 1
    assert "svc did not become ready - check: docker compose logs svc" in result.stderr
    assert "reached" not in result.stdout


def test_lab_runs_provisioner_as_owner_of_state_dir(tmp_path):
    state = tmp_path / "state"
    state.mkdir()
    st = state.stat()
    # Stub docker: print its arguments (compose() ends up calling docker).
    result = bash('lab check', tmp_path, stubs={"docker": 'echo "$@"'}, env_file="LAB_MODE=dev\n")
    assert f"--user {st.st_uid}:{st.st_gid}" in result.stdout
