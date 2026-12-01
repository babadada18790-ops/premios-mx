"""Fuente secundaria / verificación cruzada.

En el reporte D1 se estableció que el sitio oficial está inaccesible desde este
entorno, así que la construcción del sitio se apoya en este agregador para
(a) validar el parser y (b) servir de segunda fuente de contraste cuando el
colector corra desde un host con salida permitida.

Regla del proyecto: si esta fuente y la oficial no coinciden, el lote NO se publica
(ver collect.py). Esta fuente nunca sobrescribe a la oficial.

Sitio: https://resultados.melate-e.com  (agregador independiente, no oficial)
"""

from __future__ import annotations

import html as htmlmod
import re
import sys
import time
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from common.http import get  # noqa: E402

BASE = "https://resultados.melate-e.com"

MESES = {
    "enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6,
    "julio": 7, "agosto": 8, "septiembre": 9, "setiembre": 9, "octubre": 10,
    "noviembre": 11, "diciembre": 12,
    "ene": 1, "feb": 2, "mar": 3, "abr": 4, "may": 5, "jun": 6, "jul": 7,
    "ago": 8, "sep": 9, "set": 9, "oct": 10, "nov": 11, "dic": 12,
}

SLUGS = {
    "melate": "melate",
    "revancha": "revancha",
    "revanchita": "revanchita",
    "melate_retro": "melate_retro",
    "chispazo": "chispazo",
    "tris": "tris",
    "gana_gato": "gana_gato",
}

NOMBRE_OFICIAL = {
    "melate": "Melate",
    "revancha": "Revancha",
    "revanchita": "Revanchita",
    "melate_retro": "Melate Retro",
    "chispazo": "Chispazo",
    "tris": "Tris",
    "gana_gato": "Gana Gato",
}


def _text(fragment: str) -> str:
    return htmlmod.unescape(re.sub(r"<[^>]+>", " ", fragment)).strip()


# La bolsa solo se acepta cuando viene pegada a su etiqueta ("Bolsa: $...").
# Antes se tomaba el primer importe con formato $ de la tarjeta: cualquier cifra
# servía (coste de la jugada, importe del sorteo anterior, bolsa récord...). Si no
# hay etiqueta, no hay cifra: el sitio no publica un importe que no pueda atribuir.
RE_BOLSA = re.compile(
    r"bolsa(?:\s+(?:acumulada|estimada|del sorteo|a repartir|en juego))?\s*[:：]\s*"
    r"(\$\s*[\d,]+(?:\.\d{2})?)",
    re.I,
)


def bolsa_etiquetada(cuerpo: str) -> str:
    """Importe de la bolsa de la tarjeta, solo si está etiquetado como tal."""
    for bloque in re.findall(r'<p class="[^"]*(?:jackpot|bolsa)[^"]*">(.*?)</p>', cuerpo, re.S | re.I):
        m = RE_BOLSA.search(_text(bloque))
        if m:
            return re.sub(r"\s+", "", m.group(1))
    m = RE_BOLSA.search(_text(cuerpo))
    return re.sub(r"\s+", "", m.group(1)) if m else ""


# ---------------------------------------------------------------------------
# Bolsa por sorteo (serie histórica)
#
# La fuente publica la cifra de dos maneras, y en las dos es la bolsa que pasa al
# sorteo SIGUIENTE, no la que estaba en juego en el sorteo de la fila:
#   · /bolsa-acumulada   -> tabla "Sorteo | Fecha | ¿Hubo ganador? | Bolsa para el siguiente"
#   · /<juego>/sorteo/N  -> "… la bolsa acumulada para el sorteo N+1 fue de $X"
# Por tanto la bolsa que se jugó en el sorteo N es la que la fuente publicó junto
# al sorteo N-1. El colector anterior guardaba la cifra de la fila como si fuera
# la del propio sorteo, lo que corre la serie un sorteo entero (Melate 4295 tenía
# anotados los $30.100.000 que en realidad se jugaban en el 4296; en el 4295 se
# jugaban $30.000.000, la base tras el acierto del 4294).
# ---------------------------------------------------------------------------

