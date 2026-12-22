"""Unit tests and schema sanity checks for multi-runtime session telemetry.

Covers:
1. Synthetic unit tests (zero-dependency, always run):
   - Protobuf wire format parsing & varint decoding.
   - Antigravity SQLite extraction & index watermarking.
   - GitHub Copilot workspace matching, JSONL parsing & byte-offset seeking.
   - Claude Code session JSONL extraction.
   - Commit message trailer injection and error surfacing.
2. Live runtime location sanity checks:
   - Differentiates between:
     a) Not installed (skipped)
     b) Installed but unused/idle (skipped with diagnostic note)
     c) Installed with sessions but broken/drifted schema (fails test with alert)
"""

import importlib.util
import json
import os
import sqlite3
from pathlib import Path

import pytest

_script_path = Path(__file__).resolve().parent.parent / "git" / "prepare-commit-msg.py"
_spec = importlib.util.spec_from_file_location("prepare_commit_msg", _script_path)
_mod = importlib.util.module_from_spec(_spec)
import sys

sys.modules[_spec.name] = _mod
_spec.loader.exec_module(_mod)


AntigravityExtractor = _mod.AntigravityExtractor
ClaudeExtractor = _mod.ClaudeExtractor
CopilotExtractor = _mod.CopilotExtractor
ExtractionResult = _mod.ExtractionResult
_decode_varint = _mod._decode_varint
format_tokens = _mod.format_tokens
parse_protobuf_fields = _mod.parse_protobuf_fields
select_extractor = _mod.select_extractor
update_commit_message = _mod.update_commit_message

ClineExtractor = _mod.ClineExtractor
EXTRACTORS = _mod.EXTRACTORS
short_model = _mod.short_model


# =============================================================================
# 1. Synthetic Unit Tests
# =============================================================================


def test_format_tokens():
    """Verify human-readable token formatting."""
    assert format_tokens(500) == "500"
    assert format_tokens(1000) == "1.0K"
    assert format_tokens(14500) == "14.5K"
    assert format_tokens(1_000_000) == "1.00M"
    assert format_tokens(2_450_000) == "2.45M"


def test_protobuf_wire_format_parsing():
    """Verify raw protobuf wire decoding for varints and length-delimited strings."""
    # Encode varint 150 -> 0x96 0x01
    # Field 1 (wire_type 0 = varint) -> key = (1 << 3) | 0 = 8 -> 0x08 0x96 0x01
    # Field 2 (wire_type 2 = length-delimited) -> key = (2 << 3) | 2 = 18 -> 0x12, len 5, "hello"
    raw = bytes([0x08, 0x96, 0x01, 0x12, 0x05, 0x68, 0x65, 0x6C, 0x6C, 0x6F])
    fields = parse_protobuf_fields(raw)

    assert len(fields) == 2
    assert fields[0] == (1, "varint", 150)
    assert fields[1] == (2, "length_delimited", b"hello")


def _encode_varint(value: int) -> bytes:
    """Helper to encode an integer as protobuf varint."""
    res = bytearray()
    while True:
        b = value & 0x7F
        value >>= 7
        if value > 0:
            res.append(b | 0x80)
        else:
            res.append(b)
            break
    return bytes(res)


def _encode_field(field_num: int, wire_type: int, payload: bytes) -> bytes:
    """Helper to encode a protobuf tag and payload."""
    tag = (field_num << 3) | wire_type
    tag_bytes = _encode_varint(tag)
    if wire_type == 0:
        return tag_bytes + payload
    elif wire_type == 2:
        return tag_bytes + _encode_varint(len(payload)) + payload
    return tag_bytes + payload


def test_antigravity_synthetic_extraction(tmp_path):
    """Verify AntigravityExtractor against an in-memory or synthetic SQLite database."""
    db_path = tmp_path / "test-conv.db"
    conn = sqlite3.connect(str(db_path))
    cur = conn.cursor()

    # Create expected Antigravity schema
    cur.execute("CREATE TABLE trajectory_metadata_blob (id text PRIMARY KEY, data blob)")
    cur.execute("CREATE TABLE gen_metadata (idx integer PRIMARY KEY, data blob)")

    repo_root = "/Users/test/my-repo"
    # Store trajectory metadata linking to repo
    meta_payload = f"meta file://{repo_root} conversation_id".encode("utf-8")
    cur.execute("INSERT INTO trajectory_metadata_blob VALUES ('main', ?)", (meta_payload,))

    # Construct synthetic protobuf turn
    # Field 4: token usage submessage
    #   Field 2 (varint): prompt = 1000
    #   Field 5 (varint): cached = 4000
    #   Field 3 (varint): output = 250
    #   Field 9 (varint): thinking = 50
    f4_bytes = (
        _encode_field(2, 0, _encode_varint(1000))
        + _encode_field(5, 0, _encode_varint(4000))
        + _encode_field(3, 0, _encode_varint(250))
        + _encode_field(9, 0, _encode_varint(50))
    )

    # Field 19: model = "gemini-flash"
    f19_bytes = _encode_field(19, 2, b"gemini-flash")

    # Field 1: top turn metadata
    f1_bytes = _encode_field(4, 2, f4_bytes) + f19_bytes

    # Top-level message: field 1 length-delimited
    row0_blob = _encode_field(1, 2, f1_bytes)

    cur.execute("INSERT INTO gen_metadata VALUES (0, ?)", (row0_blob,))
    conn.commit()
    conn.close()

    extractor = AntigravityExtractor()
    extractor.search_dirs = [str(tmp_path)]

    # 1. First extraction from index -1
    res = extractor.extract_delta(repo_root, {"last_idx": -1})
    assert res.error is None
    assert res.tokens_in == 5000  # 1000 prompt + 4000 cached
    assert res.tokens_out == 250
    assert res.thinking_tokens == 50
    assert res.model == "gemini-flash"
    assert res.watermark_updates["last_idx"] == 0

    # 2. Second extraction with watermark at index 0 (no new rows)
    res2 = extractor.extract_delta(repo_root, res.watermark_updates)
    assert res2.error is None
    assert res2.tokens_in == 0
    assert res2.tokens_out == 0


