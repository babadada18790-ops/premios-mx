"""Fechas corregidas a mano (pin): la fuente trae fechas erroneas y las
volveria a escribir en cada recoleccion si no se fijan aqui.

Archivo: data/lottery/fechas_corregidas.json
  {juego: {concurso: {"fecha": "AAAA-MM-DD", ...}}}

Quien lo aplica, siempre DESPUES de fusionar con la fuente y ANTES de
escribir el JSON:
  - sites/lottery/build.py (cargar): el build nunca publica la fecha mala
    aunque el JSON del historial la traiga.
  - collectors/lottery/backfill.py, backfill_years.py, collect.py, catchup.py:
    la fusion nunca sobrescribe la fecha fijada.

Para anadir una correccion: editar fechas_corregidas.json con fecha, motivo
y fuente. Nunca editar la fecha solo en el historial.
"""

from __future__ import annotations

import json
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_ROOT = _HERE.parents[1]
_PIN_PATH = _ROOT / "data" / "lottery" / "fechas_corregidas.json"


def cargar_pins() -> dict:
    if not _PIN_PATH.exists():
        return {}
    datos = json.loads(_PIN_PATH.read_text(encoding="utf-8"))
    return {j: {str(c): v["fecha"] for c, v in concursos.items()}
            for j, concursos in datos.items() if isinstance(concursos, dict)}


def aplicar_pins(historial: list[dict], juego: str, pins: dict | None = None) -> list[dict]:
    """Fuerza la fecha fijada en los concursos pinneados (in situ)."""
    fijadas = (pins if pins is not None else cargar_pins()).get(juego, {})
    if not fijadas:
        return historial
    for registro in historial:
        fecha = fijadas.get(str(registro.get("concurso")))
        if fecha:
            registro["fecha"] = fecha
    return historial
