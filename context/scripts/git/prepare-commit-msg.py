#!/usr/bin/env python3
"""prepare-commit-msg hook: append token usage to Agent-Session trailer.

Extracts session telemetry across multiple AI runtimes:
- Claude Code (~/.claude/projects/)
- Google Antigravity (~/.gemini/antigravity-ide/conversations/*.db)
- GitHub Copilot Chat (VS Code workspaceStorage/*/chatSessions/*.jsonl)
- OpenAI Codex / API run steps
- Cline (~/.cline/data/sessions/*/

Computes token consumption deltas since the last commit and injects or updates
`tokens=<in>K/<out>K` in the `Agent-Session:` trailer of the commit message.
It also populates `tool=` and `model=` from the detected runtime session so the
trailer is corroborated by telemetry rather than hand-typed.

If telemetry extraction fails or schema drift occurs, an error trailer
`tokens=error(<reason>)` is recorded and a diagnostic warning is logged to stderr.
The hook NEVER exits with non-zero exit code to avoid blocking git commit.
"""

from __future__ import annotations

import glob
import json
import os
import re
import sqlite3
import subprocess
import sys
from dataclasses import dataclass, field
from typing import Any, Optional, Tuple

# =============================================================================
# Data Models & Utilities
# =============================================================================


@dataclass
class ExtractionResult:
    """Result of a runtime telemetry extraction."""

    tokens_in: int = 0
    tokens_out: int = 0
    thinking_tokens: int = 0
    model: Optional[str] = None
    runtime: Optional[str] = None
    error: Optional[str] = None
    watermark_updates: dict[str, Any] = field(default_factory=dict)
    agent_tokens: Optional[dict[str, Tuple[int, int]]] = None
    model_tokens: Optional[dict[str, Tuple[int, int]]] = None
    effort: Optional[str] = None


def format_tokens(count: int) -> str:
    """Format token count with K or M suffix for human readability."""
    if count >= 1_000_000:
        return f"{count / 1_000_000:.2f}M"
    if count >= 1000:
        return f"{count / 1000:.1f}K"
    return str(count)


def short_model(model: Optional[str]) -> Optional[str]:
    """Return a model id without its provider prefix, e.g.
    'deepseek/deepseek-v4-flash-0731' -> 'deepseek-v4-flash-0731'."""
    if not model:
        return None
    return model.rsplit("/", 1)[-1]


def get_git_repo_root() -> Optional[str]:
    """Derive the git repository top-level root path."""
    try:
        root = subprocess.check_output(
            ["git", "rev-parse", "--show-toplevel"], text=True, stderr=subprocess.DEVNULL
        ).strip()
        return root if os.path.isdir(root) else None
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None


def get_watermark_path(repo_root: str, runtime_name: str) -> str:
    """Return the path to the watermark file for a specific runtime."""
    return os.path.join(repo_root, ".git", f".tokens-watermark-{runtime_name}.json")


def read_watermark(watermark_path: str) -> dict[str, Any]:
    """Read stored watermark data."""
    if os.path.exists(watermark_path):
        try:
            with open(watermark_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            pass
    return {}


def write_watermark(watermark_path: str, data: dict[str, Any]) -> None:
    """Persist updated watermark data."""
    try:
        os.makedirs(os.path.dirname(watermark_path), exist_ok=True)
        with open(watermark_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
    except OSError:
        pass


# =============================================================================
# Pure-Python Lightweight Protobuf Decoder (for Antigravity SQLite telemetry)
# =============================================================================


def _decode_varint(data: bytes, offset: int) -> Tuple[int, int]:
    """Decode a variable-length integer from protobuf wire format."""
    res = 0
    shift = 0
    while True:
        if offset >= len(data):
            raise IndexError("Unexpected end of protobuf buffer while decoding varint")
        b = data[offset]
        offset += 1
        res |= (b & 0x7F) << shift
        shift += 7
        if not (b & 0x80):
            break
    return res, offset


def parse_protobuf_fields(data: bytes) -> list[Tuple[int, str, Any]]:
    """Parse protobuf wire format into a list of (field_num, wire_type, value)."""
    offset = 0
    fields = []
    while offset < len(data):
        try:
            key, offset = _decode_varint(data, offset)
        except IndexError:
            break
        field_num = key >> 3
        wire_type = key & 0x07

        if wire_type == 0:  # Varint
            val, offset = _decode_varint(data, offset)
            fields.append((field_num, "varint", val))
        elif wire_type == 1:  # 64-bit
            val = data[offset : offset + 8]
            offset += 8
            fields.append((field_num, "fixed64", val))
        elif wire_type == 2:  # Length-delimited (string, bytes, embedded message)
            length, offset = _decode_varint(data, offset)
            val = data[offset : offset + length]
            offset += length
            fields.append((field_num, "length_delimited", val))
        elif wire_type == 5:  # 32-bit
            val = data[offset : offset + 4]
            offset += 4
            fields.append((field_num, "fixed32", val))
        else:
            # Unsupported wire type or corrupted stream; break early
            break
    return fields


# =============================================================================
# Runtime Extractors
# =============================================================================


class BaseExtractor:
    """Abstract base class for platform-specific telemetry extractors."""

    name: str = "base"

    def is_available(self) -> bool:
        """Return True if the runtime environment or storage exists on disk."""
        raise NotImplementedError

    def find_active_session(self, repo_root: str) -> Optional[Tuple[str, float]]:
        """Return (session_identifier, mtime) if a session exists for repo_root."""
        raise NotImplementedError

    def extract_delta(self, repo_root: str, watermark: dict[str, Any]) -> ExtractionResult:
        """Extract incremental tokens since the last watermark."""
        raise NotImplementedError


_VALID_EFFORTS = frozenset({"none", "low", "medium", "high", "max"})
_EFFORT_SUFFIX_RE = re.compile(r"-(low|medium|high|max)$")


def _normalise_effort(raw: Any) -> Optional[str]:
    """Return a canonical effort level if `raw` is a recognised effort string."""
    if not isinstance(raw, str):
        return None
    cleaned = raw.strip().lower()
    return cleaned if cleaned in _VALID_EFFORTS else None


def _extract_effort_from_model(model: Optional[str]) -> Optional[str]:
    """Extract a trailing `-(low|medium|high|max)` effort suffix from a model id."""
    if not isinstance(model, str):
        return None
    m = _EFFORT_SUFFIX_RE.search(model.strip().lower())
    return m.group(1) if m else None


def _extract_effort_from_transcript(db_path: str, session_id: str) -> Optional[str]:
    """Read the latest effort suffix (e.g. 'medium') from Antigravity's transcript.jsonl."""
    transcript_path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(db_path))),
        "brain",
        session_id,
        ".system_generated",
        "logs",
        "transcript.jsonl",
    )
    if not os.path.isfile(transcript_path):
        return None
    try:
        with open(transcript_path, "r", encoding="utf-8", errors="ignore") as f:
            lines = f.read().splitlines()
    except OSError:
        return None
    for raw in reversed(lines):
        if '"model"' not in raw:
            continue
        try:
            obj = json.loads(raw)
        except json.JSONDecodeError:
            continue
        model_val = obj.get("model")
        effort = _extract_effort_from_model(model_val)
        if effort:
            return effort
    return None