def test_copilot_synthetic_extraction(tmp_path):
    """Verify CopilotExtractor against synthetic VS Code workspace storage."""
    repo_root = "/Users/test/copilot-repo"
    ws_dir = tmp_path / "workspaceStorage" / "mock_hash"
    chat_dir = ws_dir / "chatSessions"
    chat_dir.mkdir(parents=True)

    # Create workspace.json linking to repo
    ws_json = ws_dir / "workspace.json"
    ws_json.write_text(json.dumps({"folder": f"file://{repo_root}"}))

    # Create session JSONL file
    session_file = chat_dir / "session-1.jsonl"
    turn1 = {
        "result": {
            "metadata": {
                "promptTokens": 12500,
                "outputTokens": 350,
                "resolvedModel": "gpt-5-mini",
                "toolCallRounds": [{"thinking": {"tokens": 80}}],
            }
        }
    }
    session_file.write_text(json.dumps(turn1) + "\n")

    extractor = CopilotExtractor()
    extractor.search_dirs = [str(tmp_path / "workspaceStorage")]

    # First extraction
    res = extractor.extract_delta(repo_root, {"offset": 0})
    assert res.error is None
    assert res.tokens_in == 12500
    assert res.tokens_out == 350
    assert res.thinking_tokens == 80
    assert res.model == "gpt-5-mini"
    assert res.watermark_updates["offset"] > 0

    # Append second turn to session file
    turn2 = {
        "result": {
            "metadata": {
                "promptTokens": 2000,
                "completionTokens": 100,
            }
        }
    }
    with open(session_file, "a", encoding="utf-8") as f:
        f.write(json.dumps(turn2) + "\n")

    # Incremental extraction from previous offset
    res2 = extractor.extract_delta(repo_root, res.watermark_updates)
    assert res2.error is None
    assert res2.tokens_in == 2000
    assert res2.tokens_out == 100


def test_commit_message_updating(tmp_path):
    """Verify commit message trailer injection and error surfacing."""
    msg_file = tmp_path / "COMMIT_EDITMSG"

    # 1. Human commit without Agent-Session -> untouched
    msg_file.write_text("feat: human commit without trailer\n")
    assert not update_commit_message(str(msg_file), "tokens=10K/1K")
    assert "tokens=" not in msg_file.read_text()

    # 2. Agent commit -> append tokens
    msg_file.write_text(
        "feat: agent commit\n\nAgent-Session: tool=antigravity model=gemini-flash agents=coder\n"
    )
    assert update_commit_message(str(msg_file), "tokens=15.0K/1.2K")
    content = msg_file.read_text()
    assert (
        "Agent-Session: tool=antigravity model=gemini-flash agents=coder tokens=15.0K/1.2K"
        in content
    )

    # 3. Existing tokens replacement
    assert update_commit_message(str(msg_file), "tokens=error(schema_drift)")
    assert "tokens=error(schema_drift)" in msg_file.read_text()
    assert "15.0K" not in msg_file.read_text()


# =============================================================================
# 2. Live Runtime Location Sanity Checks
# =============================================================================


def test_live_antigravity_storage_sanity():
    """Verify local Antigravity IDE storage structure if installed.

    Discriminates:
    - Skipped if Antigravity is not installed.
    - Skipped if installed but no conversation DBs exist.
    - Fails if databases exist but gen_metadata / protobuf schema cannot be parsed.
    """
    extractor = AntigravityExtractor()
    if not extractor.is_available():
        pytest.skip("Antigravity IDE storage not found on this machine.")

    # Search for conversation databases
    dbs = []
    for s_dir in extractor.search_dirs:
        if os.path.isdir(s_dir):
            dbs.extend(Path(s_dir).glob("*.db"))

    if not dbs:
        pytest.skip(
            "Antigravity is installed, but no conversation databases were found to validate."
        )

    # Validate that at least one DB has the expected schema
    tested = 0
    for db_path in dbs[:5]:
        try:
            conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
            cur = conn.cursor()
            cur.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name IN ('trajectory_metadata_blob', 'gen_metadata')"
            )
            tables = {row[0] for row in cur.fetchall()}
            conn.close()
            if "gen_metadata" in tables:
                tested += 1
        except sqlite3.Error as e:
            pytest.fail(f"Antigravity database {db_path} could not be read: {e}")

    if tested == 0:
        pytest.fail(
            "Antigravity databases exist, but none contained the expected gen_metadata table (schema drift)."
        )


def test_live_copilot_storage_sanity():
    """Verify local VS Code Copilot Chat storage structure if installed.

    Discriminates:
    - Skipped if VS Code workspaceStorage is not installed.
    - Skipped if installed but no chat session files exist.
    - Fails if session files exist but cannot be parsed as valid JSONL.
    """
    extractor = CopilotExtractor()
    if not extractor.is_available():
        pytest.skip("VS Code workspaceStorage not found on this machine.")

    session_files = []
    for s_dir in extractor.search_dirs:
        if os.path.isdir(s_dir):
            session_files.extend(Path(s_dir).glob("*/chatSessions/*.jsonl"))

    if not session_files:
        pytest.skip(
            "VS Code workspaceStorage exists, but no Copilot chat sessions were found to validate."
        )

    # Validate JSON parsing on found sessions
    tested = 0
    for sf in session_files[:5]:
        try:
            with open(sf, "r", encoding="utf-8") as f:
                for idx, line in enumerate(f):
                    if line.strip():
                        json.loads(line)
                    if idx > 20:
                        break
            tested += 1
        except Exception as e:
            pytest.fail(f"Copilot session file {sf} failed JSON parsing: {e}")

    assert tested > 0, "No valid Copilot session files could be parsed."


