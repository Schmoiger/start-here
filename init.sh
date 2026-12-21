#!/usr/bin/env bash
# Thin bootstrap shim — delegates all logic to context/scripts/setup/init_repo.py.
set -euo pipefail

export PATH="$PATH:/opt/homebrew/bin:/usr/local/bin"

if ! command -v uv >/dev/null 2>&1; then
  echo "Error: 'uv' is required but not installed. Install via: brew install uv (or curl -LsSf https://astral.sh/uv/install.sh | sh)" >&2
  exit 1
fi

require_git_subrepo() {
  if ! command -v git-subrepo >/dev/null 2>&1 && ! git subrepo --version >/dev/null 2>&1; then
    echo "Error: 'git-subrepo' is required. Install via: brew install git-subrepo" >&2
    exit 1
  fi
}

if [[ ! -d "context" ]]; then
  require_git_subrepo
  git subrepo clone https://github.com/Schmoiger/agents-framework.git context -b main -m $'chore(subrepo): clone context\n\nClone upstream context subrepo.'
elif [[ ! -f "context/scripts/setup/init_repo.py" ]]; then
  echo "context/scripts/setup/init_repo.py not found in existing context/." >&2
  if [[ ! -f "context/.gitrepo" ]]; then
    echo "Error: context/ has no .gitrepo; cannot pull automatically." >&2
    exit 1
  fi
  reply=""
  read -r -p "Pull latest context/ subrepo now? [y/N] " reply || true
  if [[ "$reply" =~ ^[Yy]$ ]]; then
    require_git_subrepo
    if [[ -n "$(git status --porcelain)" ]]; then
      echo "Error: Working tree has uncommitted changes. Commit or stash (e.g. init.sh) before pulling context/." >&2
      exit 1
    fi
    git subrepo pull context -m $'chore(subrepo): pull context\n\nPull latest upstream context subrepo.'
  else
    echo "Skipped pulling context/. Run 'git subrepo pull context' when ready, then re-run ./init.sh." >&2
    exit 1
  fi
fi

exec uv run python context/scripts/setup/init_repo.py "$@"
