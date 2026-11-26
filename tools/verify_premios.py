"""Contraste de las tablas de premios con la fuente.

Compara data/lottery/premios/<juego>.json con la tabla publicada en
resultados.melate-e.com/<juego>/premios, columna por columna, y clasifica cada
diferencia:

  formato   la fuente escribe el mismo importe con otros decimales
  periodo   la fuente ya publica la columna "Sorteo #N" de un sorteo posterior al
            último que tiene el archivo (el sitio está congelado en una fecha)
  valor     el importe es distinto sin que se explique por lo anterior

Solo lee: no escribe ningún JSON. La corrección, si procede, se hace a mano y
citando la fuente.

Uso:
    python3 tools/verify_premios.py
    python3 tools/verify_premios.py --juego melate_retro
"""

from __future__ import annotations

import argparse
import html as htmlmod
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "lottery" / "premios"

sys.path.insert(0, str(ROOT / "collectors" / "lottery"))
from sources import crosscheck  # noqa: E402

CAMPOS = {"promedio": 2, "ultimo": 3, "rango": 4, "probabilidad": 5}


def tabla_fuente(juego: str) -> tuple[list[dict], str]:
    """Filas de la tabla de premios de la fuente y el encabezado de la columna 4."""
    html = crosscheck.fetch(f"/{crosscheck.SLUGS[juego]}/premios")
    for bloque in re.findall(r"<table.*?</table>", html, re.S):
        filas, cabecera, encabezado_visto = [], [], False
        for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", bloque, re.S):
            celdas = [re.sub(r"\s+", " ", htmlmod.unescape(re.sub(r"<[^>]+>", "", c)))
                      .strip() for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, re.S)]
            if not celdas:
                continue
            if not encabezado_visto and not celdas[0][0].isdigit():
                cabecera, encabezado_visto = celdas, True
                continue
            if len(celdas) >= 6 and celdas[0][0].isdigit():
                filas.append({"lugar": celdas[0], "aciertos": celdas[1],
                              "promedio": celdas[2], "ultimo": celdas[3],
                              "rango": celdas[4], "probabilidad": celdas[5]})
        if len(filas) >= 5:
            return filas, cabecera[3] if len(cabecera) > 3 else ""
    raise RuntimeError(f"{juego}: la fuente no publica una tabla de premios reconocible")


def mismo_importe(a: str, b: str) -> bool:
    """True si los dos textos son el mismo número con distinto formato decimal."""
    def num(t: str) -> float | None:
        limpio = re.sub(r"[^\d.]", "", t or "")
        try:
            return float(limpio)
        except ValueError:
            return None
    x, y = num(a), num(b)
    return x is not None and y is not None and abs(x - y) < 0.005


def comparar(juego: str) -> dict:
    local = json.loads((DATA / f"{juego}.json").read_text(encoding="utf-8"))
    fuente, columna = tabla_fuente(juego)
    diferencias = []
    for fila_f, fila_l in zip(fuente, local):
        for campo, indice in CAMPOS.items():
            a, b = fila_f[campo], fila_l.get(campo, "")
            if a == b:
                continue
            if mismo_importe(a, b):
                tipo = "formato"
            elif campo in ("promedio", "ultimo"):
                tipo = "periodo"
            else:
                tipo = "valor"
            diferencias.append({"lugar": fila_l.get("lugar", ""), "campo": campo,
                                "fuente": a, "local": b, "tipo": tipo})
    return {
        "juego": juego,
        "columna_fuente": columna,
        "filas_fuente": len(fuente),
        "filas_local": len(local),
        "diferencias": diferencias,
        "resumen": {t: sum(1 for d in diferencias if d["tipo"] == t)
                    for t in ("formato", "periodo", "valor")},
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--juego", default="")
    args = ap.parse_args()
    juegos = [args.juego] if args.juego else ["melate", "melate_retro"]
    salida = [comparar(j) for j in juegos]
    print(json.dumps(salida, ensure_ascii=False, indent=2))
    # Solo "valor" es un problema real: importe distinto sin explicación.
    return 1 if any(s["resumen"]["valor"] for s in salida) else 0


if __name__ == "__main__":
    sys.exit(main())
