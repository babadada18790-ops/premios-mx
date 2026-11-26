"""Relleno histórico (backfill).

Baja el archivo completo por juego y lo deja en data/lottery/historial/<juego>.json.
Sirve para el arranque en frío: Melate Retro debe llegar hasta 2010-06 (1,689 sorteos
según el benchmark), Melate 3–5 años, Tris y Chispazo 1–2 años.

Uso:
    python3 collectors/lottery/backfill.py                # todos los juegos
    python3 collectors/lottery/backfill.py --juego tris
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[0]))

from common import journal  # noqa: E402
from pinned import aplicar_pins  # noqa: E402
from sources import crosscheck  # noqa: E402

DATA = ROOT / "data" / "lottery"

# objetivo de relleno por juego (según §5.1 de la especificación)
OBJETIVO = {
    "melate": "3–5 años",
    "melate_retro": "hasta 2010-06 (1,689 sorteos)",
    "chispazo": "1–2 años",
    "tris": "1–2 años",
    "revancha": "3–5 años",
    "revanchita": "3–5 años",
    "gana_gato": "últimos 2 años",
}


def backfill(juego: str) -> dict:
    try:
        filas = crosscheck.fetch_historico(juego)
    except Exception as exc:  # noqa: BLE001
        journal.log("backfill", juego=juego, ok=False, error=str(exc))
        return {"juego": juego, "ok": False, "error": str(exc)}

    path = DATA / "historial" / f"{juego}.json"
    previas = []
    if path.exists():
        previas = json.loads(path.read_text(encoding="utf-8"))

    por_concurso = {str(d["concurso"]): d for d in previas}
    nuevas = 0
    for d in filas:
        clave = str(d["concurso"])
        if clave not in por_concurso:
            nuevas += 1
        registro = por_concurso.setdefault(clave, {})
        registro.update({
            "concurso": clave,
            "fecha": d.get("fecha", registro.get("fecha", "")),
            "numeros": d.get("numeros", registro.get("numeros", [])),
            "adicional": d.get("adicional", registro.get("adicional")),
            "edicion": registro.get("edicion", ""),
            "fuentes": registro.get("fuentes", ["contraste"]),
            "verificado": registro.get("verificado", False),
        })

    ordenado = sorted(por_concurso.values(), key=lambda d: int(d["concurso"]), reverse=True)
    # Fechas corregidas a mano: este backfill reescribe `fecha` con el valor de
    # la fuente; el pin se aplica despues para que la fecha mala no vuelva.
    aplicar_pins(ordenado, juego)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(ordenado, ensure_ascii=False, indent=2), encoding="utf-8")

    primero, ultimo = (ordenado[-1], ordenado[0]) if ordenado else ({}, {})
    resumen = {
        "juego": juego,
        "ok": True,
        "sorteos": len(ordenado),
        "nuevos": nuevas,
        "desde": primero.get("fecha", ""),
        "hasta": ultimo.get("fecha", ""),
        "objetivo": OBJETIVO.get(juego, ""),
    }
    journal.log("backfill", **resumen)
    return resumen


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--juego", default="", help="melate | tris | chispazo | melate_retro | ...")
    args = ap.parse_args()
    juegos = [args.juego] if args.juego else list(OBJETIVO)
    salida = [backfill(j) for j in juegos]
    print(json.dumps(salida, ensure_ascii=False, indent=2))