class AntigravityExtractor(BaseExtractor):
    """Extractor for Google Antigravity / Gemini IDE SQLite conversation telemetry."""

    name = "antigravity"

    def __init__(self):
        # Check AGY CLI, IDE, and Desktop app conversation paths
        self.search_dirs = [
            os.path.expanduser("~/.gemini/antigravity-cli/conversations"),
            os.path.expanduser("~/.gemini/antigravity-ide/conversations"),
            os.path.expanduser("~/.gemini/antigravity/conversations"),
        ]

    def is_available(self) -> bool:
        return any(os.path.isdir(d) for d in self.search_dirs)

    def find_active_session(self, repo_root: str) -> Optional[Tuple[str, float]]:
        """Find the newest conversation DB linked to repo_root via trajectory_metadata_blob."""
        matching_dbs: list[Tuple[str, float]] = []
        target_marker = f"file://{repo_root}".encode("utf-8")

        for s_dir in self.search_dirs:
            if not os.path.isdir(s_dir):
                continue
            for db_path in glob.glob(os.path.join(s_dir, "*.db")):
                try:
                    # Capture mtime BEFORE sqlite3.connect(): opening a WAL-mode DB
                    # can create/touch a temporary 0-byte -wal file with mtime=now,
                    # making stale conversations look newer than the active session.
                    wal_path = f"{db_path}-wal"
                    mtime = os.path.getmtime(db_path)
                    if os.path.exists(wal_path) and os.path.getsize(wal_path) > 0:
                        mtime = max(mtime, os.path.getmtime(wal_path))
                    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
                    cur = conn.cursor()
                    cur.execute("SELECT data FROM trajectory_metadata_blob WHERE id = 'main'")
                    row = cur.fetchone()
                    conn.close()
                    if row and row[0] and target_marker in row[0]:
                        matching_dbs.append((db_path, mtime))
                except (sqlite3.Error, OSError):
                    continue

        if not matching_dbs:
            return None
        matching_dbs.sort(key=lambda x: x[1], reverse=True)
        return matching_dbs[0]

    def extract_delta(self, repo_root: str, watermark: dict[str, Any]) -> ExtractionResult:
        active = self.find_active_session(repo_root)
        if not active:
            return ExtractionResult(error="antigravity_session_not_found")

        db_path, _ = active
        session_id = os.path.splitext(os.path.basename(db_path))[0]
        last_idx = watermark.get("last_idx", -1)

        # If we switched conversations, reset the index pointer
        if watermark.get("session_id") != session_id:
            last_idx = -1

        delta_in = 0
        delta_out = 0
        delta_thinking = 0
        resolved_model = None
        last_known_model = (
            watermark.get("last_model")
            if watermark.get("session_id") == session_id
            else None
        )
        per_model: dict[str, list[int]] = {}
        max_idx = last_idx

        try:
            conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
            cur = conn.cursor()
            cur.execute(
                "SELECT idx, data FROM gen_metadata WHERE idx > ? ORDER BY idx ASC",
                (last_idx,),
            )
            rows = cur.fetchall()
            conn.close()
        except sqlite3.Error as e:
            return ExtractionResult(error=f"antigravity_db_error({type(e).__name__})")

        for idx, blob in rows:
            max_idx = max(max_idx, idx)
            row_model: Optional[str] = None
            row_in = 0
            row_out = 0
            try:
                top_fields = parse_protobuf_fields(blob)
                for fn, wt, val in top_fields:
                    if fn == 1 and wt == "length_delimited":
                        # Field 1 contains turn metadata
                        f1_fields = parse_protobuf_fields(val)
                        for fn1, wt1, val1 in f1_fields:
                            if fn1 == 19 and wt1 == "length_delimited":
                                row_model = val1.decode("utf-8", errors="ignore")
                                resolved_model = row_model
                            elif fn1 == 21 and wt1 == "length_delimited" and not row_model:
                                row_model = val1.decode("utf-8", errors="ignore")
                                if not resolved_model:
                                    resolved_model = row_model
                            elif fn1 == 4 and wt1 == "length_delimited":
                                # Field 4 contains token usage submessage
                                f4_fields = parse_protobuf_fields(val1)
                                varints = {f[0]: f[2] for f in f4_fields if f[1] == "varint"}

                                # Field 2 = prompt tokens (uncached)
                                # Field 5 = cached context tokens
                                # Field 3 = total output tokens
                                # Field 9 = thinking tokens
                                prompt_tokens = varints.get(2, 0)
                                cached_tokens = varints.get(5, 0)
                                output_tokens = varints.get(3, 0)
                                thinking = varints.get(9, 0)

                                row_in += prompt_tokens + cached_tokens
                                row_out += output_tokens
                                delta_in += prompt_tokens + cached_tokens
                                delta_out += output_tokens
                                delta_thinking += thinking
            except Exception:
                return ExtractionResult(error="antigravity_schema_drift")

            if row_in > 0 or row_out > 0:
                turn_model = short_model(row_model or resolved_model or last_known_model) or "gemini"
                bucket = per_model.setdefault(turn_model, [0, 0])
                bucket[0] += row_in
                bucket[1] += row_out

        effective_model = resolved_model or last_known_model or "gemini"

        return ExtractionResult(
            tokens_in=delta_in,
            tokens_out=delta_out,
            thinking_tokens=delta_thinking,
            model=effective_model,
            runtime="antigravity",
            model_tokens={m: (v[0], v[1]) for m, v in per_model.items()} if per_model else None,
            effort=_extract_effort_from_transcript(db_path, session_id),
            watermark_updates={
                "session_id": session_id,
                "last_idx": max_idx,
                "last_model": effective_model,
                "total_in": watermark.get("total_in", 0) + delta_in,
                "total_out": watermark.get("total_out", 0) + delta_out,
            },
        )


