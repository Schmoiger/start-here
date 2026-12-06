#!/usr/bin/env bash
set -euo pipefail

# Archive completed branch build artefacts to artefacts/build/archive/ before PR creation.
# Emits [WARN] and exits 0 if expected artefacts are missing so @orchestrator can spot
# subagent non-compliance without failing the pipeline.
# Leaves append-only JSONL logs (metrics/, interruptions/) untouched.

BRANCH="${1:-$(git branch --show-current 2>/dev/null || true)}"
if [ -z "$BRANCH" ]; then
    echo "[WARN] No active branch found; skipping build artefact archiving."
    # 4. subtask-plan.yaml
SUBTASK_SRC="$BUILD_DIR/subtask-plan.yaml"
if [ -f "$SUBTASK_SRC" ]; then
    archive_file "$SUBTASK_SRC" "$ARCHIVE_DIR/subtask-plan-${DATE_STAMP}-${BRANCH_SLUG}.yaml"
else
    echo "[WARN] Missing expected artefact: $SUBTASK_SRC"
fi

exit 0
fi

BRANCH_SLUG="${BRANCH//\//-}"
DATE_STAMP="$(date -u +%Y-%m-%d)"
TIME_STAMP="$(date -u +%H%M%S)"
BUILD_DIR="artefacts/build"
ARCHIVE_DIR="$BUILD_DIR/archive"

mkdir -p "$ARCHIVE_DIR"

archive_file() {
    local src="$1"
    local dest="$2"
    if [ -e "$dest" ]; then
        local ext="${dest##*.}"
        local stem="${dest%.*}"
        dest="${stem}-${TIME_STAMP}.${ext}"
    fi
    if git ls-files --error-unmatch "$src" >/dev/null 2>&1; then
        git mv "$src" "$dest"
    else
        mv "$src" "$dest"
    fi
    echo "✅ Archived $src -> $dest"
}

# 1. HANDOFF.md
HANDOFF_SRC="$BUILD_DIR/HANDOFF.md"
if [ -f "$HANDOFF_SRC" ]; then
    archive_file "$HANDOFF_SRC" "$ARCHIVE_DIR/handoff-${DATE_STAMP}-${BRANCH_SLUG}.md"
else
    echo "[WARN] Missing expected artefact: $HANDOFF_SRC"
fi

# 2. tasks-{branch-slug}.md
TASKS_SRC="$BUILD_DIR/tasks-${BRANCH_SLUG}.md"
if [ -f "$TASKS_SRC" ]; then
    archive_file "$TASKS_SRC" "$ARCHIVE_DIR/tasks-${BRANCH_SLUG}.md"
else
    echo "[WARN] Missing expected artefact: $TASKS_SRC"
fi

# 3. *-review.md
shopt -s nullglob
REVIEW_FILES=("$BUILD_DIR"/*-review.md)
shopt -u nullglob
if [ "${#REVIEW_FILES[@]}" -eq 0 ]; then
    echo "[WARN] Missing expected artefact: $BUILD_DIR/*-review.md"
else
    for rev in "${REVIEW_FILES[@]}"; do
        base="$(basename "$rev")"
        archive_file "$rev" "$ARCHIVE_DIR/${DATE_STAMP}-${BRANCH_SLUG}-${base}"
    done
fi

# 4. subtask-plan.yaml
SUBTASK_SRC="$BUILD_DIR/subtask-plan.yaml"
if [ -f "$SUBTASK_SRC" ]; then
    archive_file "$SUBTASK_SRC" "$ARCHIVE_DIR/subtask-plan-${DATE_STAMP}-${BRANCH_SLUG}.yaml"
else
    echo "[WARN] Missing expected artefact: $SUBTASK_SRC"
fi

exit 0
