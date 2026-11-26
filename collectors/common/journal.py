"""Bitácora de recolección, cola de verificación manual y control de idempotencia.

Archivos generados en `logs/`:
  - collect.log      : una línea JSON por intento (hora, fuente, sorteo, resultado, ms)
  - alerts.json      : cola de revisión manual (nunca se publica sola)
  - state.json       : último id publicado por juego (clave de idempotencia)

Regla del proyecto: si las dos fuentes no coinciden, el lote NO se publica y entra
en alerts.json. Nunca se sobrescribe una fuente con otra.
"""

from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LOGS = ROOT / "logs"


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _ensure() -> None:
    LOGS.mkdir(parents=True, exist_ok=True)


def log(event: str, **fields) -> None:
    """Escribe una línea JSON en collect.log."""
    _ensure()
    payload = {"ts": _now(), "event": event, **fields}
    with open(LOGS / "collect.log", "a", encoding="utf-8") as fh:
        fh.write(json.dumps(payload, ensure_ascii=False) + "\n")


def alert(kind: str, key: str, detail: dict) -> None:
    """Añade una entrada a la cola de revisión manual."""
    _ensure()
    path = LOGS / "alerts.json"
    data = []
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            data = []
    # evita duplicados exactos
    for item in data:
        if item["kind"] == kind and item["key"] == key:
            return
    data.append({"ts": _now(), "kind": kind, "key": key, "detail": detail, "status": "pending"})
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    log("alert", kind=kind, key=key)


def load_state() -> dict:
    _ensure()
    path = LOGS / "state.json"
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {}
    return {}


def save_state(state: dict) -> None:
    _ensure()
    (LOGS / "state.json").write_text(
        json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def is_new(game: str, draw_id: str) -> bool:
    """Clave de idempotencia: juego + número de sorteo/concurso."""
    state = load_state()
    return state.get(game) != str(draw_id)


def mark_published(game: str, draw_id: str) -> None:
    state = load_state()
    state[game] = str(draw_id)
    save_state(state)
    log("published", game=game, draw=draw_id)


def timer() -> float:
    return time.time()
