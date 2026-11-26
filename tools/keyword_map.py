#!/usr/bin/env python3
"""Genera la tabla de cobertura de palabras clave (D5) a partir de los dos CSV
exportados de Keyword Planner.

Salida:
  docs/D5-cobertura-palabras-clave.csv   (una fila por palabra)
  docs/D5-resumen.md                     (conteo por grupo y por plantilla)

Regla del proyecto: un grupo de palabras = una plantilla de página. No se crean
páginas para variantes mal escritas ni para juegos con volumen nulo.

Uso:
    python3 tools/keyword_map.py <csv_loteria> <csv_deportes>
"""

from __future__ import annotations

import csv
import io
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"

VOLUMEN = [5_000_000, 500_000, 50_000, 5_000, 500, 50, 10]


def normaliza(texto: str) -> str:
    texto = unicodedata.normalize("NFD", texto.lower())
    return "".join(c for c in texto if unicodedata.category(c) != "Mn").strip()


def leer(path: str) -> list[dict]:
    raw = Path(path).read_bytes()
    for enc in ("utf-16", "utf-8-sig", "utf-8", "latin-1"):
        try:
            txt = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    lineas = [l for l in txt.splitlines() if l.strip()]
    # las dos primeras líneas son metadatos del exportador
    cabecera = lineas[0].split("\t")
    filas = []
    for linea in lineas[2:]:
        celdas = linea.split("\t")
        if len(celdas) < 3:
            continue
        try:
            vol = int(float(celdas[2]))
        except ValueError:
            continue
        filas.append({"palabra": celdas[0].strip(), "volumen": vol,
                      "competencia": celdas[5].strip() if len(celdas) > 5 else ""})
    return filas


# ---------------------------------------------------------------------------
# Clasificación: lotería
# ---------------------------------------------------------------------------

JUEGOS_LOT = [
    ("melate retro", "melate-retro", "Melate Retro"),
    ("melate revancha", "melate", "Melate"),
    ("revanchita", "revanchita", "Revanchita"),
    ("revancha", "revancha", "Revancha"),
    ("chispazo", "chispazo", "Chispazo"),
    ("tris", "tris", "Tris"),
    ("melate", "melate", "Melate"),
    ("gana gato", "gana-gato", "Gana Gato"),
    ("progol", "progol", "Progol"),
    ("zodiaco", "sorteo-zodiaco", "Sorteo Zodiaco"),
    ("superior", "sorteo-superior", "Sorteo Superior"),
    ("mayor", "sorteo-mayor", "Sorteo Mayor"),
    ("loteria nacional", "loteria-nacional", "Lotería Nacional"),
]


def clasifica_loteria(palabra: str) -> tuple[str, str, str, str]:
    """Devuelve (grupo, plantilla, patrón URL, prioridad)."""
    p = normaliza(palabra)

    # juegos con volumen nulo: se marcan como aplazados
    if "gana gato" in p or "progol" in p or "protouch" in p:
        return ("Juego sin volumen", "Aplazado", "—", "aplazado")

    juego_slug = ""
    juego_nombre = ""
    for clave, slug, nombre in JUEGOS_LOT:
        if clave in p:
            juego_slug, juego_nombre = slug, nombre
            break

    if re.search(r"\bnumero\b|\bnumeros\b", p):
        return ("Número individual", "L6 · página de número",
                f"/{juego_slug or 'melate'}/numero/{{N}}/", "alta")
    if re.search(r"comprobar|checar|verificar|consulta", p):
        return ("Comprobar boleto", "L8 · comprobador",
                f"/comprobar/{juego_slug}/" if juego_slug else "/comprobar/", "alta")
    if "historico" in p:
        return ("Histórico", "L10 · archivo histórico",
                f"/{juego_slug or 'melate'}/historico/", "media")
    if re.search(r"\bayer\b", p):
        return ("Resultados de ayer", "L4 · archivo por fecha", "/fecha/{AAAA-MM-DD}/", "alta")
    if re.search(r"premios|lista de premios", p):
        return ("Premios", "L5 · desglose de premios",
                f"/{juego_slug or 'melate'}/{{concurso}}/premios/", "media")
    if "en vivo" in p:
        return ("En vivo", "Módulo dentro de L3", f"/{juego_slug or 'melate'}/{{concurso}}/", "baja")
    if re.search(r"media\s*dia|mediodia|de las tres|extra|de las siete|clasico", p) and juego_slug == "tris":
        return ("Tris por edición", "L3 · página de sorteo",
                "/tris/{edicion}/{AAAA-MM-DD}/", "alta")
    if re.search(r"\bdel tris\b|\btris de\b", p):
        return ("Tris del día", "L3 · página de sorteo", "/tris/{concurso}/", "alta")
    if juego_slug:
        return (f"Hub {juego_nombre}", "L2 · hub de juego", f"/{juego_slug}/", "alta")
    if re.search(r"loteria|loteria nacional|loterias", p):
        return ("Agregador", "L1 · portada", "/", "alta")
    if re.search(r"resultados?\b|resultado\b", p):
        return ("Resultados genéricos", "L1 · portada", "/", "media")
    return ("Sin clasificar", "—", "—", "baja")


# ---------------------------------------------------------------------------
# Clasificación: deportes
# ---------------------------------------------------------------------------

