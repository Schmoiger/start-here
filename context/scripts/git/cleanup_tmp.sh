#!/usr/bin/env bash
set -euo pipefail

# Delete branch-scoped ephemeral scratch files in .tmp/{branch}/ after PR creation.
BRANCH="${1:-$(git branch --show-current 2>/dev/null || true)}"
if [ -z "$BRANCH" ]; then
    echo "No active branch found; skipping .tmp cleanup."
    exit 0
fi

TARGET=".tmp/$BRANCH"
if [ -d "$TARGET" ]; then
    rm -rf "$TARGET"
    echo "✅ Removed $TARGET"
else
    echo "No scratch directory at $TARGET"
fi
