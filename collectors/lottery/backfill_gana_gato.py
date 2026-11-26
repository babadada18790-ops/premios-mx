"""Backfill P1-9: Gana Gato, 297 sorteos (2796-3092).

Relee cada pagina individual /gana_gato/sorteo/<N> de la fuente de contraste
y anade a cada registro de data/lottery/historial/gana_gato.json su tabla de
premios por sorteo (premios_detalle: 7 filas con lugar, aciertos, ganadores
y premio individual). Los numeros ya estan completos en el archivo (8 por
sorteo); aqui se verifican contra la pagina individual y NO se sobrescriben:
si no coinciden, el sorteo se salta y queda en la lista de omitidos.

Reglas:
  - Solo toca gana_gato.json (y actual/gana_gato.json, copia del sorteo 3092).
  - Nunca inventa cifras: sin tabla de 7 filas o sin 8 numeros, se salta.
  - No toca fechas guardadas ni los pins de fechas_corregidas.json (Melate).
  - Pausa de 1 s entre paginas para no martillar la fuente.

Uso:
    python3 collectors/lottery/backfill_gana_gato.py
    python3 collectors/lottery/backfill_gana_gato.py --pausa 1.5 --solo 3092,3091
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[0]))

from sources import crosscheck  # noqa: E402

DATA = ROOT / "data" / "lottery"
RUTA = DATA / "historial" / "gana_gato.json"
RUTA_ACTUAL = DATA / "actual" / "gana_gato.json"
RESUMEN = ROOT / "logs" / "backfill_gana_gato.json"


def _escribir(ruta: Path, payload) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def recolectar(pausa: float = 1.0, solo: set[str] | None = None) -> dict:
    historial = json.loads(RUTA.read_text(encoding="utf-8"))
    resumen: dict = {
        "total": len(historial),
        "completados": [],
        "omitidos": [],
        "discrepancias_fecha": [],
        "discrepancias_numero": [],
    }
    for registro in historial:
        concurso = str(registro.get("concurso") or "")
        if solo is not None and concurso not in solo:
            continue
        try:
            sorteado = crosscheck.fetch_sorteo("gana_gato", concurso)
        except Exception as exc:  # noqa: BLE001
            resumen["omitidos"].append({"concurso": concurso, "motivo": str(exc)})
            time.sleep(pausa)
            continue
        if str(sorteado.get("concurso") or "") != concurso:
            resumen["omitidos"].append({
                "concurso": concurso,
                "motivo": f"la pagina devolvio el sorteo {sorteado.get('concurso')}",
            })
            time.sleep(pausa)
            continue
        if list(sorteado.get("numeros") or []) != list(registro.get("numeros") or []):
            resumen["discrepancias_numero"].append({
                "concurso": concurso,
                "guardados": list(registro.get("numeros") or []),
                "fuente": list(sorteado.get("numeros") or []),
            })
            resumen["omitidos"].append({
                "concurso": concurso,
                "motivo": "numeros distintos entre el archivo y la pagina individual; no se sobrescriben",
            })
            time.sleep(pausa)
            continue
        fecha_fuente = (sorteado.get("fecha") or "")[:10]
        fecha_guardada = (registro.get("fecha") or "")[:10]
        if fecha_fuente and fecha_guardada and fecha_fuente != fecha_guardada:
            resumen["discrepancias_fecha"].append({
                "concurso": concurso,
                "guardada": fecha_guardada,
                "fuente": fecha_fuente,
            })
        registro["premios_detalle"] = sorteado["premios_detalle"]
        resumen["completados"].append(concurso)
        if len(resumen["completados"]) % 25 == 0:
            _escribir(RESUMEN, {**resumen, "en_curso": True})
        time.sleep(pausa)

    if solo is None:
        _escribir(RUTA, historial)
        actual = json.loads(RUTA_ACTUAL.read_text(encoding="utf-8")) if RUTA_ACTUAL.exists() else {}
        top = next((r for r in historial if str(r.get("concurso")) == str(actual.get("concurso"))), None)
        if top is not None:
            _escribir(RUTA_ACTUAL, top)
    resumen["en_curso"] = False
    _escribir(RESUMEN, resumen)
    return resumen


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--pausa", type=float, default=1.0)
    ap.add_argument("--solo", default="", help="concursos separados por coma (prueba)")
    args = ap.parse_args()
    solo = {c.strip() for c in args.solo.split(",") if c.strip()} or None
    print(json.dumps(recolectar(args.pausa, solo), ensure_ascii=False, indent=2))
