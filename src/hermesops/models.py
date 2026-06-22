from __future__ import annotations

import json
from pathlib import Path
from typing import Any


JsonObject = dict[str, Any]


def load_json_object(path: str | Path) -> JsonObject:
    source = Path(path)
    try:
        data = json.loads(source.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ValueError(f"file not found: {source}") from exc
    except IsADirectoryError as exc:
        raise ValueError(f"path is a directory: {source}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid JSON in {source}: {exc.msg}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"JSON root must be an object: {source}")
    return data


def canonical_json(data: JsonObject) -> str:
    return json.dumps(data, ensure_ascii=True, indent=2, sort_keys=True) + "\n"
