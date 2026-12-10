"""Bounded parsing for local profile files; no Qt dependency."""

from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

MAX_PROFILE_BYTES = 5_000_000
PROFILE_BUCKETS = ("main", "played", "practice", "avoid")


def clean_name(value: object, fallback: str = "") -> str:
    source = unicodedata.normalize("NFC", value[:512]) if isinstance(value, str) else ""
    source = "".join(char for char in source if char.isalnum() or char == " " or unicodedata.category(char).startswith("M"))
    return " ".join(source.split())[:64].strip() or fallback


def clean_keys(value: object, limit: int = 512) -> list[str]:
    if not isinstance(value, list):
        return []
    return sorted({key for key in value[:limit] if isinstance(key, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,100}", key)})


def read_profile_file(path: Path) -> dict:
    def reject_constant(_value: str) -> None:
        raise ValueError("Invalid JSON number")

    try:
        with path.open("rb") as stream:
            body = stream.read(MAX_PROFILE_BYTES + 1)
        if len(body) > MAX_PROFILE_BYTES:
            return {}
        payload = json.loads(body.decode("utf-8"), parse_constant=reject_constant)
        return payload if isinstance(payload, dict) else {}
    except (OSError, ValueError, RecursionError):
        return {}


def profile_rows(payload: object, fallback_name: str = "Nuevo perfil") -> list[dict]:
    rows = payload.get("profiles", []) if isinstance(payload, dict) else []
    if not isinstance(rows, list):
        return []
    result, seen = [], set()
    for index, raw in enumerate(rows[:100]):
        if not isinstance(raw, dict):
            continue
        raw_id = raw.get("id")
        profile_id = re.sub(r"[^A-Za-z0-9_.-]", "_", raw_id[:80]) if isinstance(raw_id, str) else ""
        if not profile_id or profile_id in seen or profile_id in ("__proto__", "prototype", "constructor"):
            profile_id = f"profile_import_{index}"
            while profile_id in seen:
                profile_id += "_"
        seen.add(profile_id)
        games = raw.get("games") if isinstance(raw.get("games"), dict) else {}
        overwatch = games.get("overwatch") if isinstance(games.get("overwatch"), dict) else {}
        groups = raw.get("heroes") if isinstance(raw.get("heroes"), dict) else overwatch.get("heroes", {})
        groups = groups if isinstance(groups, dict) else {}
        result.append({
            "id": profile_id,
            "name": clean_name(raw.get("name"), fallback_name),
            "heroes": {bucket: clean_keys(groups.get(bucket), 256) for bucket in PROFILE_BUCKETS},
            "games": games,
        })
    return result