class CopilotExtractor(BaseExtractor):
    """Extractor for GitHub Copilot Chat telemetry stored in VS Code workspaceStorage."""

    name = "copilot"

    def __init__(self):
        # Platform-specific VS Code workspaceStorage locations
        home = os.path.expanduser("~")
        self.search_dirs = [
            os.path.join(home, "Library/Application Support/Code/User/workspaceStorage"),
            os.path.join(home, ".config/Code/User/workspaceStorage"),
            os.path.expandvars("%APPDATA%/Code/User/workspaceStorage"),
        ]

    def is_available(self) -> bool:
        return any(os.path.isdir(d) for d in self.search_dirs)

    def find_active_session(self, repo_root: str) -> Optional[Tuple[str, float]]:
        """Find the newest chat session JSONL inside workspaceStorage matching repo_root."""
        target_folder = f"file://{repo_root}"
        matched_workspace_dir = None

        for s_dir in self.search_dirs:
            if not os.path.isdir(s_dir):
                continue
            for ws_json in glob.glob(os.path.join(s_dir, "*/workspace.json")):
                try:
                    with open(ws_json, "r", encoding="utf-8") as f:
                        data = json.load(f)
                        if data.get("folder") == target_folder:
                            matched_workspace_dir = os.path.dirname(ws_json)
                            break
                except (json.JSONDecodeError, OSError):
                    continue
            if matched_workspace_dir:
                break

        if not matched_workspace_dir:
            return None

        chat_sessions_dir = os.path.join(matched_workspace_dir, "chatSessions")
        if not os.path.isdir(chat_sessions_dir):
            return None

        session_files = glob.glob(os.path.join(chat_sessions_dir, "*.jsonl"))
        if not session_files:
            return None

        session_files.sort(key=os.path.getmtime, reverse=True)
        newest = session_files[0]
        return newest, os.path.getmtime(newest)

    def extract_delta(self, repo_root: str, watermark: dict[str, Any]) -> ExtractionResult:
        active = self.find_active_session(repo_root)
        if not active:
            return ExtractionResult(error="copilot_session_not_found")

        session_path, _ = active
        session_id = os.path.splitext(os.path.basename(session_path))[0]
        last_offset = watermark.get("offset", 0)

        if watermark.get("session_id") != session_id:
            last_offset = 0

        delta_in = 0
        delta_out = 0
        delta_thinking = 0
        resolved_model = None
        resolved_effort: Optional[str] = None

        try:
            with open(session_path, "r", encoding="utf-8") as f:
                f.seek(last_offset)
                for line in f:
                    if not line.strip():
                        continue
                    try:
                        record = json.loads(line)

                        # Recursive search for token usage metrics
                        def scan(obj: Any):
                            nonlocal delta_in, delta_out, delta_thinking, resolved_model, resolved_effort
                            if isinstance(obj, dict):
                                if "promptTokens" in obj and isinstance(obj["promptTokens"], int):
                                    delta_in += obj["promptTokens"]
                                if "outputTokens" in obj and isinstance(obj["outputTokens"], int):
                                    delta_out += obj["outputTokens"]
                                elif "completionTokens" in obj and isinstance(
                                    obj["completionTokens"], int
                                ):
                                    delta_out += obj["completionTokens"]
                                if "thinking" in obj and isinstance(obj["thinking"], dict):
                                    t = obj["thinking"].get("tokens", 0)
                                    if isinstance(t, int):
                                        delta_thinking += t
                                if "resolvedModel" in obj and isinstance(obj["resolvedModel"], str):
                                    resolved_model = obj["resolvedModel"]
                                elif (
                                    "modelId" in obj
                                    and isinstance(obj["modelId"], str)
                                    and not resolved_model
                                ):
                                    resolved_model = obj["modelId"]
                                for effort_key in ("reasoningEffort", "thinkingEffort", "effort"):
                                    eff = _normalise_effort(obj.get(effort_key))
                                    if eff:
                                        resolved_effort = eff

                                for v in obj.values():
                                    scan(v)
                            elif isinstance(obj, list):
                                for item in obj:
                                    scan(item)

                        scan(record)
                    except json.JSONDecodeError:
                        continue
                new_offset = f.tell()
        except OSError as e:
            return ExtractionResult(error=f"copilot_io_error({type(e).__name__})")

        return ExtractionResult(
            tokens_in=delta_in,
            tokens_out=delta_out,
            thinking_tokens=delta_thinking,
            model=resolved_model or "copilot",
            runtime="copilot",
            effort=resolved_effort or _extract_effort_from_model(resolved_model),
            watermark_updates={
                "session_id": session_id,
                "offset": new_offset,
                "total_in": watermark.get("total_in", 0) + delta_in,
                "total_out": watermark.get("total_out", 0) + delta_out,
            },
        )