RE_HUBO_GANADOR = re.compile(
    r"(S[ÍI]|NO)\s+hubo\s+ganador(?:es)?\s+del\s+primer\s+premio", re.I)
RE_BOLSA_SIGUIENTE = re.compile(
    r"bolsa\s+acumulada\s+para\s+el\s+sorteo\s+(\d{1,6})\s+fue\s+de\s*"
    r"(\$\s*[\d,]+(?:\.\d{2})?)", re.I)

_NOMBRE_A_JUEGO = {v.lower(): k for k, v in NOMBRE_OFICIAL.items()}


def _juego_por_titulo(titulo: str) -> str:
    """'Cómo ha cambiado la bolsa de Melate Retro' -> 'melate_retro'.

    La tabla de cada juego va precedida por una sección cuyo título no siempre es
    solo el nombre del juego, así que se busca el nombre más largo que aparezca
    (Melate Retro antes que Melate, que es su prefijo).
    """
    bajo = (titulo or "").strip().lower()
    for nombre in sorted(_NOMBRE_A_JUEGO, key=len, reverse=True):
        if nombre in bajo:
            return _NOMBRE_A_JUEGO[nombre]
    return ""


def _importe(texto: str) -> str:
    """'$ 30,100,000.00 MXN' -> '$30,100,000.00' (cadena vacía si no hay cifra)."""
    m = re.search(r"\$\s*[\d,]+(?:\.\d{2})?", texto or "")
    return re.sub(r"\s+", "", m.group(0)) if m else ""


def bolsa_del_sorteo(html: str) -> dict:
    """Bolsa que pasa al sorteo siguiente y si hubo ganador del primer premio.

    Se lee de la ficha del sorteo: "NO hubo ganador del primer premio y la bolsa
    acumulada para el sorteo 4296 fue de $30,100,000.00 MXN". Se toma la primera
    aparición: las secciones de Revancha/Revanchita que siguen en la misma página
    tienen su propia frase y no deben pisar la del juego de la ficha.
    """
    salida = {"concurso": "", "fecha": "", "bolsa_siguiente": "",
              "bolsa_siguiente_concurso": "", "hubo_ganador": None}
    etiqueta = re.search(r'class="draw-hero-label">([^<]+)', html)
    if etiqueta:
        mc = re.search(r"#(\d{1,6})", etiqueta.group(1))
        if mc:
            salida["concurso"] = mc.group(1)
    mf = re.search(r"Fecha del sorteo:\s*([^<\n]{5,60})", html, re.I)
    if mf:
        salida["fecha"] = _fecha_larga(_text(mf.group(1)))
    cuerpo = _text(html)
    m = RE_BOLSA_SIGUIENTE.search(cuerpo)
    if m:
        salida["bolsa_siguiente_concurso"] = m.group(1)
        salida["bolsa_siguiente"] = _importe(m.group(2))
    g = RE_HUBO_GANADOR.search(cuerpo)
    if g:
        salida["hubo_ganador"] = g.group(1).upper().startswith("S")
    return salida


def parse_bolsas_acumuladas(html: str) -> dict:
    """Tabla de /bolsa-acumulada: {juego: [{concurso, fecha, hubo_ganador, bolsa_siguiente}]}.

    Cada fila trae la columna "Bolsa para el siguiente", así que la cifra de la
    fila N corresponde al sorteo N+1. La conversión a "bolsa jugada en cada
    sorteo" la hace backfill_bolsas.py, no este parser.
    """
    salida: dict[str, list[dict]] = {}
    titulos = [(m.start(), _text(m.group(1)))
               for m in re.finditer(r"<h2[^>]*>(.*?)</h2>", html, re.S)]
    for tabla in re.finditer(r"<table.*?</table>", html, re.S):
        titulo = ""
        for pos, texto in titulos:
            if pos < tabla.start():
                titulo = texto
        juego = _juego_por_titulo(titulo)
        if not juego:
            continue
        filas = []
        for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", tabla.group(0), re.S):
            celdas = [_text(c) for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, re.S)]
            if len(celdas) < 4 or not celdas[0].isdigit():
                continue
            ganador = celdas[2].strip().lower()
            filas.append({
                "concurso": celdas[0],
                "fecha": _fecha_larga(celdas[1]),
                "hubo_ganador": True if ganador.startswith("sí") else
                                (False if ganador.startswith("no") else None),
                "bolsa_siguiente": _importe(celdas[3]),
            })
        if filas:
            salida[juego] = filas
    return salida