def test_live_claude_storage_sanity():
    """Verify local Claude Code storage structure if installed.

    Discriminates:
    - Skipped if ~/.claude/projects is not installed.
    - Skipped if installed but no project sessions exist.
    - Fails if session files exist but fail JSON parsing.
    """
    extractor = ClaudeExtractor()
    if not extractor.is_available():
        pytest.skip("Claude Code storage (~/.claude/projects) not found on this machine.")

    claude_dir = Path(os.path.expanduser("~/.claude/projects"))
    jsonl_files = list(claude_dir.glob("*/*.jsonl")) + list(claude_dir.glob("*/*/*.jsonl"))

    if not jsonl_files:
        pytest.skip("Claude Code directory exists, but no session JSONL files were found.")

    tested = 0
    for jf in jsonl_files[:5]:
        try:
            with open(jf, "r", encoding="utf-8") as f:
                for idx, line in enumerate(f):
                    if line.strip():
                        json.loads(line)
                    if idx > 20:
                        break
            tested += 1
        except Exception as e:
            pytest.fail(f"Claude Code session file {jf} failed JSON parsing: {e}")

    assert tested > 0, "No valid Claude Code session files could be parsed."


# =============================================================================
# Cline extractor
# =============================================================================


def _make_cline_session(
    root: Path,
    session_id: str,
    cwd: str,
    messages,
    model="deepseek/test-model",
    provider="openrouter",
):
    """Create a synthetic Cline session tree under <root>/sessions/<session_id>/."""
    sdir = root / "sessions" / session_id
    sdir.mkdir(parents=True)
    meta = {
        "version": 1,
        "session_id": session_id,
        "source": "vscode",
        "status": "running",
        "provider": provider,
        "model": model,
        "cwd": cwd,
        "workspace_root": cwd,
        "metadata": {"title": "test"},
    }
    (sdir / f"{session_id}.json").write_text(json.dumps(meta))
    (sdir / f"{session_id}.messages.json").write_text(json.dumps(messages))
    return sdir


def test_cline_extract_delta_counts_assistant_metrics(tmp_path, monkeypatch):
    """Verify incremental extraction sums assistant-message metrics only."""
    fake_home = tmp_path / "cline"
    monkeypatch.setenv("CLINE_DATA_DIR", str(fake_home))
    repo = tmp_path / "repo"
    repo.mkdir()
    messages = [
        {"role": "user", "content": [{"type": "text", "text": "u1"}], "ts": 1},
        {
            "role": "assistant",
            "content": [{"type": "text", "text": "a1"}],
            "ts": 2,
            "modelInfo": {"id": "deepseek/test-model", "provider": "openrouter"},
            "metrics": {
                "inputTokens": 100,
                "cacheReadTokens": 200,
                "cacheWriteTokens": 0,
                "outputTokens": 25,
            },
        },
        {"role": "user", "content": [{"type": "text", "text": "u2"}], "ts": 3},
        {
            "role": "assistant",
            "content": [{"type": "text", "text": "a2"}],
            "ts": 4,
            "modelInfo": {"id": "deepseek/test-model", "provider": "openrouter"},
            "metrics": {
                "inputTokens": 30,
                "cacheReadTokens": 0,
                "cacheWriteTokens": 40,
                "outputTokens": 10,
            },
        },
    ]
    _make_cline_session(fake_home, "sess001", str(repo), messages)

    ext = ClineExtractor()
    r = ext.extract_delta(str(repo), {})

    assert r.error is None
    assert r.tokens_in == 370  # (100+200) + (30+0+40); user turns are excluded
    assert r.tokens_out == 35
    assert r.model == "deepseek/test-model"
    assert r.runtime == "cline"

    # Watermark makes the next commit delta-free (idempotent).
    r2 = ext.extract_delta(str(repo), r.watermark_updates)
    assert r2.error is None
    assert r2.tokens_in == 0
    assert r2.tokens_out == 0


def test_cline_extract_delta_accepts_wrapped_messages(tmp_path, monkeypatch):
    """Verify object-enveloped message files (compacted sessions) are parsed."""
    fake_home = tmp_path / "cline"
    monkeypatch.setenv("CLINE_DATA_DIR", str(fake_home))
    repo = tmp_path / "repo"
    repo.mkdir()
    payload = {
        "sessionId": "sess001",
        "messages": [
            {
                "role": "assistant",
                "content": [],
                "ts": 1,
                "modelInfo": {"id": "deepseek/x", "provider": "openrouter"},
                "metrics": {
                    "inputTokens": 20,
                    "cacheReadTokens": 5,
                    "cacheWriteTokens": 0,
                    "outputTokens": 3,
                },
            },
        ],
    }
    sdir = _make_cline_session(fake_home, "sess001", str(repo), [])
    (sdir / "sess001.messages.json").write_text(json.dumps(payload))

    r = ClineExtractor().extract_delta(str(repo), {})
    assert r.error is None
    assert r.tokens_in == 25
    assert r.tokens_out == 3
    assert r.model == "deepseek/x"


def test_cline_extract_delta_session_switch_resets(tmp_path, monkeypatch):
    """Verify a new session_id resets the index pointer and counts from zero."""
    fake_home = tmp_path / "cline"
    monkeypatch.setenv("CLINE_DATA_DIR", str(fake_home))
    repo = tmp_path / "repo"
    repo.mkdir()
    messages = [
        {
            "role": "assistant",
            "content": [{"type": "text", "text": "a1"}],
            "ts": 1,
            "modelInfo": {"id": "deepseek/test-model", "provider": "openrouter"},
            "metrics": {
                "inputTokens": 50,
                "cacheReadTokens": 0,
                "cacheWriteTokens": 0,
                "outputTokens": 5,
            },
        },
    ]
    _make_cline_session(fake_home, "sess001", str(repo), messages)

    ext = ClineExtractor()
    stale = {"session_id": "some-other-session", "last_idx": 99, "total_in": 9999, "total_out": 999}
    r = ext.extract_delta(str(repo), stale)

    assert r.error is None
    assert r.tokens_in == 50
    assert r.tokens_out == 5
    assert r.watermark_updates["session_id"] == "sess001"
    assert r.watermark_updates["last_idx"] == 0


