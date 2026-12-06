#!/usr/bin/env bash
# Thin bootstrap shim — delegates all logic to context/scripts/setup/init_repo.py.
set -euo pipefail

export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

if ! command -v uv >/dev/null 2>&1; then
  echo "Error: 'uv' is required but not installed. Install via: brew install uv (or curl -LsSf https://astral.sh/uv/install.sh | sh)" >&2
  exit 1
fi

if [[ ! -d "context" ]]; then
  if ! command -v git-subrepo >/dev/null 2>&1 && ! git subrepo --version >/dev/null 2>&1; then
    echo "Error: 'git-subrepo' is required to clone context/. Install via: brew install git-subrepo" >&2
    exit 1
  fi
  git subrepo clone https://github.com/Schmoiger/agents-framework.git context -b main
fi

exec uv run python context/scripts/setup/init_repo.py "$@"