def fetch_bolsas_acumuladas() -> dict:
    """Una sola descarga con la serie corta de Melate, Revancha, Revanchita y Retro."""
    return parse_bolsas_acumuladas(fetch("/bolsa-acumulada"))


def _fecha_larga(texto: str) -> str:
    """'domingo 22 de noviembre de 2026' -> '2026-11-22'."""
    m = re.search(r"(\d{1,2})\s+de\s+([a-záéíóú]+)\s+de\s+(\d{4})", texto.lower())
    if m:
        dia, mes, anio = int(m.group(1)), MESES.get(m.group(2), 0), int(m.group(3))
        if mes:
            return f"{anio}-{mes:02d}-{dia:02d}"
    return ""


def _fecha_corta(texto: str, anio: int) -> str:
    """'mar 24 nov' -> 'YYYY-11-24' usando el año de la sección."""
    m = re.search(r"(\d{1,2})\s+([a-z]{3,})", texto.lower())
    if m:
        dia, mes = int(m.group(1)), MESES.get(m.group(2), 0)
        if mes:
            return f"{anio}-{mes:02d}-{dia:02d}"
    return ""


# ---------------------------------------------------------------------------
# Página "hoy"
# ---------------------------------------------------------------------------

def parse_hoy(html: str) -> dict:
    """Devuelve {juego: [ {concurso, fecha, numeros, adicional, premio, bolsa, edicion} ]}."""
    out: dict[str, list] = {}

    for art in re.findall(r'<article class="hoy-card lottery-card ([^"]+)">(.*?)</article>', html, re.S):
        clase, cuerpo = art
        juego = clase.strip().split()[0]
        juego = {"melate": "melate", "revancha": "revancha", "revanchita": "revanchita",
                 "melate-retro": "melate_retro", "chispazo": "chispazo",
                 "tris": "tris", "gana-gato": "gana_gato"}.get(juego, juego.replace("-", "_"))

        fecha = ""
        m = re.search(r'<p class="lottery-last">(.*?)</p>', cuerpo, re.S)
        if m:
            fecha = _fecha_larga(_text(m.group(1)))

        # sorteos listados (Tris y Chispazo tienen varias ediciones por día)
        for fila in re.findall(r'<div class="daily-edition-row">(.*?)</div>\s*</div>', cuerpo, re.S) or []:
            titulo = _text(fila)
            num = re.findall(r"<span>(\d{1,2})</span>", fila)
            conc = re.search(r"#(\d{3,6})", fila)
            edicion = titulo.split("#")[0].strip()
            if num and conc:
                # Gana Gato publica 8 posiciones (tablero 3x3); el resto, 5.
                limite = 8 if juego == "gana_gato" else 5
                out.setdefault(juego, []).append({
                    "concurso": conc.group(1),
                    "edicion": edicion,
                    "fecha": fecha,
                    "numeros": [int(n) for n in num[:limite]],
                    "adicional": None,
                    "bolsa": "",
                })

        if out.get(juego):
            continue

        conc = re.search(r"Sorteo\s*#(\d{3,6})", cuerpo)
        num = re.findall(r"<span>(\d{1,2})</span>", cuerpo)
        adic = re.search(r'class="ball-adicional"[^>]*>(\d{1,2})<', cuerpo)
        bolsa = bolsa_etiquetada(cuerpo)
        if conc and num:
            # Gana Gato publica 8 posiciones (tablero 3x3); Melate/Retro, 6 + adicional.
            limite = 8 if juego == "gana_gato" else 6
            out.setdefault(juego, []).append({
                "concurso": conc.group(1),
                "edicion": "",
                "fecha": fecha,
                "numeros": [int(n) for n in num[:limite]],
                "adicional": int(adic.group(1)) if adic else None,
                "bolsa": bolsa,
            })

    return out