def test_cline_extract_delta_falls_back_to_session_model(tmp_path, monkeypatch):
    """Verify session-json model is used when assistant messages omit modelInfo."""
    fake_home = tmp_path / "cline"
    monkeypatch.setenv("CLINE_DATA_DIR", str(fake_home))
    repo = tmp_path / "repo"
    repo.mkdir()
    messages = [
        {
            "role": "assistant",
            "content": [{"type": "text", "text": "a1"}],
            "ts": 1,
            "metrics": {
                "inputTokens": 10,
                "cacheReadTokens": 0,
                "cacheWriteTokens": 0,
                "outputTokens": 5,
            },
        },
    ]
    _make_cline_session(fake_home, "sess001", str(repo), messages, model="deepseek/fallback-model")

    r = ClineExtractor().extract_delta(str(repo), {})
    assert r.model == "deepseek/fallback-model"


def test_cline_extract_delta_error_paths(tmp_path, monkeypatch):
    """Verify schema-drift guards surface as error results, never exceptions."""
    fake_home = tmp_path / "cline"
    monkeypatch.setenv("CLINE_DATA_DIR", str(fake_home))
    repo = tmp_path / "repo"
    repo.mkdir()

    # No matching session for this repo.
    r = ClineExtractor().extract_delta(str(repo), {})
    assert r.error == "cline_session_not_found"

    # Session exists but messages file is missing.
    _make_cline_session(fake_home, "sess001", str(repo), [])
    sdir = fake_home / "sessions" / "sess001"
    (sdir / "sess001.messages.json").unlink()
    r = ClineExtractor().extract_delta(str(repo), {})
    assert r.error == "cline_messages_not_found"

    # Messages file exists but is not a parseable message list (schema drift).
    (sdir / "sess001.messages.json").write_text(json.dumps({"messages": {}}))
    r = ClineExtractor().extract_delta(str(repo), {})
    assert r.error == "cline_messages_schema_drift"


def test_cline_find_active_session_matches_repo_and_picks_newest(tmp_path, monkeypatch):
    """Verify sessions are associated to a repo via cwd and the newest wins."""
    fake_home = tmp_path / "cline"
    monkeypatch.setenv("CLINE_DATA_DIR", str(fake_home))
    repo = tmp_path / "repo"
    other = tmp_path / "other"
    repo.mkdir()
    other.mkdir()
    _make_cline_session(fake_home, "old-repo", str(repo), [])
    _make_cline_session(fake_home, "new-other", str(other), [])
    _make_cline_session(fake_home, "new-repo", str(repo), [])

    # Pin mtimes so ordering is deterministic: new-repo newest.
    base = fake_home / "sessions"
    os.utime(base / "old-repo" / "old-repo.json", (1_000_000, 1_000_000))
    os.utime(base / "new-other" / "new-other.json", (2_000_000, 2_000_000))
    os.utime(base / "new-repo" / "new-repo.json", (3_000_000, 3_000_000))

    ext = ClineExtractor()
    active = ext.find_active_session(str(repo))
    assert active is not None
    assert os.path.basename(active[0]) == "new-repo.json"
    # Session for a different repo is never returned.
    other_active = ext.find_active_session(str(other))
    assert os.path.basename(other_active[0]) == "new-other.json"


def test_cline_registry_and_selection(tmp_path, monkeypatch):
    """Verify the Cline extractor is registered and selectable by declared tool."""
    fake_home = tmp_path / "cline"
    monkeypatch.setenv("CLINE_DATA_DIR", str(fake_home))
    _make_cline_session(fake_home, "sess001", str(tmp_path), [])
    assert ClineExtractor.name == "cline"
    assert EXTRACTORS["cline"].name == "cline"
    sel = select_extractor("cline", str(tmp_path))
    assert isinstance(sel, ClineExtractor)


def test_select_extractor_returns_none_without_active_session(tmp_path, monkeypatch):
    """Never fall back to a hardcoded runtime when no active session exists."""
    for ext_cls in (
        _mod.AntigravityExtractor,
        _mod.CopilotExtractor,
        _mod.ClaudeExtractor,
        ClineExtractor,
    ):
        monkeypatch.setattr(ext_cls, "is_available", lambda self: False)
    assert select_extractor(None, str(tmp_path)) is None


def test_select_extractor_prefers_agent_targets_runtime(tmp_path, monkeypatch):
    """Prefer runtimes declared in .agent-targets when they have an active session."""
    (tmp_path / ".agent-targets").write_text("runtimes=gemini\n")
    monkeypatch.setattr(_mod.AntigravityExtractor, "is_available", lambda self: True)
    monkeypatch.setattr(
        _mod.AntigravityExtractor, "find_active_session", lambda self, root: ("agy.db", 100.0)
    )
    monkeypatch.setattr(_mod.ClaudeExtractor, "is_available", lambda self: True)
    monkeypatch.setattr(
        _mod.ClaudeExtractor, "find_active_session", lambda self, root: ("claude.jsonl", 999.0)
    )
    monkeypatch.setattr(_mod.CopilotExtractor, "is_available", lambda self: False)
    monkeypatch.setattr(ClineExtractor, "is_available", lambda self: False)

    sel = select_extractor(None, str(tmp_path))
    assert isinstance(sel, _mod.AntigravityExtractor)


