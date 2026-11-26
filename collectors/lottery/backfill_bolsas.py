"""Serie histórica de la bolsa, sorteo por sorteo.

La fuente nunca publica "la bolsa que se jugaba en el sorteo N". Publica la cifra
que pasa al sorteo SIGUIENTE, en dos sitios:

  · /bolsa-acumulada   -> columna "Bolsa para el siguiente" (8 filas por juego)
  · /<juego>/sorteo/N  -> "la bolsa acumulada para el sorteo N+1 fue de $X"

Este script junta ambas fuentes, convierte la cifra a "bolsa jugada en el sorteo N"
(es decir, la que la fuente publicó junto al sorteo N-1) y la escribe en
data/lottery/historial/<juego>.json con tres campos nuevos:

  bolsa            lo que se jugaba en ese sorteo
  bolsa_siguiente  lo que pasa al sorteo siguiente
  hubo_ganador     true/false, o null si la fuente no lo dice

Reglas:
  · No se estima nada: sin cifra publicada no se escribe el campo.
  · Si la tabla y la ficha del sorteo dan cifras distintas para el mismo sorteo,
    ese valor NO se escribe y se reporta como conflicto.
  · Solo se tocan esos tres campos: números, fechas y fuentes quedan intactos.

Uso:
    python3 collectors/lottery/backfill_bolsas.py                 # los cuatro juegos
    python3 collectors/lottery/backfill_bolsas.py --minimo 12
    python3 collectors/lottery/backfill_bolsas.py --juego melate --dry-run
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
from sources import crosscheck  # noqa: E402

DATA = ROOT / "data" / "lottery"
JUEGOS = ["melate", "melate_retro", "revancha", "revanchita"]
PAUSA = 1.2


def _num(valor: str) -> float | None:
    """'$30,100,000.00' -> 30100000.0 (None si no se puede leer)."""
    limpio = str(valor or "").replace("$", "").replace(",", "").strip()
    try:
        return float(limpio)
    except ValueError:
        return None


def evidencias(juego: str, filas: list[dict]) -> dict:
    """Cifras de la tabla, ya convertidas a 'bolsa jugada en el sorteo'.

    Cada fila trae la bolsa que pasa al siguiente, de modo que la fila del sorteo
    N-1 es la que dice cuánto se jugaba en el sorteo N. Solo se acepta el salto
    cuando los concursos son consecutivos: si la fuente salta un sorteo, la cifra
    no se puede atribuir y se descarta.
    """
    bolsa: dict[str, tuple[float, str, str]] = {}
    siguiente: dict[str, str] = {}
    destino: dict[str, str] = {}
    ganador: dict[str, bool | None] = {}
    for i, fila in enumerate(filas):
        concurso = int(fila["concurso"])
        siguiente[str(concurso)] = fila["bolsa_siguiente"]
        # La columna se llama "Bolsa para el siguiente": el destino es el
        # concurso inmediato posterior (la fila solo se acepta si es consecutiva).
        destino[str(concurso)] = str(concurso + 1)
        ganador[str(concurso)] = fila["hubo_ganador"]
        if i == 0:
            continue
        anterior = filas[i - 1]
        if int(anterior["concurso"]) != concurso + 1:
            continue
        valor = _num(fila["bolsa_siguiente"])
        if valor is not None:
            # se guarda el importe tal como lo publica la fuente, sin normalizar
            bolsa[str(concurso + 1)] = (valor, fila["bolsa_siguiente"], "tabla")
    return {"bolsa": bolsa, "siguiente": siguiente, "destino": destino, "ganador": ganador}


def completar_con_fichas(juego: str, ev: dict, faltan: list[int], intentos: int = 40) -> list[dict]:
    """Pide fichas sueltas para los sorteos que la tabla corta no cubre.

    La ficha del sorteo N dice cuánto pasa al N+1, así que para saber lo que se
    jugaba en el sorteo C hay que leer la ficha del C-1.
    """
    consultadas = []
    for concurso in sorted(set(faltan), reverse=True):
        if len(consultadas) >= intentos:
            break
        previo = concurso - 1
        if str(concurso) in ev["bolsa"] or previo < 1:
            continue
        try:
            detalle = crosscheck.fetch_sorteo(juego, previo)
        except Exception as exc:  # noqa: BLE001
            consultadas.append({"sorteo": previo, "ok": False, "error": str(exc)[:120]})
            continue
        if str(detalle.get("concurso") or "") not in ("", str(previo)):
            consultadas.append({"sorteo": previo, "ok": False,
                                "error": f"la fuente devolvió el sorteo {detalle.get('concurso')}"})
            continue
        valor = _num(detalle.get("bolsa_siguiente"))
        reportado = str(detalle.get("bolsa_siguiente_concurso") or "")
        if valor is None or (reportado and reportado != str(concurso)):
            consultadas.append({"sorteo": previo, "ok": False,
                                "error": f"la ficha apunta al sorteo {reportado or '?'}"})
            continue
        ev["bolsa"].setdefault(str(concurso), (valor, detalle["bolsa_siguiente"], "ficha"))
        if detalle.get("hubo_ganador") is not None:
            ev["ganador"].setdefault(str(previo), detalle["hubo_ganador"])
        if detalle.get("bolsa_siguiente"):
            ev["siguiente"].setdefault(str(previo), detalle["bolsa_siguiente"])
            if detalle.get("bolsa_siguiente_concurso"):
                ev["destino"][str(previo)] = detalle["bolsa_siguiente_concurso"]
        consultadas.append({"sorteo": previo, "ok": True, "valor": detalle["bolsa_siguiente"]})
        time.sleep(PAUSA)
    return consultadas


def procesar(juego: str, tabla: dict, minimo: int, dry_run: bool) -> dict:
    ruta = DATA / "historial" / f"{juego}.json"
    if not ruta.exists():
        return {"juego": juego, "ok": False, "error": "no existe el historial"}
    historial = json.loads(ruta.read_text(encoding="utf-8"))
    por_concurso = {str(d["concurso"]): d for d in historial}

    filas = tabla.get(juego) or []
    if not filas:
        return {"juego": juego, "ok": False, "error": "la fuente no publica la bolsa de este juego"}
    filas = sorted(filas, key=lambda f: int(f["concurso"]), reverse=True)
    ev = evidencias(juego, filas)

    ultimo = max(int(c) for c in por_concurso)
    faltan = [c for c in range(ultimo, ultimo - max(minimo * 2, 20), -1)
              if str(c) in por_concurso and str(c) not in ev["bolsa"]]
    consultadas = completar_con_fichas(juego, ev, faltan) if faltan else []

    escritos, conflictos, sin_dato = [], [], []
    for concurso, registro in por_concurso.items():
        valor, texto, _fuente = ev["bolsa"].get(concurso, (None, "", ""))
        if valor is None or not texto:
            continue
        # Coherencia: si hay dos evidencias del mismo sorteo deben coincidir.
        otra = ev["siguiente"].get(concurso)
        if otra and _num(otra) is not None:
            propio = _num(otra)
            esperado_siguiente = ev["bolsa"].get(str(int(concurso) + 1), (None, "", ""))[0]
            if esperado_siguiente is not None and abs(propio - esperado_siguiente) > 0.5:
                conflictos.append({"concurso": concurso, "ficha": propio,
                                   "derivada": esperado_siguiente})
                continue
        registro["bolsa"] = texto
        if ev["siguiente"].get(concurso):
            registro["bolsa_siguiente"] = ev["siguiente"][concurso]
            registro["bolsa_siguiente_concurso"] = ev["destino"].get(
                concurso, str(int(concurso) + 1))
        if ev["ganador"].get(concurso) is not None:
            registro["hubo_ganador"] = ev["ganador"][concurso]
        escritos.append(concurso)
    for concurso in por_concurso:
        if concurso not in ev["bolsa"] and int(concurso) >= ultimo - minimo:
            sin_dato.append(concurso)

    if not dry_run and escritos:
        ordenado = sorted(historial, key=lambda d: int(d["concurso"]), reverse=True)
        ruta.write_text(json.dumps(ordenado, ensure_ascii=False, indent=2), encoding="utf-8")

    # Ventana consecutiva más reciente con dato: es la que puede usar el hub.
    ventana, esperado = [], ultimo
    while str(esperado) in ev["bolsa"]:
        ventana.append(esperado)
        esperado -= 1

    resumen = {
        "juego": juego,
        "ok": True,
        "fuente": "resultados.melate-e.com",
        "escritos": len(escritos),
        "conflictos": conflictos,
        "sin_dato_en_ventana": sorted(sin_dato, key=int, reverse=True)[:5],
        "fichas_ok": len([c for c in consultadas if c.get("ok")]),
        "fichas_fallidas": [c for c in consultadas if not c.get("ok")][:5],
        "ventana_consecutiva": {"desde": min(ventana) if ventana else None,
                                "hasta": max(ventana) if ventana else None,
                                "sorteos": len(ventana)},
        "ultimos": [
            {"concurso": str(c), "fecha": por_concurso[str(c)].get("fecha", ""),
             "bolsa": ev["bolsa"][str(c)][1],
             "fuente_bolsa": ev["bolsa"][str(c)][2],
             "siguiente": ev["siguiente"].get(str(c), ""),
             "hubo_ganador": ev["ganador"].get(str(c))}
            for c in ventana[:12]
        ],
        "dry_run": dry_run,
    }
    journal.log("backfill_bolsas", juego=juego, escritos=len(escritos),
                ventana=resumen["ventana_consecutiva"], conflictos=len(conflictos))
    return resumen


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--juego", default="", help="melate | melate_retro | revancha | revanchita")
    ap.add_argument("--minimo", type=int, default=12,
                    help="sorteos consecutivos que se quieren cubrir (por defecto 12)")
    ap.add_argument("--dry-run", action="store_true", help="no escribe los JSON")
    args = ap.parse_args()

    tabla = crosscheck.fetch_bolsas_acumuladas()
    juegos = [args.juego] if args.juego else JUEGOS
    salida = [procesar(j, tabla, args.minimo, args.dry_run) for j in juegos]
    print(json.dumps(salida, ensure_ascii=False, indent=2))
    fallos = [s for s in salida if not s.get("ok") or s.get("conflictos")]
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(main())