# ---------------------------------------------------------------------------
# Histórico por juego
# ---------------------------------------------------------------------------

def parse_historico(html: str, anio_defecto: int | None = None) -> list[dict]:
    """Extrae todas las tablas 'Sorteo | Fecha | Números ganadores' con su año."""
    filas: list[dict] = []
    if anio_defecto is None:
        hoy = date.today()
        anio_defecto = hoy.year

    # divide por encabezados que contienen "· <Mes> <Año>"
    partes = re.split(r"(?=<table)", html)
    anio = anio_defecto
    for parte in partes:
        cabecera = parte[:4000]
        m = re.findall(r"·\s*([A-Za-zÁÉÍÓÚáéíóú]+)\s+(\d{4})", cabecera)
        if m:
            anio = int(m[-1][1])
        for tb in re.findall(r"<table.*?</table>", parte, re.S):
            for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", tb, re.S):
                celdas = [_text(c) for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, re.S)]
                if len(celdas) < 3 or not celdas[0].isdigit():
                    continue
                nums = [int(n) for n in re.findall(r"\d{1,2}", celdas[2])]
                if not nums:
                    continue
                filas.append({
                    "concurso": celdas[0],
                    "fecha": _fecha_corta(celdas[1], anio),
                    "numeros": nums,
                })
    # dedupe por concurso
    vistos, unicas = set(), []
    for f in filas:
        if f["concurso"] in vistos:
            continue
        vistos.add(f["concurso"])
        unicas.append(f)
    return unicas


# ---------------------------------------------------------------------------
# Página de sorteo individual (Gana Gato, P1-9)
# ---------------------------------------------------------------------------

def parse_gana_gato_sorteo(html: str) -> dict:
    """Extrae de /gana_gato/sorteo/<N> la combinación completa y la tabla de premios.

    La combinación son 8 posiciones del tablero 3x3 (el centro es el comodín y
    no es un número): "La combinación ganadora del sorteo 3092 de Gana Gato
    es: <strong>1, 2, 2, 3, 4, 5, 2, 5</strong>". Antes el colector solo
    guardaba las 5 primeras y la tabla de premios no se leía en absoluto.
    La tabla vive en <section class="prize-card" id="premios"> con columnas
    Lugar | Aciertos | Número de ganadores | Premio individual (7 filas).

    Devuelve {concurso, fecha, numeros, premios_detalle} donde cada fila de
    premios_detalle es {lugar, aciertos, ganadores (int), premio (str "$...")}.
    Lanza ValueError si falta la combinación o la tabla no tiene 7 filas: el
    backfill debe saltar ese sorteo y dejar constancia, nunca inventar cifras.
    """
    m = re.search(
        r"combinaci.n ganadora del sorteo\s+(\d+)\s+de Gana Gato.*?"
        r"<strong>([\d,\s]+)</strong>",
        html, re.S | re.I,
    )
    numeros: list[int] = []
    concurso = ""
    if m:
        concurso = m.group(1)
        numeros = [int(n) for n in re.findall(r"\d+", m.group(2))]
    if len(numeros) != 8:
        # Respaldo: data-winning="1,2,2,3,4,5,2,5" del comprobador de la página.
        m2 = re.search(r'data-winning="([\d,]+)"', html)
        if m2:
            numeros = [int(n) for n in m2.group(1).split(",")]
    if len(numeros) != 8:
        # Respaldo: celdas del tablero en orden data-win-ball="0".."7".
        celdas = re.findall(
            r'data-win-ball="(\d+)">(\d{1,2})<', html)
        if len(celdas) == 8:
            numeros = [int(v) for _, v in sorted(celdas, key=lambda c: int(c[0]))]
    if len(numeros) != 8 or not all(1 <= n <= 5 for n in numeros):
        raise ValueError(f"combinación de Gana Gato incompleta o fuera de rango: {numeros}")
    if not concurso:
        m3 = re.search(r"Gana Gato\s*·\s*Sorteo\s*#(\d+)", html)
        concurso = m3.group(1) if m3 else ""

    fecha = ""
    mf = re.search(r"Fecha del sorteo:\s*([^<]+)", html, re.I)
    if mf:
        fecha = _fecha_larga(_text(mf.group(1)))

    premios_detalle: list[dict] = []
    sec = re.search(
        r'<section class="prize-card" id="premios">(.*?)</section>', html, re.S)
    if sec:
        for tb in re.findall(r"<table.*?</table>", sec.group(1), re.S):
            for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", tb, re.S):
                celdas = [_text(c) for c in
                          re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, re.S)]
                if len(celdas) == 4 and re.match(r"\d+(er|ndo|ro|to|mo)\b", celdas[0]):
                    ganadores = re.sub(r"[^\d]", "", celdas[2])
                    premios_detalle.append({
                        "lugar": celdas[0],
                        "aciertos": celdas[1],
                        "ganadores": int(ganadores) if ganadores else 0,
                        "premio": celdas[3],
                    })
    if len(premios_detalle) != 7:
        raise ValueError(
            f"tabla de premios de Gana Gato {concurso or '?'}: "
            f"{len(premios_detalle)} filas (se esperaban 7)")
    return {
        "concurso": concurso,
        "fecha": fecha,
        "numeros": numeros,
        "premios_detalle": premios_detalle,
    }


