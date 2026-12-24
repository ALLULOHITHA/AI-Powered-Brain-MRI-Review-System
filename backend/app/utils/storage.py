"""Lightweight JSON-backed persistence for analyzed scans (no external DB required)."""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any, Optional

from app.config import SCANS_DB_PATH

_LOCK = threading.Lock()


def _load_all_unlocked() -> dict[str, dict[str, Any]]:
    if not SCANS_DB_PATH.exists():
        return {}
    try:
        data = json.loads(SCANS_DB_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_all_unlocked(data: dict[str, dict[str, Any]]) -> None:
    SCANS_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = Path(str(SCANS_DB_PATH) + ".tmp")
    tmp_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    tmp_path.replace(SCANS_DB_PATH)


def list_scans() -> list[dict[str, Any]]:
    with _LOCK:
        records = list(_load_all_unlocked().values())
    records.sort(key=lambda r: r.get("created_at", ""), reverse=True)
    return records


def get_scan(scan_id: str) -> Optional[dict[str, Any]]:
    with _LOCK:
        return _load_all_unlocked().get(scan_id)


def upsert_scan(record: dict[str, Any]) -> dict[str, Any]:
    with _LOCK:
        data = _load_all_unlocked()
        data[record["scan_id"]] = record
        _save_all_unlocked(data)
    return record


def delete_scan(scan_id: str) -> bool:
    with _LOCK:
        data = _load_all_unlocked()
        if scan_id not in data:
            return False
        del data[scan_id]
        _save_all_unlocked(data)
    return True