def test_select_extractor_falls_back_to_freshest_other_runtime(tmp_path, monkeypatch):
    """When .agent-targets runtimes have no active session, pick freshest available."""
    (tmp_path / ".agent-targets").write_text("runtimes=gemini\n")
    monkeypatch.setattr(_mod.AntigravityExtractor, "is_available", lambda self: True)
    monkeypatch.setattr(_mod.AntigravityExtractor, "find_active_session", lambda self, root: None)
    monkeypatch.setattr(_mod.ClaudeExtractor, "is_available", lambda self: True)
    monkeypatch.setattr(
        _mod.ClaudeExtractor, "find_active_session", lambda self, root: ("claude.jsonl", 500.0)
    )
    monkeypatch.setattr(_mod.CopilotExtractor, "is_available", lambda self: False)
    monkeypatch.setattr(ClineExtractor, "is_available", lambda self: True)
    monkeypatch.setattr(
        ClineExtractor, "find_active_session", lambda self, root: ("cline.json", 600.0)
    )

    sel = select_extractor(None, str(tmp_path))
    assert isinstance(sel, ClineExtractor)


def test_short_model_strips_provider_prefix():
    """Verify short model ids drop any provider prefix for the Agent-Session trailer."""
    assert short_model("deepseek/deepseek-v4-flash-0731") == "deepseek-v4-flash-0731"
    assert short_model("claude") == "claude"
    assert short_model(None) is None


def test_update_commit_message_injects_tool_and_model(tmp_path):
    """Verify the hook rewrites tool=/model= on the Agent-Session line."""
    msg = tmp_path / "COMMIT_EDITMSG"
    msg.write_text(
        "feat(harness): test\n\n"
        "Agent-Session: tool=cursor model=sonnet agents=python-coder\n\n"
        "Co-Authored-By: Agent <a@b.c>\n"
    )
    assert update_commit_message(
        str(msg), "tokens=10.0K/1.0K", tool="cline", model="deepseek-v4-flash-0731"
    )
    content = msg.read_text()
    assert "tool=cline" in content
    assert "model=deepseek-v4-flash-0731" in content
    assert "tokens=10.0K/1.0K" in content


def test_update_commit_message_removes_stale_tokens(tmp_path):
    """Verify tokens= is dropped when the runtime reports no new tokens."""
    msg = tmp_path / "COMMIT_EDITMSG"
    msg.write_text(
        "feat(harness): test\n\n"
        "Agent-Session: tool=cline model=deepseek-v4-flash-0731 agents=python-coder tokens=1.0K/2.0K\n\n"
        "Co-Authored-By: Agent <a@b.c>\n"
    )
    assert update_commit_message(str(msg), None, tool="cline", model="deepseek-v4-flash-0731")
    content = msg.read_text()
    assert "tokens=1.0K/2.0K" not in content
    assert "tool=cline" in content
    assert "model=deepseek-v4-flash-0731" in content


def test_live_cline_storage_sanity():
    """Verify local Cline storage structure if installed.

    Discriminates:
    - Skipped if the Cline sessions directory is not installed.
    - Skipped if installed but no session files exist.
    - Fails if session files exist but drift from the expected schema.
    """
    extractor = ClineExtractor()
    if not extractor.is_available():
        pytest.skip("Cline sessions directory not found on this machine.")

    session_dirs = []
    for s_dir in extractor.search_dirs:
        if s_dir and os.path.isdir(s_dir):
            session_dirs.extend(Path(s_dir).glob("*/"))
    session_dirs = [d for d in session_dirs if d.is_dir()]

    if not session_dirs:
        pytest.skip("Cline sessions directory exists, but no session files were found.")

    tested = 0
    for session_dir in session_dirs[:5]:
        sj = session_dir / f"{session_dir.name}.json"
        if not sj.exists():
            continue
        try:
            meta = json.loads(sj.read_text())
            sid = meta.get("session_id") or meta.get("sessionId")
            assert sid, "session json missing session_id/sessionId"
            mpath = session_dir / f"{sid}.messages.json"
            if mpath.exists():
                data = json.loads(mpath.read_text())
                msgs = data if isinstance(data, list) else data.get("messages")
                assert isinstance(msgs, list), "messages.json must contain a message list"
            tested += 1
        except Exception as e:
            pytest.fail(f"Cline session file {sj} failed schema sanity: {e}")

    assert tested > 0, "No valid Cline session files could be parsed."


# =============================================================================
# 3. Decision Log Watermark Rollup (SYS1-009)
# =============================================================================


def _make_decision_record(
    spend_usd: float = 0.001,
    outcome: str = "short-circuit",
    gate: str = "tasks-review",
    task_id: str = "SYS1-009",
) -> dict:
    """Create a schema-valid decision-log.jsonl record for tests."""
    return {
        "ts": "2026-12-02T14:00:00Z",
        "branch": "feat/system-one",
        "task-id": task_id,
        "workflow": "build",
        "gate": gate,
        "provider": "openrouter",
        "model": "typesafe/jev-latest",
        "tokens-in": 400,
        "tokens-out": 60,
        "spend-usd": spend_usd,
        "latency-ms": 250,
        "confidence": None if outcome == "degraded" else 0.94,
        "http-status": 503 if outcome == "degraded" else 200,
        "outcome": outcome,
    }


def _write_decision_log(repo_root: Path, records: list[dict], append: bool = False) -> Path:
    """Write or append JSONL decision records under artefacts/build/metrics/."""
    log_path = repo_root / "artefacts" / "build" / "metrics" / "decision-log.jsonl"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    mode = "a" if append else "w"
    with open(log_path, mode, encoding="utf-8") as f:
        for rec in records:
            f.write(json.dumps(rec) + "\n")
    return log_path


def test_decisions_watermark_should_sum_delta_calls_and_spend_when_new_records_exist(tmp_path):
    """Verify extract_decision_delta sums incremental calls and spend from watermark offset."""
    # Given a repo with 1 prior watermarked record and 3 newly appended healthy records
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    old_records = [_make_decision_record(spend_usd=0.010, outcome="pass")]
    log_path = _write_decision_log(repo, old_records)
    prior_offset = log_path.stat().st_size
    (repo / ".git" / ".decisions-watermark.json").write_text(
        json.dumps({"byte_offset": prior_offset, "file_size": prior_offset}),
        encoding="utf-8",
    )
    new_records = [
        _make_decision_record(spend_usd=0.0015, outcome="short-circuit"),
        _make_decision_record(spend_usd=0.0015, outcome="narrow"),
        _make_decision_record(spend_usd=0.0010, outcome="pass"),
    ]
    _write_decision_log(repo, new_records, append=True)

    # When extract_decision_delta reads from the stored watermark
    extract_decision_delta = getattr(_mod, "extract_decision_delta", None)
    assert extract_decision_delta is not None, "extract_decision_delta is not implemented"
    decision_str, new_watermark = extract_decision_delta(str(repo))

    # Then only the 3 new records are aggregated (3 * 400 in = 1.2K, 3 * 60 out = 180)
    assert decision_str == "decisions=3/1.2K/180/$0.004"
    assert new_watermark["byte_offset"] == log_path.stat().st_size
    assert new_watermark["file_size"] == log_path.stat().st_size