BOLAS_POR_JUEGO = {"melate": 6, "revancha": 6, "revanchita": 6,
                   "melate_retro": 6, "chispazo": 5, "tris": 5}


def parse_sorteo(html: str, juego: str) -> dict:
    """Página de sorteo individual de un juego.

    Gana Gato sigue usando su parser propio (tablero 3x3 + tabla de premios).
    El resto devuelve la combinación, la fecha y la bolsa que pasa al sorteo
    siguiente; eso último es lo que alimenta la serie histórica de la bolsa.
    """
    if juego == "gana_gato":
        return parse_gana_gato_sorteo(html)
    if juego not in BOLAS_POR_JUEGO:
        raise ValueError(f"parse_sorteo no implementado para {juego}")

    bolsa = bolsa_del_sorteo(html)
    numeros = [int(n) for n in re.findall(r'class="numnatural"[^>]*>\s*(\d{1,2})\s*<', html)]
    adicional = re.search(r'class="numadicional"[^>]*>\s*(\d{1,2})\s*<', html)
    if not numeros:
        m = re.search(
            r"combinaci[oó]n ganadora del sorteo\s+\d+\s+de\s+[^<]{2,40}?\s+es:\s*"
            r"<strong>([\d,\s]+)</strong>", html, re.S | re.I)
        if m:
            numeros = [int(n) for n in re.findall(r"\d{1,2}", m.group(1))]
    if not numeros:
        raise ValueError(f"{juego} {bolsa.get('concurso') or '?'}: sin combinación en la ficha")
    limite = BOLAS_POR_JUEGO[juego]
    salida = dict(bolsa)
    salida["numeros"] = numeros[:limite]
    if juego in ("melate", "melate_retro"):
        if adicional:
            salida["adicional"] = int(adicional.group(1))
        elif len(numeros) > limite:
            salida["adicional"] = numeros[limite]
        else:
            salida["adicional"] = None
    else:
        salida["adicional"] = None
    return salida


def fetch_sorteo(juego: str, concurso: int | str) -> dict:
    """Descarga /<juego>/sorteo/<concurso> y devuelve su contenido parseado."""
    return parse_sorteo(fetch(f"/{SLUGS[juego]}/sorteo/{concurso}"), juego)


# ---------------------------------------------------------------------------
# Tabla de premios
# ---------------------------------------------------------------------------