class ClaudeExtractor(BaseExtractor):
    """Extractor for Anthropic Claude Code session telemetry (~/.claude/projects/)."""

    name = "claude-code"

    def is_available(self) -> bool:
        return os.path.isdir(os.path.expanduser("~/.claude/projects"))

    def find_active_session(self, repo_root: str) -> Optional[Tuple[str, float]]:
        mangled = repo_root.replace("/", "-")
        claude_dir = os.path.expanduser(f"~/.claude/projects/{mangled}")
        if not os.path.isdir(claude_dir):
            return None

        session_dirs = [d for d in glob.glob(os.path.join(claude_dir, "*/")) if os.path.isdir(d)]
        if not session_dirs:
            return None
        session_dirs.sort(key=os.path.getmtime, reverse=True)
        newest = session_dirs[0]
        return newest, os.path.getmtime(newest)

    def extract_delta(self, repo_root: str, watermark: dict[str, Any]) -> ExtractionResult:
        active = self.find_active_session(repo_root)
        if not active:
            return ExtractionResult(error="claude_session_not_found")

        session_dir, _ = active
        session_id = os.path.basename(session_dir.rstrip("/"))

        # Collect all session JSONL files (main session + subagents)
        jsonl_files: list[str] = []
        subagent_dir = os.path.join(session_dir, "subagents")
        if os.path.isdir(subagent_dir):
            jsonl_files.extend(glob.glob(os.path.join(subagent_dir, "*.jsonl")))

        main_jsonl = session_dir.rstrip("/") + ".jsonl"
        if os.path.exists(main_jsonl):
            jsonl_files.append(main_jsonl)

        # Fallback to files directly inside session_dir
        jsonl_files.extend(glob.glob(os.path.join(session_dir, "*.jsonl")))
        jsonl_files = sorted(set(jsonl_files))

        if not jsonl_files:
            return ExtractionResult(error="claude_no_jsonl_found")

        file_offsets = watermark.get("file_offsets", {})
        if watermark.get("session_id") != session_id:
            file_offsets = {}

        delta_in = 0
        delta_out = 0
        resolved_model: Optional[str] = None
        resolved_effort: Optional[str] = None
        new_offsets = dict(file_offsets)

        for fpath in jsonl_files:
            offset = file_offsets.get(fpath, 0)
            try:
                with open(fpath, "r", encoding="utf-8") as f:
                    f.seek(offset)
                    for line in f:
                        if not line.strip():
                            continue
                        try:
                            entry = json.loads(line)
                            msg_obj = entry.get("message", {}) if isinstance(entry, dict) else {}
                            if isinstance(msg_obj, dict):
                                if isinstance(msg_obj.get("model"), str):
                                    resolved_model = msg_obj["model"]
                                usage = msg_obj.get("usage", {})
                                if usage:
                                    delta_in += (
                                        usage.get("input_tokens", 0)
                                        + usage.get("cache_creation_input_tokens", 0)
                                        + usage.get("cache_read_input_tokens", 0)
                                    )
                                    delta_out += usage.get("output_tokens", 0)
                            if isinstance(entry, dict):
                                for effort_key in ("effort", "reasoningEffort", "thinkingEffort"):
                                    eff = _normalise_effort(entry.get(effort_key))
                                    if eff:
                                        resolved_effort = eff
                        except (json.JSONDecodeError, AttributeError):
                            continue
                    new_offsets[fpath] = f.tell()
            except OSError:
                continue

        return ExtractionResult(
            tokens_in=delta_in,
            tokens_out=delta_out,
            model=resolved_model or "claude",
            runtime="claude-code",
            effort=resolved_effort or _extract_effort_from_model(resolved_model),
            watermark_updates={
                "session_id": session_id,
                "file_offsets": new_offsets,
                "total_in": watermark.get("total_in", 0) + delta_in,
                "total_out": watermark.get("total_out", 0) + delta_out,
            },
        )


class CodexExtractor(BaseExtractor):
    """Fallback extractor for OpenAI Codex / API run steps."""

    name = "codex"

    def is_available(self) -> bool:
        return os.path.isdir(os.path.expanduser("~/.codex"))

    def find_active_session(self, repo_root: str) -> Optional[Tuple[str, float]]:
        return None

    def extract_delta(self, repo_root: str, watermark: dict[str, Any]) -> ExtractionResult:
        return ExtractionResult(error="codex_extractor_not_configured")


