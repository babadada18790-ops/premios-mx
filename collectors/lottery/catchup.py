"""Relleno de los sorteos recientes que falten en el archivo.

Si la rutina diaria falla un día (o el cron se retrasa), el histórico se queda
atrás y la portada muestra resultados viejos. Este script lee las páginas
públicas de resultados recientes y añade solo los concursos que no estén ya en
data/lottery/historial: nunca sobrescribe un registro existente, así que se puede
ejecutar tantas veces como haga falta (idempotente).

Uso:
    python3 collectors/lottery/catchup.py              # últimos 7 días
    python3 collectors/lottery/catchup.py --dias 30    # últimos 30 días
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[0]))

from collect import DATA, HORARIOS, JUEGOS  # noqa: E402
from pinned import aplicar_pins  # noqa: E402
from sources import crosscheck  # noqa: E402

# Cuántas bolas publica cada juego en su tabla histórica. Melate y Retro incluyen
# el adicional como séptimo número; Gana Gato publica ocho (sus dos figuras).
LARGO_NUMEROS = {
    "melate": {6, 7},
    "melate_retro": {6, 7},
    "revancha": {6},
    "revanchita": {6},
    "chispazo": {5},
    "tris": {5},
    "gana_gato": {8},
}


def _cargar(juego: str) -> list[dict]:
    ruta = DATA / "historial" / f"{juego}.json"
    return json.loads(ruta.read_text(encoding="utf-8")) if ruta.exists() else []


def _escribir(ruta: Path, payload) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _fusionar(historial: list[dict], nuevos: list[dict], juego: str = "") -> list[dict]:
    """Añade los concursos que faltan y deja intactos los que ya estaban."""
    por_concurso = {str(d["concurso"]): d for d in historial}
    for d in nuevos:
        por_concurso.setdefault(str(d["concurso"]), d)

    def orden(d: dict) -> int:
        try:
            return int(d["concurso"])
        except (KeyError, ValueError):
            return 0

    ordenado = sorted(por_concurso.values(), key=orden, reverse=True)
    # Fechas corregidas a mano (ver pinned.py): la fusion nunca las repone.
    return aplicar_pins(ordenado, juego) if juego else ordenado


def _hora_por_posicion(juego: str, fecha: str, concurso, por_fecha: dict) -> str:
    """Hora oficial de un sorteo rellenado: el k-ésimo sorteo del día (por
    concurso ascendente) es el k-ésimo horario oficial. El histórico no trae
    edición, así que HORARIOS[0] ponía 15:00 a los Clásico de las 21:00
    (misma raíz que MX1 en collect.py)."""
    horarios = HORARIOS.get(juego, ["21:00"])
    concursos = sorted((por_fecha.get(fecha) or set()),
                       key=lambda c: int(c) if str(c).isdigit() else 0)
    if str(concurso) in concursos:
        return horarios[min(concursos.index(str(concurso)), len(horarios) - 1)]
    return horarios[0]


def recolectar(dias: int = 7) -> dict:
    corte = (date.today() - timedelta(days=dias)).isoformat()
    resumen: dict = {"corte": corte, "agregados": {}, "omitidos": {}, "errores": []}

    for juego in JUEGOS:
        try:
            # Solo la pagina 1: el catchup solo busca sorteos recientes.
            filas = crosscheck.fetch_historico(juego, paginas=1)
        except Exception as exc:  # noqa: BLE001
            resumen["errores"].append(f"{juego}: {exc}")
            continue

        historial = _cargar(juego)
        existentes = {str(r["concurso"]) for r in historial}
        nuevos: list[dict] = []
        omitidos = 0

        # Concursos por fecha (historial + página): la hora de un sorteo
        # rellenado es su posición dentro del día (ver _hora_por_posicion).
        por_fecha: dict[str, set[str]] = {}
        for r in historial:
            f_r = (r.get("fecha") or "")[:10]
            if f_r:
                por_fecha.setdefault(f_r, set()).add(str(r.get("concurso")))
        for fila in filas:
            f_f = (fila.get("fecha") or "")[:10]
            if f_f:
                por_fecha.setdefault(f_f, set()).add(str(fila.get("concurso") or ""))

        for fila in filas:
            concurso = str(fila.get("concurso") or "")
            fecha = (fila.get("fecha") or "")[:10]
            numeros = list(fila.get("numeros") or [])
            if not concurso or len(fecha) != 10 or concurso in existentes:
                continue
            if fecha < corte:
                continue
            if len(numeros) not in LARGO_NUMEROS.get(juego, set()):
                # No se escribe un registro con una forma que no cuadra con el juego:
                # antes preferimos dejarlo fuera y que quede constancia.
                omitidos += 1
                continue
            adicional = numeros[6] if len(numeros) == 7 else None
            nuevo = {
                "concurso": concurso,
                "fecha": fecha,
                "numeros": numeros,
                "adicional": adicional,
                "edicion": fila.get("edicion", ""),
                "bolsa": fila.get("bolsa", ""),
                "hora_sorteo": _hora_por_posicion(juego, fecha, concurso, por_fecha),
                "zona": "America/Mexico_City",
                "verificado": False,
                "fuentes": ["contraste"],
                "generado_en": datetime.now().astimezone().isoformat(timespec="seconds"),
            }
            if juego == "gana_gato":
                # P1-9: la tabla historica no trae premios por sorteo; se lee de
                # la pagina individual. Si falla, el sorteo entra igual y la
                # tabla se rellena despues con backfill_gana_gato.py.
                try:
                    detalle = crosscheck.fetch_sorteo("gana_gato", concurso)
                    if list(detalle.get("numeros") or []) == numeros:
                        nuevo["premios_detalle"] = detalle["premios_detalle"]
                except Exception:  # noqa: BLE001
                    pass
            nuevos.append(nuevo)

        if nuevos:
            actualizado = _fusionar(historial, nuevos, juego)
            _escribir(DATA / "historial" / f"{juego}.json", actualizado)
            _escribir(DATA / "actual" / f"{juego}.json", actualizado[0])

        resumen["agregados"][juego] = sorted(str(n["concurso"]) for n in nuevos)
        if omitidos:
            resumen["omitidos"][juego] = omitidos

    if len(resumen["errores"]) == len(JUEGOS):
        # Ningún juego respondió: es un fallo del origen, no un día sin sorteos.
        print(json.dumps(resumen, ensure_ascii=False, indent=2))
        raise SystemExit(1)

    _escribir(ROOT / "logs" / "catchup.json", resumen)
    return resumen


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dias", type=int, default=7, help="hasta cuántos días atrás rellenar")
    args = ap.parse_args()
    print(json.dumps(recolectar(args.dias), ensure_ascii=False, indent=2))
