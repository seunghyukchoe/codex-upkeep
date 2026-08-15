#!/usr/bin/env python3
"""Shared, standard-library-only helpers for Codex recall archives."""

from __future__ import annotations

import csv
import hashlib
import json
import os
import re
import sqlite3
from collections import Counter
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path
from typing import Any

try:
    import tomllib
except ImportError:  # pragma: no cover - Python 3.10 fallback
    tomllib = None


ARCHIVE_VERSION = "codex-recall-archive.v1"
MAX_PARSE_LINE = 4 * 1024 * 1024
MAX_REQUESTS = 10
MAX_OUTCOMES = 8
MAX_PATHS = 24

SECRET_PATTERNS = [
    re.compile(r"\bsk-[A-Za-z0-9_-]{12,}\b"),
    re.compile(r"\b(?:ghp|github_pat)_[A-Za-z0-9_]{12,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{12,}\b"),
    re.compile(r"\bAIza[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"(?i)\b(bearer\s+)[A-Za-z0-9._~+/=-]{12,}"),
    re.compile(
        r"(?i)\b(api[_-]?key|access[_-]?token|refresh[_-]?token|password|secret)"
        r"\s*[:=]\s*[^\s,;]+"
    ),
    re.compile(r"(?i)([?&](?:token|key|secret|signature)=)[^&\s]+"),
]

NOISE_PREFIXES = (
    "<recommended_plugins>",
    "# AGENTS.md instructions",
    "<environment_context>",
    "<app-context>",
    "<skills_instructions>",
    "<permissions instructions>",
)

POSIX_PATH_RE = re.compile(r"/(?:Users|home|private|tmp|var|opt)/[^\s\]\[\)\(\}\{<>\"']+")
WINDOWS_PATH_RE = re.compile(r"[A-Za-z]:\\[^\s\]\[\)\(\}\{<>\"']+")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def canonical_json(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode()


def redact_text(value: object, limit: int = 1600) -> str:
    if not isinstance(value, str):
        return ""
    text = value.replace("\x00", " ")
    for pattern in SECRET_PATTERNS:
        text = pattern.sub(lambda match: (match.group(1) if match.lastindex else "") + "[REDACTED]", text)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > limit:
        text = text[: limit - 1].rstrip() + "…"
    return text


def unique_append(items: list[str], seen: set[str], value: str, limit: int) -> None:
    cleaned = redact_text(value, limit)
    if cleaned and cleaned not in seen:
        seen.add(cleaned)
        items.append(cleaned)


def resolve_codex_home(value: str | None = None) -> Path:
    raw = value or os.environ.get("CODEX_HOME") or str(Path.home() / ".codex")
    return Path(raw).expanduser().resolve()


def resolve_sqlite_home(codex_home: Path) -> Path:
    env_home = os.environ.get("CODEX_SQLITE_HOME")
    config_home: str | None = None
    config_path = codex_home / "config.toml"
    if tomllib is not None and config_path.is_file():
        try:
            config = tomllib.loads(config_path.read_text(encoding="utf-8"))
            raw = config.get("sqlite_home")
            if isinstance(raw, str) and raw.strip():
                config_home = raw
        except (OSError, ValueError):
            pass
    raw = config_home or env_home
    return Path(raw).expanduser().resolve() if raw else codex_home


def resolve_state_db(codex_home: Path) -> Path:
    sqlite_home = resolve_sqlite_home(codex_home)
    candidates = [path for path in sqlite_home.glob("state_*.sqlite") if path.is_file()]
    if not candidates:
        fallback = codex_home / "state_5.sqlite"
        if fallback.is_file():
            return fallback
        raise FileNotFoundError(f"No state_*.sqlite found under {sqlite_home}")

    def rank(path: Path) -> tuple[int, int]:
        match = re.search(r"state_(\d+)\.sqlite$", path.name)
        return (int(match.group(1)) if match else -1, path.stat().st_mtime_ns)

    return max(candidates, key=rank)


def connect_readonly(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    return connection


def validate_month(value: str) -> str:
    if not re.fullmatch(r"\d{4}-(?:0[1-9]|1[0-2])", value):
        raise ValueError("month must use YYYY-MM")
    return value


def row_value(row: sqlite3.Row, key: str, default: Any = "") -> Any:
    try:
        value = row[key]
    except IndexError:
        return default
    return value if value is not None else default


def classify_thread(row: sqlite3.Row) -> str:
    source = str(row_value(row, "source"))
    thread_source = str(row_value(row, "thread_source"))
    if thread_source == "subagent" or source.startswith('{"subagent"'):
        return "subagent"
    if thread_source == "automation":
        return "automation"
    title = str(row_value(row, "title")).lstrip()
    cwd = str(row_value(row, "cwd"))
    if (
        title.startswith("You are a memory extractor")
        or title.startswith("# Instructions (read first)")
        or title.startswith("Reply with exactly")
        or "/Open Design.app/Contents/Resources/app/prebundled" in cwd
        or "/Application Support/Open Design/namespaces/" in cwd
        or cwd.startswith("/private/tmp/open-design-")
    ):
        return "internal"
    return "primary"


def local_day(epoch: int | None) -> str:
    return datetime.fromtimestamp(epoch).strftime("%Y-%m-%d") if epoch else "unknown"


def project_label(cwd: str) -> str:
    return Path(cwd).name or cwd or "Unknown project"


def safe_slug(value: str, fallback: str = "project") -> str:
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", value).strip("-").lower()
    return slug or fallback


def table_exists(connection: sqlite3.Connection, name: str) -> bool:
    return (
        connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone()
        is not None
    )


def read_month_threads(connection: sqlite3.Connection, month: str) -> list[sqlite3.Row]:
    validate_month(month)
    return connection.execute(
        "SELECT * FROM threads "
        "WHERE strftime('%Y-%m', created_at, 'unixepoch', 'localtime')=? "
        "ORDER BY created_at, id",
        (month,),
    ).fetchall()


def parent_edges(connection: sqlite3.Connection) -> dict[str, str]:
    if not table_exists(connection, "thread_spawn_edges"):
        return {}
    return {
        row["child_thread_id"]: row["parent_thread_id"]
        for row in connection.execute("SELECT parent_thread_id, child_thread_id FROM thread_spawn_edges")
    }


def extract_rollout(path: Path) -> dict[str, Any]:
    requests: list[str] = []
    outcomes: list[str] = []
    paths: list[str] = []
    request_seen: set[str] = set()
    outcome_seen: set[str] = set()
    path_seen: set[str] = set()
    tools: Counter[str] = Counter()
    digest = hashlib.sha256()
    parsed_lines = 0
    skipped_large_lines = 0
    invalid_lines = 0

    with path.open("rb") as handle:
        for raw in handle:
            digest.update(raw)
            if len(raw) > MAX_PARSE_LINE:
                skipped_large_lines += 1
                continue
            if not any(marker in raw for marker in (b'"response_item"', b'"event_msg"')):
                continue
            try:
                event = json.loads(raw)
            except (json.JSONDecodeError, UnicodeDecodeError):
                invalid_lines += 1
                continue
            parsed_lines += 1
            payload = event.get("payload") or {}
            if event.get("type") == "response_item":
                payload_type = payload.get("type")
                if payload_type == "message" and payload.get("role") == "user":
                    for content in payload.get("content") or []:
                        if content.get("type") != "input_text":
                            continue
                        text = content.get("text") or content.get("input_text") or ""
                        if text.lstrip().startswith(NOISE_PREFIXES):
                            continue
                        unique_append(requests, request_seen, text, 1200)
                elif payload_type in {"function_call", "custom_tool_call"}:
                    tools[str(payload.get("name") or payload.get("namespace") or "unknown")] += 1
                    arguments = payload.get("arguments") or payload.get("input") or ""
                    if isinstance(arguments, str):
                        for pattern in (POSIX_PATH_RE, WINDOWS_PATH_RE):
                            for found in pattern.findall(arguments):
                                unique_append(paths, path_seen, found.rstrip(".,:;"), 500)
                elif payload_type == "message" and payload.get("role") == "assistant":
                    for content in payload.get("content") or []:
                        text = content.get("text") or content.get("output_text") or ""
                        if isinstance(text, str):
                            for pattern in (POSIX_PATH_RE, WINDOWS_PATH_RE):
                                for found in pattern.findall(text):
                                    unique_append(paths, path_seen, found.rstrip(".,:;"), 500)
            if event.get("type") == "event_msg" and payload.get("type") == "task_complete":
                unique_append(outcomes, outcome_seen, payload.get("last_agent_message") or "", 1800)

    return {
        "requests": requests[-MAX_REQUESTS:],
        "outcomes": outcomes[-MAX_OUTCOMES:],
        "paths": paths[:MAX_PATHS],
        "tools": dict(tools.most_common(20)),
        "sha256": digest.hexdigest(),
        "parsed_lines": parsed_lines,
        "skipped_large_lines": skipped_large_lines,
        "invalid_lines": invalid_lines,
    }


def load_manifest(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle, delimiter="\t"))
    required = {
        "thread_id",
        "day",
        "category",
        "archived",
        "rollout_exists",
        "size_bytes",
        "sha256",
        "rollout_path",
    }
    if not rows or not required.issubset(rows[0]):
        raise ValueError("manifest is empty or has an unsupported schema")
    ids = [row["thread_id"] for row in rows]
    if len(ids) != len(set(ids)):
        raise ValueError("manifest contains duplicate thread IDs")
    return rows


def human_bytes(value: int) -> str:
    units = ("B", "KiB", "MiB", "GiB", "TiB")
    amount = float(value)
    for unit in units:
        if amount < 1024 or unit == units[-1]:
            return f"{amount:.2f} {unit}"
        amount /= 1024
    return f"{value} B"


def walk_stats(root: Path) -> tuple[int, int]:
    count = 0
    size = 0
    if not root.exists():
        return count, size
    for directory, _, files in os.walk(root):
        for name in files:
            path = Path(directory) / name
            try:
                stat = path.stat()
            except OSError:
                continue
            count += 1
            size += stat.st_size
    return count, size


def write_json(path: Path, value: Any) -> None:
    path.write_bytes(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True).encode() + b"\n")


def batched(values: list[str], size: int) -> Iterable[list[str]]:
    for index in range(0, len(values), size):
        yield values[index : index + size]