def clasifica_deportes(palabra: str) -> tuple[str, str, str, str]:
    p = normaliza(palabra)

    if "femenil" in p:
        return ("Liga MX Femenil", "Aplazado", "—", "aplazado")
    if "apuesta" in p and "casa" in p or "casas de apuestas" in p:
        return ("Casas de apuestas", "S9 · fichas de operadores", "/casas-de-apuestas/", "media")
    if re.search(r"\bcaliente\b|\bcodere\b|\bstake\b", p):
        return ("Operadores", "S9 · ficha de operador", "/casas-de-apuestas/{slug}/", "media")
    if re.search(r"tabla|posiciones|clasificacion", p) and "liguilla" in p:
        return ("Tabla de Liguilla", "S7 · Liguilla", "/liguilla/", "alta")
    if re.search(r"tabla|posiciones|clasificacion", p):
        return ("Tabla general", "S2 · tabla general", "/tabla-general/", "alta")
    if "liguilla" in p:
        return ("Liguilla", "S7 · Liguilla", "/liguilla/", "alta")
    if re.search(r"jornada", p):
        return ("Por jornada", "S6 · página de jornada", "/jornada/{N}/", "alta")
    if re.search(r"calendario|proximos|horario|programacion", p):
        return ("Calendario", "S3 · calendario", "/calendario/", "alta")
    if re.search(r"\bvs\b|contra\b", p):
        return ("Partido concreto", "S5 · ficha de partido", "/partido/{local}-vs-{visita}-{id}/", "media")
    if re.search(r"hoy\b", p):
        return ("Partidos de hoy", "S1 · portada / S3", "/", "alta")
    if re.search(r"resultado|marcador", p):
        return ("Resultados", "S3 · calendario con marcadores", "/calendario/", "alta")
    if re.search(r"pronostico|prediccion|momios|apuestas|analisis|previa", p):
        return ("Pronóstico", "Módulo dentro de S5", "/partido/{slug}/", "baja")
    if re.search(r"guia|como |que es|reglas", p):
        return ("Guías", "S8 · guía de mercados", "/guia/{slug}/", "baja")
    if re.search(r"equipo|club|plantilla|alineacion", p):
        return ("Equipo", "S4 · página de equipo", "/equipo/{slug}/", "media")
    if re.search(r"goleo|goleador|estadistica", p):
        return ("Estadísticas", "S2 + S4", "/tabla-general/", "media")
    return ("Sin clasificar", "—", "—", "baja")


def tramo(volumen: int) -> str:
    for v in VOLUMEN:
        if volumen >= v:
            return f"{v//1000}K" if v >= 1000 else str(v)
    return "<10"


def main() -> int:
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    csv_lot, csv_dep = sys.argv[1], sys.argv[2]

    filas = []
    for nombre, ruta, fn in (("lotería", csv_lot, clasifica_loteria),
                             ("deportes", csv_dep, clasifica_deportes)):
        for f in leer(ruta):
            grupo, plantilla, patron, prioridad = fn(f["palabra"])
            filas.append({
                "sitio": nombre,
                "palabra clave": f["palabra"],
                "volumen mensual": f["volumen"],
                "tramo": tramo(f["volumen"]),
                "grupo": grupo,
                "plantilla": plantilla,
                "patrón URL": patron,
                "prioridad": prioridad,
            })

    filas.sort(key=lambda r: (r["sitio"], -r["volumen mensual"], r["palabra clave"]))
    DOCS.mkdir(exist_ok=True)
    salida = DOCS / "D5-cobertura-palabras-clave.csv"
    with open(salida, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=list(filas[0].keys()))
        w.writeheader()
        w.writerows(filas)

    # resumen
    por_sitio = defaultdict(lambda: {"total": 0, "volumen": 0, "grupos": Counter(), "plantillas": Counter(),
                                     "prioridades": Counter()})
    for f in filas:
        s = por_sitio[f["sitio"]]
        s["total"] += 1
        s["volumen"] += f["volumen mensual"]
        s["grupos"][f["grupo"]] += 1
        s["plantillas"][f["plantilla"]] += 1
        s["prioridades"][f["prioridad"]] += 1

    lineas = ["# D5 · Cobertura de palabras clave", "",
              "Generado desde los dos CSV de Keyword Planner (México, español, "
              "2025-11-01 – 2026-10-31). El volumen es un valor por tramos; 5M es el tope del exportador.", ""]
    for sitio, s in por_sitio.items():
        lineas += [f"## {sitio.capitalize()}", "",
                   f"- Palabras analizadas: **{s['total']:,}**",
                   f"- Volumen mensual agregado: **{s['volumen']:,}**", "",
                   "| Plantilla | Palabras |", "|---|---:|"]
        for k, v in s["plantillas"].most_common():
            lineas.append(f"| {k} | {v:,} |")
        lineas += ["", "| Prioridad | Palabras |", "|---|---:|"]
        for k, v in s["prioridades"].most_common():
            lineas.append(f"| {k} | {v:,} |")
        lineas.append("")

    lineas += ["## Criterio", "",
               "- Un grupo de palabras corresponde a una sola plantilla: no se crean páginas duplicadas.",
               "- Las variantes mal escritas y las abreviaturas no tienen página propia; se cubren dentro del "
               "texto de la página correcta.",
               "- Los juegos y torneos con volumen nulo (Gana Gato, Progol, Liga MX Femenil) quedan marcados como "
               "aplazados.", ""]

    (DOCS / "D5-resumen.md").write_text("\n".join(lineas), encoding="utf-8")

    print(f"OK · {len(filas):,} palabras -> {salida}")
    for sitio, s in por_sitio.items():
        print(f"  {sitio}: {s['total']:,} palabras, {s['volumen']:,} de volumen agregado")
    return 0


if __name__ == "__main__":
    sys.exit(main())
