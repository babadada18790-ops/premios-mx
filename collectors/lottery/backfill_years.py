"""Relleno histórico por año desde el archivo del agregador de contraste.

El sitio de contraste publica una página por año (`/{slug}/historico/{AAAA}`).
Este script las recorre y fusiona lo que falta en `data/lottery/historial/*.json`
sin tocar los registros que ya existen (bolsa, edición, verificación, fuentes).

Regla del proyecto: lo que entra por aquí queda marcado con fuente "contraste" y
`verificado: false`; el sello de verificación oficial solo lo pone el cotejo
número por número contra la Mascarilla.

Uso:
    python3 collectors/lottery/backfill_years.py --juego melate --desde 2010
    python3 collectors/lottery/backfill_years.py --todos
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

from common import journal  # noqa: E402
from pinned import aplicar_pins  # noqa: E402
from sources import crosscheck  # noqa: E402

DATA = ROOT / "data" / "lottery" / "historial"

# Rango objetivo por juego (P2 del encargo del 2026-11-25).
# Melate empieza en 2008 (el sorteo mas antiguo del archivo, 2117, es de
# 2008-03-19): con 2010 el hueco 2118-2303 (2008-2009) quedaba fuera del
# rango y ningun backfill lo tocaba jamas.
OBJETIVO = {
    "melate": 2008,
    "melate_retro": 2010,
    "revancha": 2010,
    "revanchita": 2010,
    "chispazo": 2025,
    "tris": 2025,
    "gana_gato": 2025,
}

PAUSA = 1.2  # segundos entre peticiones: no conviene martillar la fuente


def anio_de(registro: dict) -> int:
    fecha = registro.get("fecha") or ""
    try:
        return int(fecha[:4])
    except ValueError:
        return 0


def fusionar(juego: str, filas: list[dict], previas: list[dict]) -> tuple[list[dict], int]:
    por_concurso = {str(d["concurso"]): d for d in previas}
    nuevas = 0
    for fila in filas:
        clave = str(fila["concurso"])
        actual = por_concurso.get(clave)
        if actual is None:
            nuevas += 1
            por_concurso[clave] = {
                "concurso": clave,
                "fecha": fila.get("fecha", ""),
                "numeros": fila.get("numeros", []),
                "adicional": fila.get("adicional"),
                "edicion": "",
                "fuentes": ["contraste"],
                "verificado": False,
            }
            continue
        # Nunca se sobrescribe lo ya publicado; solo se completa lo vacío.
        if not actual.get("fecha") and fila.get("fecha"):
            actual["fecha"] = fila["fecha"]
        if not actual.get("numeros") and fila.get("numeros"):
            actual["numeros"] = fila["numeros"]
    ordenado = sorted(por_concurso.values(), key=lambda d: int(d["concurso"]), reverse=True)
    # Fechas corregidas a mano (ver pinned.py): la fusion nunca las repone.
    aplicar_pins(ordenado, juego)
    return ordenado, nuevas


def rellenar(juego: str, desde: int, anios: list[int] | None = None) -> dict:
    path = DATA / f"{juego}.json"
    previas = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    anios_previos = {anio_de(d) for d in previas}
    hasta = max(anios_previos) if anios_previos else 2026
    # Causa 2 del hueco (2026-11-26): antes solo se consultaban los anos
    # AUSENTES por completo en el archivo. Un ano parcialmente presente
    # (Tris/Chispazo 2025 y 2026 ya tenian 500 sorteos cada uno) se saltaba
    # entero, asi que el hueco dentro del ano no se rellenaba nunca. Ahora
    # se recorren TODOS los anos del rango; fusionar() solo anade lo que
    # falta y nunca sobrescribe lo ya publicado, asi que es idempotente.
    if anios is not None:
        faltantes = sorted(anios)
    else:
        faltantes = list(range(desde, hasta + 1))

    detalle = []
    total_nuevas = 0
    for anio in faltantes:
        try:
            # Paginado (?page=N, 500 filas por pagina): sin esto cada ano
            # solo aportaba sus 500 sorteos mas recientes (causa 1).
            filas = crosscheck.fetch_historico_anio(juego, anio)
        except Exception as exc:  # noqa: BLE001
            detalle.append({"anio": anio, "ok": False, "error": str(exc)[:120]})
            time.sleep(PAUSA)
            continue
        con_fecha = [f for f in filas if f.get("fecha", "").startswith(str(anio))]
        previas, nuevas = fusionar(juego, con_fecha, previas)
        total_nuevas += nuevas
        detalle.append({"anio": anio, "ok": True, "filas": len(con_fecha), "nuevas": nuevas})
        time.sleep(PAUSA)

    path.write_text(json.dumps(previas, ensure_ascii=False, indent=1), encoding="utf-8")
    orden = [d for d in previas if d.get("fecha")]
    resumen = {
        "juego": juego,
        "ok": True,
        "sorteos": len(previas),
        "nuevas": total_nuevas,
        "desde": min((d["fecha"] for d in orden), default=""),
        "hasta": max((d["fecha"] for d in orden), default=""),
        "anios_consultados": detalle,
    }
    journal.log("backfill_years", **{k: v for k, v in resumen.items() if k != "anios_consultados"})
    return resumen


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--juego", default="")
    ap.add_argument("--todos", action="store_true")
    ap.add_argument("--desde", type=int, default=0)
    ap.add_argument("--anios", default="", help="anos concretos, p. ej. 2008,2009")
    args = ap.parse_args()

    juegos = list(OBJETIVO) if args.todos or not args.juego else [args.juego]
    anios = [int(a) for a in args.anios.split(",") if a.strip()] or None
    salida = []
    for juego in juegos:
        desde = args.desde or OBJETIVO.get(juego, 2010)
        salida.append(rellenar(juego, desde, anios))
    print(json.dumps(salida, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
