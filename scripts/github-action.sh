#!/usr/bin/env bash
# Entry point of the composite GitHub Action (action.yml).
# Runs the CLI straight from the action's checkout: headcount needs only the Python
# standard library, so nothing is installed. Inputs arrive as HEADCOUNT_* variables.
set -euo pipefail

if [ "${RUNNER_OS:-}" = "Windows" ]; then
  # On Windows, python3 can be a Microsoft Store stub; python is the real interpreter.
  python_bin="$(command -v python || command -v python3 || true)"
  path_separator=";"
else
  python_bin="$(command -v python3 || command -v python || true)"
  path_separator=":"
fi
if [ -z "$python_bin" ]; then
  echo "::error title=headcount::No Python found on this runner. Add actions/setup-python before this step."
  exit 2
fi

export PYTHONPATH="${GITHUB_ACTION_PATH}/src${PYTHONPATH:+${path_separator}${PYTHONPATH}}"
# Print test ids as UTF-8 on every runner; on Windows, Python would otherwise use the ANSI code page.
export PYTHONUTF8=1

if [ -z "${HEADCOUNT_REPORTS:-}" ]; then
  echo "::error title=headcount::The reports input is empty. Point it at your JUnit XML reports."
  exit 2
fi

command="${HEADCOUNT_COMMAND:-check}"
args=("$command" "$HEADCOUNT_REPORTS" --inventory "${HEADCOUNT_INVENTORY:-test-inventory.txt}")

case "$command" in
  check)
    if [ -n "${HEADCOUNT_ALLOWLIST:-}" ]; then
      args+=(--allowlist "$HEADCOUNT_ALLOWLIST")
    fi
    if [ "${HEADCOUNT_SUMMARY:-true}" = "true" ] && [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then
      args+=(--summary "$GITHUB_STEP_SUMMARY")
    fi
    if [ -n "${GITHUB_OUTPUT:-}" ]; then
      args+=(--github-output "$GITHUB_OUTPUT")
    fi
    args+=(--annotations)
    ;;
  update)
    ;;
  *)
    echo "::error title=headcount::Unknown command '$command'. Use check or update."
    exit 2
    ;;
esac

exec "$python_bin" -m headcount "${args[@]}"
