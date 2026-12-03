"""Streaming helpers for large JSON arrays.

The GPS files are hundreds of MB each. Use iter_json_array() to inspect or
sample without loading the whole file into memory.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterator


def iter_json_array(path: str | Path, limit: int | None = None, chunk_size: int = 262_144) -> Iterator[dict[str, Any]]:
    decoder = json.JSONDecoder()
    buffer = ""
    started = False
    count = 0
    with open(path, "r", encoding="utf-8-sig") as file:
        while True:
            chunk = file.read(chunk_size)
            if not chunk and not buffer.strip():
                break
            buffer += chunk
            if not started:
                idx = buffer.find("[")
                if idx < 0:
                    if not chunk:
                        break
                    continue
                buffer = buffer[idx + 1 :]
                started = True
            while True:
                if limit is not None and count >= limit:
                    return
                buffer = buffer.lstrip()
                if buffer.startswith(","):
                    buffer = buffer[1:].lstrip()
                if buffer.startswith("]"):
                    return
                try:
                    obj, end = decoder.raw_decode(buffer)
                except json.JSONDecodeError:
                    break
                yield obj
                count += 1
                buffer = buffer[end:]
            if not chunk:
                break


def load_json(path: str | Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def write_json(path: str | Path, data: Any) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