def test_decisions_watermark_should_append_degraded_when_delta_contains_degraded_outcome(tmp_path):
    """Verify /degraded suffix and 4-decimal micro-spend formatting for degraded deltas."""
    # Given a repo with 2 new records where one has outcome == 'degraded' and spend < $0.001
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    log_path = _write_decision_log(
        repo,
        [
            _make_decision_record(spend_usd=0.0003, outcome="short-circuit"),
            _make_decision_record(spend_usd=0.0002, outcome="degraded"),
        ],
    )

    # When extract_decision_delta runs against the unwatermarked log
    extract_decision_delta = getattr(_mod, "extract_decision_delta", None)
    assert extract_decision_delta is not None, "extract_decision_delta is not implemented"
    decision_str, new_watermark = extract_decision_delta(str(repo))

    # Then the trailer formats tokens and sub-mill spend to 4 decimals with /degraded
    assert decision_str == "decisions=2/800/120/$0.0005/degraded"
    assert new_watermark["byte_offset"] == log_path.stat().st_size


def test_decisions_watermark_should_omit_rollup_when_log_missing_or_no_new_lines(tmp_path):
    """Verify extract_decision_delta returns None when no log or zero new records exist."""
    # Given a repo without decision-log.jsonl
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)

    # When extract_decision_delta runs with no log file
    extract_decision_delta = getattr(_mod, "extract_decision_delta", None)
    assert extract_decision_delta is not None, "extract_decision_delta is not implemented"
    missing_str, missing_wm = extract_decision_delta(str(repo))

    # Then None is returned with zero byte offset
    assert missing_str is None
    assert missing_wm["byte_offset"] == 0

    # Given a decision-log.jsonl whose EOF already matches the stored watermark
    log_path = _write_decision_log(repo, [_make_decision_record(spend_usd=0.002)])
    eof_offset = log_path.stat().st_size
    (repo / ".git" / ".decisions-watermark.json").write_text(
        json.dumps({"byte_offset": eof_offset, "file_size": eof_offset}),
        encoding="utf-8",
    )

    # When extract_decision_delta runs with no new lines appended
    zero_str, zero_wm = extract_decision_delta(str(repo))

    # Then None is returned and the offset stays at EOF
    assert zero_str is None
    assert zero_wm["byte_offset"] == eof_offset


def test_decisions_watermark_should_reset_offset_to_zero_when_log_truncated(tmp_path):
    """Verify watermark resets to byte 0 if decision-log.jsonl shrank below stored offset."""
    # Given a watermark pointing past the current size of a truncated decision-log.jsonl
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    (repo / ".git" / ".decisions-watermark.json").write_text(
        json.dumps({"byte_offset": 99999, "file_size": 99999}),
        encoding="utf-8",
    )
    log_path = _write_decision_log(
        repo,
        [
            _make_decision_record(spend_usd=0.002, outcome="pass"),
            _make_decision_record(spend_usd=0.002, outcome="short-circuit"),
        ],
    )

    # When extract_decision_delta detects file_size < byte_offset
    extract_decision_delta = getattr(_mod, "extract_decision_delta", None)
    assert extract_decision_delta is not None, "extract_decision_delta is not implemented"
    decision_str, new_watermark = extract_decision_delta(str(repo))

    # Then it reads from offset 0 and reports the full new file
    assert decision_str == "decisions=2/800/120/$0.004"
    assert new_watermark["byte_offset"] == log_path.stat().st_size


def test_decisions_watermark_should_inject_and_strip_trailer_when_updating_commit_message(tmp_path):
    """Verify update_commit_message sets, updates, and strips decisions= on Agent-Session."""
    # Given a commit message with an Agent-Session trailer
    msg = tmp_path / "COMMIT_EDITMSG"
    msg.write_text(
        "feat(telemetry): test decisions trailer\n\n"
        "Body line explaining the change.\n\n"
        "Tasks: SYS1-009\n"
        "Agent-Session: tool=cline model=deepseek-v4-flash-0731 agents=python-coder\n\n"
        "Co-Authored-By: Cline <cline@users.noreply.github.com>\n",
        encoding="utf-8",
    )

    # When update_commit_message is called with decision_str
    updated = update_commit_message(
        str(msg),
        "tokens=1.0K/200",
        tool="cline",
        model="deepseek-v4-flash-0731",
        decision_str="decisions=3/1.2K/180/$0.004",
    )

    # Then Agent-Session contains decisions=3/1.2K/180/$0.004
    assert updated is True
    content = msg.read_text(encoding="utf-8")
    assert "decisions=3/1.2K/180/$0.004" in content

    # When update_commit_message is subsequently called with decision_str=None
    stripped = update_commit_message(
        str(msg),
        "tokens=1.0K/200",
        tool="cline",
        model="deepseek-v4-flash-0731",
        decision_str=None,
    )

    # Then the stale decisions= field is removed cleanly
    assert stripped is True
    content_after = msg.read_text(encoding="utf-8")
    assert "decisions=" not in content_after