class ClineExtractor(BaseExtractor):
    """Extractor for Cline session telemetry (~/.cline/data/sessions/).

    Cline persists one directory per session:
      <sessions>/<session-id>/<session-id>.json
          Session metadata: provider, model, cwd, workspace_root, git.*, status.
      <sessions>/<session-id>/<session-id>.messages.json
          JSON array of messages: {role, ts, id, content, modelInfo, metrics}.
        - role == "assistant" messages carry:
            modelInfo: {id, provider}
            metrics:  {inputTokens, outputTokens, cacheReadTokens,
                       cacheWriteTokens, cost}

    The session json is authoritative for repo association (cwd match) and the
    declared model; the messages file carries granular per-call usage for deltas.
    """

    name = "cline"

    def __init__(self) -> None:
        home = os.path.expanduser("~")
        configured = os.getenv("CLINE_DATA_DIR", "").strip()
        self.search_dirs = [
            d
            for d in [
                os.path.join(configured, "sessions") if configured else "",
                os.path.join(home, ".cline", "data", "sessions"),
                os.path.join(home, ".config", "cline", "sessions"),
                os.path.expandvars("%USERPROFILE%\\.cline\\data\\sessions"),
            ]
            if d
        ]

    def is_available(self) -> bool:
        return any(os.path.isdir(d) for d in self.search_dirs)

    @staticmethod
    def _load_session_meta(meta_path: str) -> Optional[dict[str, Any]]:
        try:
            with open(meta_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else None
        except (json.JSONDecodeError, OSError):
            return None

    def find_active_session(self, repo_root: str) -> Optional[Tuple[str, float]]:
        """Return (session json path, mtime) for the newest session rooted at repo_root."""
        target = os.path.realpath(repo_root)
        matches: list[Tuple[str, float]] = []
        for s_dir in self.search_dirs:
            if not os.path.isdir(s_dir):
                continue
            for meta_path in glob.glob(os.path.join(s_dir, "*", "*.json")):
                session_id = os.path.splitext(os.path.basename(meta_path))[0]
                if os.path.basename(os.path.dirname(meta_path)) != session_id:
                    continue
                meta = self._load_session_meta(meta_path)
                if not meta:
                    continue
                cwd = meta.get("cwd") or meta.get("workspace_root")
                if cwd and os.path.realpath(cwd) == target:
                    try:
                        matches.append((meta_path, os.path.getmtime(meta_path)))
                    except OSError:
                        continue
        if not matches:
            return None
        matches.sort(key=lambda x: x[1], reverse=True)
        return matches[0]

    def extract_delta(self, repo_root: str, watermark: dict[str, Any]) -> ExtractionResult:
        active = self.find_active_session(repo_root)
        if not active:
            return ExtractionResult(error="cline_session_not_found")

        meta_path, _ = active
        session_dir = os.path.dirname(meta_path)
        session_id = os.path.splitext(os.path.basename(meta_path))[0]
        meta = self._load_session_meta(meta_path) or {}
        declared_model = meta.get("model")

        messages_path = os.path.join(session_dir, f"{session_id}.messages.json")
        try:
            with open(messages_path, "r", encoding="utf-8") as f:
                payload = json.load(f)
        except (json.JSONDecodeError, OSError):
            return ExtractionResult(error="cline_messages_not_found")

        if isinstance(payload, list):
            messages = payload
        elif isinstance(payload, dict) and isinstance(payload.get("messages"), list):
            # Compacted/older sessions wrap the array in a metadata envelope.
            messages = payload["messages"]
        else:
            return ExtractionResult(error="cline_messages_schema_drift")

        last_idx = int(watermark.get("last_idx", -1))
        if watermark.get("session_id") != session_id:
            last_idx = -1
        # Cline may compact or truncate long sessions; restart when the
        # pointer has outlived the current message list.
        if last_idx >= len(messages):
            last_idx = -1

        delta_in = 0
        delta_out = 0
        delta_thinking = 0
        resolved_model: Optional[str] = None
        resolved_effort: Optional[str] = None
        for effort_key in ("reasoningEffort", "thinkingEffort", "effort"):
            eff = _normalise_effort(meta.get(effort_key))
            if eff:
                resolved_effort = eff
        max_idx = last_idx

        for idx, msg in enumerate(messages):
            if idx <= last_idx:
                continue
            max_idx = idx
            if not isinstance(msg, dict) or msg.get("role") != "assistant":
                continue
            for effort_key in ("reasoningEffort", "thinkingEffort", "effort"):
                eff = _normalise_effort(msg.get(effort_key))
                if eff:
                    resolved_effort = eff
            model_info = msg.get("modelInfo")
            if resolved_model is None and isinstance(model_info, dict) and model_info.get("id"):
                resolved_model = model_info.get("id")
            metrics = msg.get("metrics")
            if not isinstance(metrics, dict):
                continue
            metrics_int = {
                key: metrics[key]
                for key in (
                    "inputTokens",
                    "outputTokens",
                    "cacheReadTokens",
                    "cacheWriteTokens",
                    "thinkingTokens",
                    "reasoningTokens",
                )
                if isinstance(metrics.get(key), int)
            }
            delta_in += (
                metrics_int.get("inputTokens", 0)
                + metrics_int.get("cacheReadTokens", 0)
                + metrics_int.get("cacheWriteTokens", 0)
            )
            delta_out += metrics_int.get("outputTokens", 0)
            delta_thinking += metrics_int.get("thinkingTokens", 0) or metrics_int.get(
                "reasoningTokens", 0
            )

        effective_model = resolved_model or declared_model or "cline"
        return ExtractionResult(
            tokens_in=delta_in,
            tokens_out=delta_out,
            thinking_tokens=delta_thinking,
            model=effective_model,
            runtime="cline",
            effort=resolved_effort or _extract_effort_from_model(effective_model),
            watermark_updates={
                "session_id": session_id,
                "last_idx": max_idx,
                "total_in": watermark.get("total_in", 0) + delta_in,
                "total_out": watermark.get("total_out", 0) + delta_out,
            },
        )


# =============================================================================
# Commit Message Injection & Dispatcher
# =============================================================================

EXTRACTORS: dict[str, type[BaseExtractor]] = {
    "antigravity": AntigravityExtractor,
    "gemini": AntigravityExtractor,
    "copilot": CopilotExtractor,
    "github": CopilotExtractor,
    "claude-code": ClaudeExtractor,
    "claude": ClaudeExtractor,
    "codex": CodexExtractor,
    "openai": CodexExtractor,
    "cline": ClineExtractor,
}


def _read_agent_target_runtimes(repo_root: str) -> list[str]:
    """Read configured runtimes from .agent-targets (if present)."""
    targets_path = os.path.join(repo_root, ".agent-targets")
    if not os.path.isfile(targets_path):
        return []
    try:
        with open(targets_path, "r", encoding="utf-8") as f:
            for raw_line in f:
                line = raw_line.strip()
                if not line or line.startswith("#"):
                    continue
                if line.startswith("runtimes="):
                    val = line.split("=", 1)[1].strip()
                    return [r.strip().lower() for r in val.split(",") if r.strip()]
    except OSError:
        pass
    return []


def _freshest_session(
    extractors: list[BaseExtractor], repo_root: str
) -> Optional[BaseExtractor]:
    """Return the extractor whose matching session has the freshest mtime."""
    candidates: list[Tuple[BaseExtractor, float]] = []
    for ext in extractors:
        if ext.is_available():
            active = ext.find_active_session(repo_root)
            if active:
                candidates.append((ext, active[1]))
    if candidates:
        candidates.sort(key=lambda x: x[1], reverse=True)
        return candidates[0][0]
    return None


def select_extractor(declared_tool: Optional[str], repo_root: str) -> Optional[BaseExtractor]:
    """Select the appropriate extractor based on declared tool, .agent-targets, or freshest session.

    Returns None when no active runtime session is found (never falls back to a
    hardcoded runtime).
    """
    if declared_tool:
        norm = declared_tool.strip().lower()
        if norm in EXTRACTORS:
            return EXTRACTORS[norm]()

    unique_extractors: dict[str, BaseExtractor] = {
        AntigravityExtractor.name: AntigravityExtractor(),
        CopilotExtractor.name: CopilotExtractor(),
        ClaudeExtractor.name: ClaudeExtractor(),
        ClineExtractor.name: ClineExtractor(),
    }

    # Prefer runtimes explicitly configured in .agent-targets
    configured_runtimes = _read_agent_target_runtimes(repo_root)
    if configured_runtimes:
        preferred: dict[str, BaseExtractor] = {}
        for rt in configured_runtimes:
            ext_cls = EXTRACTORS.get(rt)
            if ext_cls is not None and ext_cls.name not in preferred:
                preferred[ext_cls.name] = unique_extractors.get(ext_cls.name, ext_cls())
        if preferred:
            match = _freshest_session(list(preferred.values()), repo_root)
            if match is not None:
                return match

    # Auto-detect across all available extractors by freshest session mtime
    return _freshest_session(list(unique_extractors.values()), repo_root)


def _coauthor_line(runtime_name: Optional[str]) -> Optional[str]:
    """Return a git-compatible Co-Authored-By trailer for the detected runtime."""
    if not runtime_name:
        return None
    agent_name = runtime_name.strip().title()
    email = f"{agent_name.lower()}@users.noreply.github.com"
    return f"Co-Authored-By: {agent_name} <{email}>"


def _set_trailer_field(line: str, key: str, value: str) -> str:
    """Replace `key=<old>` on an Agent-Session line, or insert/append it if absent."""
    if re.search(rf"\b{key}=\S+", line):
        return re.sub(rf"\b{key}=\S+", f"{key}={value}", line)
    if key == "effort" and re.search(r"\bmodel=\S+", line):
        # Canonical and hook-appended forms both place effort= immediately after model=
        return re.sub(r"(\bmodel=\S+)", rf"\1 effort={value}", line, count=1)
    return line.rstrip() + f" {key}={value}"


def extract_decision_delta(repo_root: str) -> Tuple[Optional[str], dict[str, Any]]:
    """Extract incremental System-One decision count and USD spend since last watermark.

    Reads `.git/.decisions-watermark.json` and scans any bytes appended to
    `artefacts/build/metrics/decision-log.jsonl` since the stored `byte_offset`.
    Resets `byte_offset` to 0 if the log was truncated (`file_size < byte_offset`).
    Returns `(None, new_watermark)` when the log is missing or has zero new records.
    """
    wm_path = os.path.join(repo_root, ".git", ".decisions-watermark.json")
    wm = read_watermark(wm_path)
    raw_offset = wm.get("byte_offset", 0)
    byte_offset = (
        raw_offset
        if isinstance(raw_offset, int) and not isinstance(raw_offset, bool) and raw_offset >= 0
        else 0
    )

    log_path = os.path.join(repo_root, "artefacts", "build", "metrics", "decision-log.jsonl")
    if not os.path.isfile(log_path):
        return None, {"byte_offset": 0, "file_size": 0}

    try:
        file_size = os.path.getsize(log_path)
    except OSError:
        return None, {"byte_offset": 0, "file_size": 0}

    if file_size < byte_offset:
        byte_offset = 0

    if file_size == byte_offset:
        return None, {"byte_offset": byte_offset, "file_size": file_size}

    calls = 0
    total_tokens_in = 0
    total_tokens_out = 0
    total_spend = 0.0
    any_degraded = False
    new_offset = byte_offset

    try:
        with open(log_path, "rb") as f:
            f.seek(byte_offset)
            raw = f.read()
            new_offset = f.tell()
    except OSError:
        return None, {"byte_offset": byte_offset, "file_size": file_size}

    for raw_line in raw.decode("utf-8", errors="replace").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(rec, dict):
            continue
        calls += 1
        t_in = rec.get("tokens-in", 0)
        if isinstance(t_in, int) and not isinstance(t_in, bool) and t_in > 0:
            total_tokens_in += t_in
        t_out = rec.get("tokens-out", 0)
        if isinstance(t_out, int) and not isinstance(t_out, bool) and t_out > 0:
            total_tokens_out += t_out
        spend = rec.get("spend-usd", 0.0)
        if isinstance(spend, (int, float)) and not isinstance(spend, bool):
            total_spend += float(spend)
        if rec.get("outcome") == "degraded":
            any_degraded = True

    new_watermark = {"byte_offset": new_offset, "file_size": file_size}
    if calls == 0:
        return None, new_watermark

    usd_str = f"{total_spend:.4f}" if 0 < total_spend < 0.001 else f"{total_spend:.3f}"
    suffix = "/degraded" if any_degraded else ""
    in_str = format_tokens(total_tokens_in)
    out_str = format_tokens(total_tokens_out)
    return f"decisions={calls}/{in_str}/{out_str}/${usd_str}{suffix}", new_watermark


def _persist_decision_watermark(
    repo_root: str,
    decision_str: Optional[str],
    decision_watermark: dict[str, Any],
) -> None:
    """Persist `.git/.decisions-watermark.json` when new decisions or log changes exist."""
    decisions_wm_path = os.path.join(repo_root, ".git", ".decisions-watermark.json")
    decisions_log_path = os.path.join(
        repo_root, "artefacts", "build", "metrics", "decision-log.jsonl"
    )
    if decision_str or (
        os.path.isfile(decisions_log_path)
        and decision_watermark != read_watermark(decisions_wm_path)
    ):
        write_watermark(decisions_wm_path, decision_watermark)


def _format_agent_tokens(agents_csv: Optional[str], result: ExtractionResult) -> Optional[str]:
    """Build `agent-tokens=<agent>:<in>/<out>,...` from runtime attribution or single-agent commits."""
    if result.agent_tokens:
        entries = [
            f"{agent}:{format_tokens(tok_in)}/{format_tokens(tok_out)}"
            for agent, (tok_in, tok_out) in result.agent_tokens.items()
            if tok_in > 0 or tok_out > 0
        ]
        return f"agent-tokens={','.join(entries)}" if entries else None

    if (result.tokens_in <= 0 and result.tokens_out <= 0) or not agents_csv:
        return None

    agents = [a.strip() for a in agents_csv.split(",") if a.strip()]
    if len(agents) == 1:
        return (
            f"agent-tokens={agents[0]}:"
            f"{format_tokens(result.tokens_in)}/{format_tokens(result.tokens_out)}"
        )
    return None


def _format_model_tokens(result: ExtractionResult) -> Optional[str]:
    """Build `model-tokens=<model>:<in>/<out>,...` when multiple or per-turn models are recorded."""
    if not result.model_tokens:
        return None
    entries = [
        f"{model_name}:{format_tokens(tok_in)}/{format_tokens(tok_out)}"
        for model_name, (tok_in, tok_out) in sorted(result.model_tokens.items())
        if tok_in > 0 or tok_out > 0
    ]
    return f"model-tokens={','.join(entries)}" if entries else None


def _parse_token_range(cell: str) -> Optional[Tuple[int, int]]:
    """Parse a token range like '30–50k tokens' or '150k+' into (low, high) tokens."""
    match = re.search(
        r"(\d+(?:\.\d+)?)\s*([kKmM]?)\s*(?:[–—-]\s*(\d+(?:\.\d+)?)\s*([kKmM]?))?",
        cell,
    )
    if not match:
        return None
    low_num, low_unit, high_num, high_unit = match.groups()
    def _mult(u: str) -> int:
        if u.lower() == "m":
            return 1_000_000
        if u.lower() == "k":
            return 1_000
        return 1

    eff_high_unit = high_unit or low_unit
    eff_low_unit = low_unit or high_unit
    low = int(float(low_num) * _mult(eff_low_unit))
    if high_num:
        high = int(float(high_num) * _mult(eff_high_unit))
    else:
        high = low
    return (low, high) if (low > 0 or high > 0) else None


def _format_estimate_range(low: int, high: int) -> str:
    """Format a token estimate range as compact lowercase e.g. '30-50k' or '1.2-1.5m'."""
    def _fmt(val: int) -> str:
        if val >= 1_000_000:
            s = f"{val / 1_000_000:.2f}".rstrip("0").rstrip(".")
            return f"{s}m"
        if val >= 1_000:
            s = f"{val / 1_000:.1f}".rstrip("0").rstrip(".")
            return f"{s}k"
        return str(val)

    if low == high:
        return _fmt(low)
    low_s, high_s = _fmt(low), _fmt(high)
    if low_s[-1] in ("k", "m") and low_s[-1] == high_s[-1]:
        low_s = low_s[:-1]
    return f"{low_s}-{high_s}"


def _get_git_branch(repo_root: str) -> Optional[str]:
    """Return the current git branch name, or None."""
    try:
        branch = subprocess.check_output(
            ["git", "-C", repo_root, "branch", "--show-current"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        return branch or None
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None


def extract_task_estimate(
    repo_root: str,
    commit_content: str,
    branch: Optional[str] = None,
) -> Optional[str]:
    """Look up Tasks: IDs in artefacts/build/tasks-{branch}.md ### Effort Estimates.

    Sums ranges across multiple task IDs and returns a compact value like
    '30-50k' (without the 'est=' prefix), or None if not found.
    """
    tasks_match = re.search(r"^Tasks:\s*(.+)$", commit_content, re.MULTILINE)
    if not tasks_match:
        return None
    task_ids = [t.strip() for t in re.split(r"[,;\s]+", tasks_match.group(1)) if t.strip()]
    if not task_ids:
        return None

    active_branch = branch or _get_git_branch(repo_root)
    if not active_branch:
        return None

    candidates = [
        os.path.join(repo_root, "artefacts", "build", f"tasks-{active_branch}.md"),
        os.path.join(repo_root, "artefacts", "build", f"tasks-{active_branch.replace('/', '-')}.md"),
    ]
    if "/" in active_branch:
        candidates.append(
            os.path.join(repo_root, "artefacts", "build", f"tasks-{active_branch.rsplit('/', 1)[-1]}.md")
        )
    tasks_file = next((p for p in candidates if os.path.isfile(p)), None)
    if not tasks_file:
        return None

    try:
        with open(tasks_file, "r", encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return None

    in_estimates = False
    estimates: dict[str, Tuple[int, int]] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if re.match(r"^#{2,4}\s+Effort Estimates\b", line, re.IGNORECASE):
            in_estimates = True
            continue
        if in_estimates and re.match(r"^#{1,4}\s+", line):
            break
        if not in_estimates or not line.startswith("|"):
            continue
        cols = [c.strip() for c in line.strip("|").split("|")]
        if len(cols) < 2 or set(cols[0]) <= {"-", " ", ":"}:
            continue
        task_key = cols[0].strip("*` ")
        if not task_key or task_key.lower() in ("task", "id", "total"):
            continue
        parsed = _parse_token_range(cols[-1])
        if parsed:
            estimates[task_key] = parsed

    total_low = 0
    total_high = 0
    matched = False
    for tid in task_ids:
        if tid in estimates:
            low, high = estimates[tid]
            total_low += low
            total_high += high
            matched = True
    if not matched:
        return None
    return _format_estimate_range(total_low, total_high)


def update_commit_message(
    msg_file: str,
    token_str: Optional[str],
    tool: Optional[str] = None,
    model: Optional[str] = None,
    runtime: Optional[str] = None,
    decision_str: Optional[str] = None,
    agent_tokens_str: Optional[str] = None,
    effort: Optional[str] = None,
    model_tokens_str: Optional[str] = None,
    est_str: Optional[str] = None,
) -> bool:
    """Inject or update runtime-verified tool=/model=/tokens=/decisions= on Agent-Session.

    Hand-written tool=/model= values that runtime telemetry can corroborate are
    overwritten with the surviving values; a null token_str removes a stale
    tokens= and a null decision_str removes a stale decisions= so the trailer
    never claims usage the runtime did not record.

    When a runtime is detected and no Co-Authored-By trailer exists, one is
    appended (the validator requires it for agent commits).
    """
    try:
        with open(msg_file, "r", encoding="utf-8") as f:
            content = f.read()
    except OSError:
        return False

    if "Agent-Session:" not in content:
        # Human commit without Agent-Session trailer; leave untouched
        return False

    lines = content.split("\n")
    updated = False
    agent_idx = None
    for i, line in enumerate(lines):
        if line.startswith("Agent-Session:"):
            if tool:
                lines[i] = _set_trailer_field(lines[i], "tool", tool)
            if model:
                lines[i] = _set_trailer_field(lines[i], "model", model)
            if effort:
                lines[i] = _set_trailer_field(lines[i], "effort", effort)
            if est_str and not re.search(r"\best=\S+", lines[i]):
                lines[i] = _set_trailer_field(lines[i], "est", est_str.removeprefix("est="))
            for key, raw_val in (
                ("tokens", token_str),
                ("agent-tokens", agent_tokens_str),
                ("model-tokens", model_tokens_str),
                ("decisions", decision_str),
            ):
                if raw_val:
                    lines[i] = _set_trailer_field(lines[i], key, raw_val.removeprefix(f"{key}="))
                elif re.search(rf"\b{re.escape(key)}=\S+", lines[i]):
                    lines[i] = re.sub(rf"\s+{re.escape(key)}=\S+", "", lines[i])
            updated = True
            agent_idx = i
            break

    coauthor_injected = False
    if (
        runtime
        and agent_idx is not None
        and not any(line.startswith("Co-Authored-By:") for line in lines)
    ):
        co = _coauthor_line(runtime)
        if co:
            lines.insert(agent_idx + 1, co)
            coauthor_injected = True

    if updated or coauthor_injected:
        try:
            with open(msg_file, "w", encoding="utf-8") as f:
                f.write("\n".join(lines))
            return True
        except OSError:
            pass
    return False


def main() -> None:
    """Main git hook entry point."""
    if len(sys.argv) < 2:
        sys.exit(0)

    msg_file = sys.argv[1]
    commit_source = sys.argv[2] if len(sys.argv) > 2 else ""

    # Skip merge and squash commits
    if commit_source in ("merge", "squash"):
        sys.exit(0)

    try:
        with open(msg_file, "r", encoding="utf-8") as f:
            content = f.read()
    except OSError:
        sys.exit(0)

    if "Agent-Session:" not in content:
        # Human commit; warn on stderr so agent omissions are visible immediately
        sys.stderr.write(
            "[prepare-commit-msg] Notice: no Agent-Session: trailer found; skipped telemetry injection.\n"
        )
        sys.exit(0)

    repo_root = get_git_repo_root()
    if not repo_root:
        sys.exit(0)

    # Extract declared tool container and agents list from Agent-Session line
    declared_tool = None
    tool_match = re.search(r"tool=([a-zA-Z0-9_\-]+)", content)
    if tool_match:
        declared_tool = tool_match.group(1)
    agents_match = re.search(r"agents=([a-zA-Z0-9,\-]+)", content)
    declared_agents = agents_match.group(1) if agents_match else None

    extractor = select_extractor(declared_tool, repo_root)
    decision_str, decision_watermark = extract_decision_delta(repo_root)
    est_str = extract_task_estimate(repo_root, content)

    if extractor is None:
        sys.stderr.write("[prepare-commit-msg] Warning: runtime_session_not_found\n")
        update_commit_message(
            msg_file,
            "tokens=error(runtime_session_not_found)",
            decision_str=decision_str,
            est_str=est_str,
        )
        _persist_decision_watermark(repo_root, decision_str, decision_watermark)
        sys.exit(0)

    watermark_file = get_watermark_path(repo_root, extractor.name)
    current_watermark = read_watermark(watermark_file)

    result = extractor.extract_delta(repo_root, current_watermark)

    if result.error:
        # Emit warning to stderr and record transparent error trailer in commit message
        sys.stderr.write(f"[prepare-commit-msg] Warning: {result.error}\n")
        update_commit_message(
            msg_file,
            f"tokens=error({result.error})",
            decision_str=decision_str,
            est_str=est_str,
        )
        _persist_decision_watermark(repo_root, decision_str, decision_watermark)
        sys.exit(0)

    # Populate runtime-verified tool=, model=, and (when consumed) tokens= / agent-tokens=.
    token_str = None
    if result.tokens_in > 0 or result.tokens_out > 0:
        token_str = f"tokens={format_tokens(result.tokens_in)}/{format_tokens(result.tokens_out)}"
    agent_tokens_str = _format_agent_tokens(declared_agents, result)
    model_tokens_str = _format_model_tokens(result)

    update_commit_message(
        msg_file,
        token_str,
        tool=extractor.name,
        model=short_model(result.model),
        runtime=extractor.name,
        decision_str=decision_str,
        agent_tokens_str=agent_tokens_str,
        effort=result.effort,
        model_tokens_str=model_tokens_str,
        est_str=est_str,
    )

    # Persist watermark updates for next commit
    if token_str and result.watermark_updates:
        current_watermark.update(result.watermark_updates)
        write_watermark(watermark_file, current_watermark)

    _persist_decision_watermark(repo_root, decision_str, decision_watermark)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        # Failsafe: never block git commit on unexpected exceptions
        sys.stderr.write(f"[prepare-commit-msg] Unexpected hook error: {exc}\n")
        sys.exit(0)