def parse_premios(html: str) -> list[dict]:
    """Tabla 'Lugar | Aciertos | Promedio | Sorteo #N | Mín-máx | Probabilidad'.

    Chispazo solo tiene 4 categorías, así que el mínimo es 4, no 5.
    """
    tablas = re.findall(r"<table.*?</table>", html, re.S)
    for tb in tablas:
        filas = []
        for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", tb, re.S):
            celdas = [_text(c) for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, re.S)]
            if len(celdas) >= 6 and re.match(r"\d", celdas[0]):
                filas.append({
                    "lugar": celdas[0],
                    "aciertos": celdas[1],
                    "promedio": celdas[2],
                    "ultimo": celdas[3],
                    "rango": celdas[4],
                    "probabilidad": celdas[5],
                })
        if len(filas) >= 4:
            return filas
    return []


# ---------------------------------------------------------------------------
# Descarga
# ---------------------------------------------------------------------------

def fetch(path: str) -> str:
    resp = get(f"{BASE}{path}", retries=3, retry_wait=20)
    if not resp.ok:
        raise RuntimeError(f"{BASE}{path} -> status={resp.status} err={resp.error}")
    return resp.text


def fetch_hoy() -> dict:
    return parse_hoy(fetch("/hoy"))


# Pausa entre paginas del historico: no conviene martillar la fuente.
PAUSA_PAGINAS = 1.5


def total_paginas(html: str) -> int:
    """'Resultados de 2026: 1641 sorteos. Pagina 1 de 4.' -> 4 (1 si no hay paginacion)."""
    m = re.search(r"P[aá]gina\s+\d+\s+de\s+(\d+)", html)
    return int(m.group(1)) if m else 1


def fetch_historico_pagina(juego: str, anio: int | None = None, pagina: int = 1) -> list[dict]:
    """Una pagina del historico (por ano si se da `anio`, o el archivo completo)."""
    ruta = f"/{SLUGS[juego]}/historico"
    if anio is not None:
        ruta += f"/{anio}"
    if pagina > 1:
        ruta += f"?page={pagina}"
    return parse_historico(fetch(ruta), anio)


def fetch_historico(juego: str, paginas: int | None = None) -> list[dict]:
    """Historico completo del juego, recorriendo TODAS las paginas de la fuente.

    Causa del hueco de 1.000 sorteos (Tris/Chispazo, 2026-11-26): la fuente
    pagina el historico a 500 filas por pagina ('Pagina 1 de 4', ?page=N) y
    esta funcion antes solo pedia la pagina 1. Asi cada ano aportaba solo
    sus 500 sorteos mas recientes (Tris 2026: 36494-36993; 2025: 34853-35352)
    y el centro quedaba vacio. `paginas=1` conserva el comportamiento
    antiguo (solo la primera pagina) para el catchup diario.
    """
    primera_html = fetch(f"/{SLUGS[juego]}/historico")
    primera = parse_historico(primera_html, None)
    total = total_paginas(primera_html)
    if paginas is not None:
        total = min(total, paginas)
    if total <= 1:
        return primera
    filas = list(primera)
    vistos = {f["concurso"] for f in filas}
    for pagina in range(2, total + 1):
        time.sleep(PAUSA_PAGINAS)
        for fila in fetch_historico_pagina(juego, None, pagina):
            if fila["concurso"] not in vistos:
                vistos.add(fila["concurso"])
                filas.append(fila)
    return filas


def fetch_historico_anio(juego: str, anio: int, paginas: int | None = None) -> list[dict]:
    """Historico de un ano concreto, recorriendo TODAS sus paginas (?page=N)."""
    primera_html = fetch(f"/{SLUGS[juego]}/historico/{anio}")
    primera = parse_historico(primera_html, anio)
    total = total_paginas(primera_html)
    if paginas is not None:
        total = min(total, paginas)
    if total <= 1:
        return primera
    filas = list(primera)
    vistos = {f["concurso"] for f in filas}
    for pagina in range(2, total + 1):
        time.sleep(PAUSA_PAGINAS)
        for fila in fetch_historico_pagina(juego, anio, pagina):
            if fila["concurso"] not in vistos:
                vistos.add(fila["concurso"])
                filas.append(fila)
    return filas


def fetch_premios(juego: str) -> list[dict]:
    return parse_premios(fetch(f"/{SLUGS[juego]}/premios"))