def test_decisions_watermark_should_update_watermark_and_omit_second_commit_when_hook_runs(
    tmp_path, monkeypatch
):
    """Verify main() injects decisions=, persists watermark, and omits decisions= on next commit."""
    import subprocess

    # Given an initialized git repo with synthetic Cline telemetry and 3 new decision records
    repo = tmp_path.resolve() / "repo"
    repo.mkdir()
    subprocess.run(["git", "init"], cwd=repo, check=True, stdout=subprocess.DEVNULL)

    fake_home = tmp_path.resolve() / "cline"
    monkeypatch.setenv("CLINE_DATA_DIR", str(fake_home))
    _make_cline_session(
        fake_home,
        "sess001",
        str(repo),
        [
            {
                "role": "assistant",
                "content": [{"type": "text", "text": "ok"}],
                "ts": 1,
                "modelInfo": {"id": "deepseek/test-model", "provider": "openrouter"},
                "metrics": {
                    "inputTokens": 100,
                    "cacheReadTokens": 0,
                    "cacheWriteTokens": 0,
                    "outputTokens": 20,
                },
            }
        ],
    )
    log_path = _write_decision_log(
        repo,
        [
            _make_decision_record(spend_usd=0.001, outcome="short-circuit"),
            _make_decision_record(spend_usd=0.002, outcome="pass"),
            _make_decision_record(spend_usd=0.001, outcome="narrow"),
        ],
    )

    msg1 = repo / "COMMIT_EDITMSG_1"
    msg1.write_text(
        "feat(telemetry): first commit\n\n"
        "Body line.\n\n"
        "Tasks: SYS1-009\n"
        "Agent-Session: tool=cline model=test-model agents=python-coder\n\n"
        "Co-Authored-By: Cline <cline@users.noreply.github.com>\n",
        encoding="utf-8",
    )

    # When the prepare-commit-msg hook runs for the first commit
    monkeypatch.chdir(repo)
    monkeypatch.setattr(sys, "argv", ["prepare-commit-msg.py", str(msg1)])
    _mod.main()

    # Then decisions=3/1.2K/180/$0.004 is injected and .git/.decisions-watermark.json advances to EOF
    assert "decisions=3/1.2K/180/$0.004" in msg1.read_text(encoding="utf-8")
    wm_path = repo / ".git" / ".decisions-watermark.json"
    assert wm_path.exists()
    wm_data = json.loads(wm_path.read_text(encoding="utf-8"))
    assert wm_data["byte_offset"] == log_path.stat().st_size

    # Given a second commit message with no new decision-log.jsonl records
    msg2 = repo / "COMMIT_EDITMSG_2"
    msg2.write_text(
        "feat(telemetry): second commit\n\n"
        "Body line.\n\n"
        "Tasks: SYS1-009\n"
        "Agent-Session: tool=cline model=test-model agents=python-coder\n\n"
        "Co-Authored-By: Cline <cline@users.noreply.github.com>\n",
        encoding="utf-8",
    )

    # When the prepare-commit-msg hook runs for the second commit
    monkeypatch.setattr(sys, "argv", ["prepare-commit-msg.py", str(msg2)])
    _mod.main()

    # Then decisions= is omitted from the second commit message
    assert "decisions=" not in msg2.read_text(encoding="utf-8")


def test_format_agent_tokens_handles_single_agent_and_explicit_map() -> None:
    single = ExtractionResult(tokens_in=12_500, tokens_out=400)
    assert _mod._format_agent_tokens("orchestrator", single) == "agent-tokens=orchestrator:12.5K/400"
    assert _mod._format_agent_tokens("orchestrator,python-coder", single) is None

    explicit = ExtractionResult(
        tokens_in=15_000,
        tokens_out=600,
        agent_tokens={"orchestrator": (10_000, 400), "python-coder": (5_000, 200)},
    )
    assert (
        _mod._format_agent_tokens("orchestrator,python-coder", explicit)
        == "agent-tokens=orchestrator:10.0K/400,python-coder:5.0K/200"
    )


def test_prepare_commit_msg_emits_notice_when_agent_session_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    msg = tmp_path / "COMMIT_EDITMSG"
    msg.write_text("chore(test): human commit\n\nBody.\n", encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["prepare-commit-msg.py", str(msg)])
    with pytest.raises(SystemExit) as exc:
        _mod.main()
    assert exc.value.code == 0
    assert "no Agent-Session: trailer found" in capsys.readouterr().err


def test_extract_effort_from_transcript_and_inject_on_commit_msg(tmp_path: Path) -> None:
    session_id = "sess-effort-1"
    db_dir = tmp_path / "conversations"
    db_dir.mkdir()
    db_path = db_dir / f"{session_id}.db"
    db_path.write_bytes(b"")

    logs_dir = tmp_path / "brain" / session_id / ".system_generated" / "logs"
    logs_dir.mkdir(parents=True)
    (logs_dir / "transcript.jsonl").write_text(
        json.dumps({"type": "USER_INPUT"}) + "\n"
        + json.dumps({"type": "PLANNER_RESPONSE", "model": "gemini-4-hydrogen-medium"}) + "\n",
        encoding="utf-8",
    )

    assert _mod._extract_effort_from_transcript(str(db_path), session_id) == "medium"

    msg = tmp_path / "COMMIT_EDITMSG"
    msg.write_text(
        "feat(telemetry): test effort\n\nBody.\n\nAgent-Session: agents=orchestrator\n",
        encoding="utf-8",
    )
    assert _mod.update_commit_message(
        str(msg),
        "tokens=10.0K/500",
        tool="antigravity",
        model="gemini-4-hydrogen",
        runtime="antigravity",
        agent_tokens_str="agent-tokens=orchestrator:10.0K/500",
        effort="medium",
    )
    text = msg.read_text(encoding="utf-8")
    assert "model=gemini-4-hydrogen effort=medium tokens=10.0K/500" in text


