"""The composite action's script, run the way the runner runs it."""

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from .conftest import FIXTURES

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "github-action.sh"
SUREFIRE = FIXTURES / "surefire-junit5"

pytestmark = pytest.mark.skipif(
    shutil.which("bash") is None or sys.platform == "win32", reason="needs bash with POSIX paths"
)


def run_action(tmp_path: Path, **inputs: str) -> subprocess.CompletedProcess:
    summary = tmp_path / "summary.md"
    outputs = tmp_path / "outputs.txt"
    python_dir = str(Path(sys.executable).parent)
    env = {
        "PATH": python_dir + os.pathsep + os.environ.get("PATH", ""),
        "GITHUB_ACTION_PATH": str(ROOT),
        "GITHUB_STEP_SUMMARY": str(summary),
        "GITHUB_OUTPUT": str(outputs),
        "RUNNER_OS": "Linux",
    }
    env.update({f"HEADCOUNT_{key.upper()}": value for key, value in inputs.items()})
    return subprocess.run(["bash", str(SCRIPT)], cwd=tmp_path, env=env, capture_output=True, encoding="utf-8")


def test_update_then_check(tmp_path):
    inventory = str(tmp_path / "test-inventory.txt")
    made = run_action(tmp_path, reports=str(SUREFIRE), inventory=inventory, command="update")
    assert made.returncode == 0, made.stderr
    checked = run_action(tmp_path, reports=f"{SUREFIRE}\n", inventory=inventory)
    assert checked.returncode == 0, checked.stderr
    assert (tmp_path / "summary.md").read_text(encoding="utf-8").startswith("### headcount: all 12 recorded tests ran")
    assert (tmp_path / "outputs.txt").read_text(encoding="utf-8") == "losses=0\nnew-tests=0\nstale=false\n"


def test_a_loss_fails_the_step_and_annotates(tmp_path):
    inventory = tmp_path / "test-inventory.txt"
    assert run_action(tmp_path, reports=str(SUREFIRE), inventory=str(inventory), command="update").returncode == 0
    inventory.write_text(inventory.read_text(encoding="utf-8") + "gone.Test#vanished\tpass 1\n", encoding="utf-8")
    allowlist = tmp_path / "allow.txt"
    allowlist.write_text("unused.Test#*\n", encoding="utf-8")
    result = run_action(tmp_path, reports=str(SUREFIRE), inventory=str(inventory), allowlist=str(allowlist), summary="false")
    assert result.returncode == 1
    assert "::error title=headcount::Did not run: gone.Test#vanished" in result.stdout
    assert "::warning title=headcount::Allowlist line 1 matches no test: unused.Test#*" in result.stdout
    assert not (tmp_path / "summary.md").exists()


def test_unknown_command_is_refused(tmp_path):
    result = run_action(tmp_path, reports=str(SUREFIRE), command="publish")
    assert result.returncode == 2
    assert "Unknown command 'publish'" in result.stdout


def test_empty_reports_input_is_refused(tmp_path):
    result = run_action(tmp_path, reports="")
    assert result.returncode == 2
    assert "reports input is empty" in result.stdout


def test_every_input_reaches_the_script():
    action = (ROOT / "action.yml").read_text(encoding="utf-8")
    script = SCRIPT.read_text(encoding="utf-8")
    inputs = re.findall(r"^  ([a-z-]+):\n    description:", action.split("outputs:")[0], flags=re.MULTILINE)
    assert inputs == ["reports", "inventory", "allowlist", "command", "summary"]
    for name in inputs:
        variable = f"HEADCOUNT_{name.upper()}"
        assert f"{variable}: ${{{{ inputs.{name} }}}}" in action
        assert variable in script