def test_effort_extraction_for_copilot_claude_and_cline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Copilot: reads reasoningEffort / effort suffix from chatSessions/*.jsonl
    repo = tmp_path / "repo"
    repo.mkdir()
    ws_storage = tmp_path / "vscode_ws" / "abc123"
    chat_dir = ws_storage / "chatSessions"
    chat_dir.mkdir(parents=True)
    (ws_storage / "workspace.json").write_text(json.dumps({"folder": f"file://{repo}"}))
    (chat_dir / "s1.jsonl").write_text(
        json.dumps(
            {
                "metadata": {
                    "promptTokens": 100,
                    "outputTokens": 20,
                    "resolvedModel": "claude-sonnet",
                    "reasoningEffort": "high",
                }
            }
        )
        + "\n",
        encoding="utf-8",
    )
    copilot = _mod.CopilotExtractor()
    copilot.search_dirs = [str(tmp_path / "vscode_ws")]
    c_res = copilot.extract_delta(str(repo), {})
    assert c_res.effort == "high"
    assert c_res.model == "claude-sonnet"

    # Claude Code: reads message.model and effort from ~/.claude/projects/<mangled>/
    fake_home = tmp_path / "home"
    mangled = str(repo).replace("/", "-")
    claude_sess = fake_home / ".claude" / "projects" / mangled / "sess-1"
    claude_sess.mkdir(parents=True)
    (claude_sess / "events.jsonl").write_text(
        json.dumps(
            {
                "effort": "medium",
                "message": {"model": "claude-sonnet-4", "usage": {"input_tokens": 50, "output_tokens": 10}},
            }
        )
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("HOME", str(fake_home))
    cl_res = _mod.ClaudeExtractor().extract_delta(str(repo), {})
    assert cl_res.effort == "medium"
    assert cl_res.model == "claude-sonnet-4"

    # Cline: reads reasoningEffort from session meta JSON
    cline_home = tmp_path / "cline"
    monkeypatch.setenv("CLINE_DATA_DIR", str(cline_home))
    sdir = _make_cline_session(cline_home, "c1", str(repo), [])
    meta_path = sdir / "c1.json"
    meta = json.loads(meta_path.read_text())
    meta["reasoningEffort"] = "low"
    meta_path.write_text(json.dumps(meta))
    (sdir / "c1.messages.json").write_text(
        json.dumps(
            [{"role": "assistant", "metrics": {"inputTokens": 40, "outputTokens": 5}}]
        )
    )
    cline_res = _mod.ClineExtractor().extract_delta(str(repo), {})
    assert cline_res.effort == "low"


def test_extract_task_estimate_single_and_multiple(tmp_path: Path):
    """extract_task_estimate reads ### Effort Estimates from tasks-{branch}.md and sums ranges."""
    build_dir = tmp_path / "artefacts" / "build"
    build_dir.mkdir(parents=True)
    (build_dir / "tasks-repo-cleanup.md").write_text(
        "# Tasks: Cleanup\n\n"
        "### Effort Estimates\n\n"
        "| Task | Agent(s) | Effort |\n"
        "|------|----------|--------|\n"
        "| CLEAN-001 | devops | Small (15–25k tokens) |\n"
        "| CLEAN-002 | python-coder | Medium (30-50k tokens) |\n"
        "| **Total** | | **~45–75k tokens** |\n",
        encoding="utf-8",
    )

    single = _mod.extract_task_estimate(
        str(tmp_path),
        "chore: cleanup\n\nBody.\n\nTasks: CLEAN-001\n",
        branch="chore/repo-cleanup",
    )
    assert single == "15-25k"

    multi = _mod.extract_task_estimate(
        str(tmp_path),
        "chore: cleanup\n\nBody.\n\nTasks: CLEAN-001, CLEAN-002\n",
        branch="chore/repo-cleanup",
    )
    assert multi == "45-75k"

    missing = _mod.extract_task_estimate(
        str(tmp_path),
        "chore: cleanup\n\nBody.\n\nTasks: CLEAN-999\n",
        branch="chore/repo-cleanup",
    )
    assert missing is None


def test_update_commit_message_sets_est_without_overwriting(tmp_path: Path):
    """update_commit_message injects est= when absent and preserves an explicit value."""
    msg = tmp_path / "msg.txt"
    msg.write_text(
        "chore: cleanup\n\nBody.\n\nAgent-Session: agents=python-coder dispatch=orchestrator\n",
        encoding="utf-8",
    )
    _mod.update_commit_message(str(msg), "tokens=10K/2K", est_str="15-25k")
    text = msg.read_text(encoding="utf-8")
    assert "est=15-25k" in text

    _mod.update_commit_message(str(msg), "tokens=12K/3K", est_str="99-100k")
    text = msg.read_text(encoding="utf-8")
    assert "est=15-25k" in text
    assert "est=99-100k" not in text


def test_antigravity_find_active_session_ignores_empty_wal_mtime(tmp_path: Path):
    """A stale DB with a fresh 0-byte -wal file must not outrank a newer active DB."""
    import os
    import sqlite3

    conv_dir = tmp_path / "conversations"
    conv_dir.mkdir()
    repo = str(tmp_path / "repo")
    marker = f"file://{repo}".encode("utf-8")

    def _make_db(name: str, mtime: float) -> Path:
        db = conv_dir / name
        conn = sqlite3.connect(str(db))
        conn.execute("CREATE TABLE trajectory_metadata_blob (id TEXT PRIMARY KEY, data BLOB)")
        conn.execute("INSERT INTO trajectory_metadata_blob VALUES ('main', ?)", (marker,))
        conn.commit()
        conn.close()
        os.utime(db, (mtime, mtime))
        return db

    stale = _make_db("stale.db", 1_700_000_000)
    active = _make_db("active.db", 1_700_010_000)
    # Create a 0-byte -wal file on the stale DB with a newer mtime
    stale_wal = conv_dir / "stale.db-wal"
    stale_wal.write_bytes(b"")
    os.utime(stale_wal, (1_700_020_000, 1_700_020_000))

    ext = _mod.AntigravityExtractor()
    ext.search_dirs = [str(conv_dir)]
    found = ext.find_active_session(repo)
    assert found is not None
    assert found[0] == str(active)
    assert stale.exists()
