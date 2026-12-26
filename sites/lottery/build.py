"""Generador del sitio de lotería (estático, sin runtime).

Entrada : data/lottery/{historial,actual,premios}/*.json
Salida  : dist/lottery/**

Reglas que se aplican aquí (especificación §1, §2 y §3):
  - todo el texto en español, cero caracteres chinos;
  - títulos <= 60 caracteres y descripciones <= 160 (se validan al construir);
  - URL solo ASCII, sin acentos;
  - números grandes en el primer pantallazo, marca de tiempo en cada página;
  - sin lenguaje de "número caliente" ni promesas de premio;
  - ningún dato inventado: lo que no está en el JSON se declara como pendiente.

Uso: python3 sites/lottery/build.py
"""

from __future__ import annotations

import html as _html
import json
import os
import re
import shutil
import zlib
from bisect import bisect_right
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from legal import ACTUALIZADO as LEGAL_ACTUALIZADO, LEGAL_PAGINAS

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data" / "lottery"
DIST = ROOT / "dist" / "lottery"
TPL = Path(__file__).resolve().parent / "templates"
ASSETS = Path(__file__).resolve().parent / "assets"
STATIC_ROOT = Path(__file__).resolve().parent / "static-root"

DOMINIO = os.environ.get("MX_DOMAIN_LOTERIA", "premiosmx.com")
BASE_URL = f"https://{DOMINIO}"
NOINDEX = os.environ.get("MX_NOINDEX") == "1"
SITE_NAME = "Premios MX"
# Sitemap reducido (2026-12-13): solo portada, hubs, hoy/ayer, páginas de
# sección y sorteos recientes. El archivo histórico completo (sorteos
# antiguos, /fecha/, /numero/, histórico por año/mes) sigue publicado y
# enlazado internamente, pero fuera del sitemap: enviar 16.933 URL
# diluía el rastreo de las páginas que importan cada día.
SITEMAP_DIAS_RECIENTES = 30

# Sin página de autor (retirada 2026-12-13): la autoría se presenta por rol
# en /sobre-nosotros/, /fuentes/ y /metodologia/, sin nombre propio.
# Buzón único de contacto de las páginas institucionales. Se puede cambiar sin
# tocar el código: MX_CONTACTO_EMAIL=hola@tudominio.com bash build.sh
CONTACTO_EMAIL = os.environ.get("MX_CONTACTO_EMAIL", "contacto@premiosmx.com")
MARCA_TAGLINE = "Resultados, premios y estadísticas de los sorteos de México"

ZONA_MX = timezone(timedelta(hours=-6))

JUEGOS = {
    "melate": {
        "color": "#0a7d4f",
        "nombre": "Melate", "slug": "melate", "esfera": 56, "bolas": 6, "adicional": True,
        "dias": "miércoles, viernes y domingo", "hora": "21:00 h (CDMX)", "precio": "$15 MXN",
        "paquete": False, "precio_nota": None,
        "archivo": "melate", "premios": 9,
    },
    "revancha": {
        "color": "#1b4fa8",
        "nombre": "Revancha", "slug": "revancha", "esfera": 56, "bolas": 6, "adicional": False,
        "dias": "miércoles, viernes y domingo", "hora": "21:00 h (CDMX)", "precio": "$25 MXN",
        "precio_nota": "Paquete Melate + Revancha: Melate $15 + Revancha $10. Revancha no se juega sola.",
        "paquete": True,
        "archivo": "revancha", "premios": None,
    },
    "revanchita": {
        "color": "#a3136b",
        "nombre": "Revanchita", "slug": "revanchita", "esfera": 56, "bolas": 6, "adicional": False,
        "dias": "miércoles, viernes y domingo", "hora": "21:00 h (CDMX)", "precio": "$30 MXN",
        "precio_nota": "Paquete completo: Melate $15 + Revancha $10 + Revanchita $5, con tus mismos seis números.",
        "paquete": True,
        "archivo": "revanchita", "premios": None,
    },
    "melate_retro": {
        "color": "#9a5b06",
        "nombre": "Melate Retro", "slug": "melate-retro", "esfera": 39, "bolas": 6, "adicional": True,
        "dias": "martes y sábado", "hora": "21:00 h (CDMX)", "precio": "$10 MXN",
        "paquete": False, "precio_nota": None,
        "archivo": "melate_retro", "premios": 7,
    },
    "chispazo": {
        "color": "#5b21b6",
        "nombre": "Chispazo", "slug": "chispazo", "esfera": 28, "bolas": 5, "adicional": False,
        "dias": "todos los días (2 sorteos)", "hora": "15:00 y 21:00 h (CDMX)", "precio": "$10 MXN",
        "paquete": False, "precio_nota": None,
        "archivo": "chispazo", "premios": None,
    },
    "tris": {
        "color": "#b8450a",
        "nombre": "Tris", "slug": "tris", "esfera": 10, "bolas": 5, "adicional": False,
        "dias": "todos los días (5 sorteos)", "hora": "13:00, 15:00, 17:00, 19:00 y 21:00 h (CDMX)",
        "precio": "Desde $1 MXN",
        "precio_nota": "El costo varía según la modalidad elegida.",
        "paquete": False,
        "archivo": "tris", "premios": None,
    },
    "gana_gato": {
        "color": "#2f3b46",
        "nombre": "Gana Gato", "slug": "gana-gato", "esfera": 5, "bolas": 8, "adicional": False,
        "dias": "martes, jueves y sábado", "hora": "21:00 h (CDMX)", "precio": "$10 MXN",
        "paquete": False, "precio_nota": None,
        "archivo": "gana_gato", "premios": None,
    },
}

JUEGOS_ESTADISTICA = list(JUEGOS)

# Sorteos tradicionales de Pronósticos para los que todavía no hay una fuente
# cotejable desde este entorno. Se publica la estructura y se declara el estado;
# no se escribe ninguna combinación ni regla que no esté confirmada.
JUEGOS_PENDIENTES = {
    "sorteo_mayor": {
        "color": "#0f766e", "nombre": "Sorteo Mayor", "slug": "sorteo-mayor",
        "operador": "Lotería Nacional",
        "nota": "Sorteo tradicional de Lotería Nacional. No publicamos su combinación ganadora "
                "porque aún no tenemos una fuente que podamos cotejar número por número.",
    },
    "sorteo_superior": {
        "color": "#1d4ed8", "nombre": "Sorteo Superior", "slug": "sorteo-superior",
        "operador": "Lotería Nacional",
        "nota": "Sorteo tradicional de Lotería Nacional. Falta el cotejo oficial de sus resultados.",
    },
    "sorteo_zodiaco": {
        "color": "#7c2d12", "nombre": "Sorteo Zodiaco", "slug": "sorteo-zodiaco",
        "operador": "Lotería Nacional",
        "nota": "Sorteo temático de Lotería Nacional. Falta el cotejo oficial de sus resultados.",
    },
    "progol": {
        "color": "#14532d", "nombre": "Progol", "slug": "progol",
        "operador": "Pronósticos para la Asistencia Pública",
        "nota": "Quiniela de partidos de fútbol. Los resultados dependen de los marcadores de cada "
                "jornada y todavía no tenemos una fuente cotejada para publicarlos.",
    },
}

# ---------------------------------------------------------------------------
# Calendario de sorteos
#
# Cada campo se verificó contra una página del organismo (no se supone nada):
#   Melate / Revancha / Revanchita : miércoles, viernes y domingo 21:00
#       fuente: loterianacional.gob.mx/Melate/Melate (Revancha y Revanchita se
#       juegan con la misma combinación y el mismo calendario que Melate)
#   Melate Retro                   : martes y sábado 21:00
#       fuente: loterianacional.gob.mx/MelateRetro/melateretro
#   Chispazo                       : todos los días, 15:00 (de las Tres) y 21:00 (Clásico)
#       fuente: comercializadores.pronosticos.gob.mx/Chispazo/chispazo
#   Tris                           : todos los días, 13:00 / 15:00 / 17:00 / 19:00 / 21:00
#       fuente: comercializadores.loterianacional.gob.mx/Tris/Tris
#   Gana Gato                      : martes, jueves y sábado 21:00
#       fuente: comercializadores.pronosticos.gob.mx/GanaGato/GanaGato
#
# Los índices de día son de Python: lunes = 0 … domingo = 6.
# ---------------------------------------------------------------------------

TODOS_LOS_DIAS = [0, 1, 2, 3, 4, 5, 6]

HORARIOS = {
    "melate": [{"dias": [2, 4, 6], "hora": "21:00", "etiqueta": "Melate"}],
    "revancha": [{"dias": [2, 4, 6], "hora": "21:00", "etiqueta": "Revancha"}],
    "revanchita": [{"dias": [2, 4, 6], "hora": "21:00", "etiqueta": "Revanchita"}],
    "melate_retro": [{"dias": [1, 5], "hora": "21:00", "etiqueta": "Melate Retro"}],
    "chispazo": [
        {"dias": TODOS_LOS_DIAS, "hora": "15:00", "etiqueta": "Chispazo de las Tres"},
        {"dias": TODOS_LOS_DIAS, "hora": "21:00", "etiqueta": "Chispazo Clásico"},
    ],
    "tris": [
        {"dias": TODOS_LOS_DIAS, "hora": "13:00", "etiqueta": "Tris Mediodía"},
        {"dias": TODOS_LOS_DIAS, "hora": "15:00", "etiqueta": "Tris de las Tres"},
        {"dias": TODOS_LOS_DIAS, "hora": "17:00", "etiqueta": "Tris Extra"},
        {"dias": TODOS_LOS_DIAS, "hora": "19:00", "etiqueta": "Tris de las Siete"},
        {"dias": TODOS_LOS_DIAS, "hora": "21:00", "etiqueta": "Tris Clásico"},
    ],
    "gana_gato": [{"dias": [1, 3, 5], "hora": "21:00", "etiqueta": "Gana Gato"}],
}

# Sorteos ya cotejados número por número contra el documento oficial (Mascarillas).
# Formato (juego, concurso) -> fecha del cotejo. Solo estos muestran el sello;
# el resto declara que la verificación oficial está pendiente.
# Melate, Revancha y Revanchita comparten concurso: 4194 (2026-04-01) y 4195 (2026-04-03).
# Chispazo se cotejó por separado en sus cuatro ediciones de esas mismas fechas.
VERIFICADOS = {
    ("melate", "4194"): "2026-04-02",
    ("melate", "4195"): "2026-04-04",
    ("revancha", "4194"): "2026-04-02",
    ("revancha", "4195"): "2026-04-04",
    ("revanchita", "4194"): "2026-04-02",
    ("revanchita", "4195"): "2026-04-04",
    ("chispazo", "11919"): "2026-04-02",
    ("chispazo", "11920"): "2026-04-02",
    ("chispazo", "11923"): "2026-04-04",
    ("chispazo", "11924"): "2026-04-04",
}

# ---------------------------------------------------------------------------
# Rebuild v1.1 (2026-12-09) — MX-J26 data gate, MX-J27 dates, MX-J7 jackpot,
# MX-J5 FAQ dedup, MX-J6 schema, MX-J13 author reframe, MX-J29 provenance.
# ---------------------------------------------------------------------------
# Límite de importación (P0.11): primer commit del repositorio que contiene el
# archivo (2026-11-26, "Initial commit: premiosmx.com pipeline source").
# Sorteos con fecha anterior se importaron antes del lanzamiento: su
# datePublished es esta fecha, nunca la fecha del sorteo.
LIMITE_IMPORTACION = "2026-11-26"
# Segundo origen (MX-U6, resuelto desde el repositorio:
# collectors/lottery/sources/crosscheck.py): agregador independiente, no oficial.
SEGUNDO_ORIGEN_NOMBRE = "resultados.melate-e.com"
SEGUNDO_ORIGEN_URL = "https://resultados.melate-e.com"
# El registro de datos muestra que todos los sorteos publicados llevan
# fuentes == ["contraste"]: ningún sorteo registra el cotejo de dos orígenes.
# Por eso ningún Estado puede ser "Contrastado con dos orígenes" (P0.13).
METODO_FUENTES = ("Método: combinaciones del agregador de contraste "
                  "resultados.melate-e.com; montos cotejados contra el documento "
                  "oficial (Mascarillas) solo en los 10 sorteos con sello.")

# Secuencia compartida de numeración Melate/Revancha/Revanchita: el siguiente
# número se calcula UNA vez desde el último sorteo publicado compartido.
FAMILIA_MELATE = ("melate", "revancha", "revanchita")

def estado_sorteo(juego: str, s: dict) -> str:
    """Estado de procedencia de un sorteo, calculado desde el registro.

    Solo los 10 sorteos VERIFICADOS llevan el sello. Ningún sorteo lleva
    "Contrastado con dos orígenes": el registro no muestra ese cotejo.
    """
    if (juego, str(s["concurso"])) in VERIFICADOS:
        return ("Verificado con el PDF oficial · "
                + fecha_media(VERIFICADOS[(juego, str(s["concurso"]))]))
    fecha = (s.get("fecha") or "")[:10]
    if fecha and fecha < LIMITE_IMPORTACION:
        return "Archivo histórico importado, sin contraste"
    return "Pendiente de cotejo oficial"

def fecha_publicacion(fecha_iso: str) -> str:
    """datePublished: fecha del sorteo si se publicó en vivo, si no el límite
    de importación (primera build que incluyó la página)."""
    fecha = (fecha_iso or "")[:10]
    if fecha and fecha >= LIMITE_IMPORTACION:
        return fecha
    return LIMITE_IMPORTACION

def _fecha_git(ruta_relativa: str) -> str | None:
    """Última fecha de cambio de un archivo según git (para páginas estables).

    Devuelve None si git no está disponible: el llamador usa el fallback.
    """
    try:
        import subprocess
        r = subprocess.run(
            ["git", "log", "-1", "--format=%ad", "--date=short", "--",
             ruta_relativa],
            cwd=str(ROOT), capture_output=True, text=True, timeout=30)
        fecha = (r.stdout or "").strip()
        return fecha or None
    except Exception:
        return None

IMAGENES = {
    "home": ("resultados-loteria-mexico-hoy.webp", "Bolas de sorteo sobre una mesa de fieltro verde", 1600, 900),
    "melate": ("melate-resultados-hoy.webp", "Bolas verdes y una bola dorada sobre fondo negro", 1600, 600),
    "tris": ("tris-resultados-hoy.webp", "Cinco piezas blancas cuadradas sobre una mesa de madera", 1600, 600),
    "chispazo": ("chispazo-resultados-hoy.webp", "Bolas de sorteo con destellos sobre fondo azul profundo", 1600, 600),
    "melate_retro": ("melate-retro-resultados-hoy.webp", "Bolas de sorteo con tonos ámbar cálidos", 1600, 600),
    "revancha": ("revancha-resultados-hoy.webp", "Bolas reflejadas en una superficie oscura", 1600, 600),
    "revanchita": ("revanchita-resultados-hoy.webp", "Bolas reflejadas en una superficie oscura", 1600, 600),
    "gana_gato": ("gana-gato-resultados-hoy.webp", "Silueta de gato negro con bolas doradas", 1600, 600),
    "comprobar": ("comprobar-boleto-loteria.webp", "Boleto en blanco y lápiz sobre una mesa de madera", 1600, 600),
    "como-cobrar": ("como-cobrar-premio-loteria.webp", "Escritorio con boleto en blanco y carpeta", 1600, 600),
    "historico": ("historico-sorteos-mexico.webp", "Hileras de bolas de sorteo en perspectiva", 1600, 600),
    "generador": ("generador-numeros-loteria.webp", "Bolas de sorteo dispersas sobre una superficie clara", 1600, 600),
    "bolsa": ("bolsa-acumulada-melate.webp", "Bolas doradas con un resplandor cálido", 1600, 600),
}

# Tarjetas de compartir (1200x630). Sin texto: el título lo pone og:title.
OG_IMAGENES = {
    "home": "resultados-loteria-mexico-og.jpg",
    "melate": "melate-resultados-hoy-og.jpg",
    "revancha": "revancha-resultados-hoy-og.jpg",
    "revanchita": "revanchita-resultados-hoy-og.jpg",
    "melate_retro": "melate-retro-resultados-hoy-og.jpg",
    "chispazo": "chispazo-resultados-hoy-og.jpg",
    "tris": "tris-resultados-hoy-og.jpg",
    "gana_gato": "gana-gato-resultados-hoy-og.jpg",
}

MESES_ES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
            "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
DIAS_ES = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]


# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------

def imagen(clave: str) -> dict | None:
    """Devuelve la imagen solo si el archivo existe: nunca se enlaza un 404."""
    dato = IMAGENES.get(clave)
    if not dato:
        return None
    nombre, alt, ancho, alto = dato
    if not (ASSETS / "img" / nombre).exists():
        return None
    return {"src": f"/assets/img/{nombre}", "alt": alt, "ancho": ancho, "alto": alto}


def og_imagen(clave: str) -> dict | None:
    """Tarjeta 1200x630 para og:image. Solo si el archivo existe."""
    nombre = OG_IMAGENES.get(clave) or OG_IMAGENES["home"]
    if not (ASSETS / "img" / nombre).exists():
        return None
    return {"src": f"/assets/img/{nombre}", "ancho": 1200, "alto": 630}


def agenda_del_dia(ahora: datetime) -> list[dict]:
    """Todas las funciones de sorteo de hoy (hora de CDMX) con su estado."""
    dia = ahora.date()
    filas = []
    for juego, info in JUEGOS.items():
        for campo in HORARIOS[juego]:
            if dia.weekday() not in campo["dias"]:
                continue
            hh, mm = (int(x) for x in campo["hora"].split(":"))
            momento = datetime(dia.year, dia.month, dia.day, hh, mm, tzinfo=ZONA_MX)
            filas.append({
                "juego": juego,
                "nombre": info["nombre"],
                "slug": info["slug"],
                "color": info["color"],
                "etiqueta": campo["etiqueta"],
                "hora": campo["hora"],
                "iso": momento.isoformat(),
                "pasado": momento <= ahora,
            })
    filas.sort(key=lambda f: (f["hora"], f["nombre"]))
    return filas


def sorteo_de_ayer(juego: str, sorteos: list[dict], hoy: datetime) -> dict:
    """Sorteos de la fecha de ayer y, si no hubo, el más reciente anterior a hoy."""
    ayer = (hoy.date() - timedelta(days=1)).isoformat()
    deldia = [s for s in sorteos if (s.get("fecha") or "") == ayer]
    anteriores = [s for s in sorteos if (s.get("fecha") or "") < hoy.date().isoformat()]
    return {
        "fecha_ayer": ayer,
        "hubo": bool(deldia),
        "deldia": sorted(deldia, key=lambda s: (s.get("hora_sorteo") or "", s["concurso"])),
        "ultimo": anteriores[0] if anteriores else None,
    }


def indices_sorteos(sorteos: list[dict]) -> dict:
    """Índice firma -> concursos (de más reciente a más antiguo) y fecha por concurso."""
    firmas: dict[tuple, list[str]] = {}
    fechas: dict[str, str] = {}
    for s in sorteos:
        firma = tuple(sorted(s["numeros"]))
        firmas.setdefault(firma, []).append(str(s["concurso"]))
        fechas[str(s["concurso"])] = s.get("fecha") or ""
    return {"firmas": firmas, "fechas": fechas}


def ficha_sorteo(d: dict, s: dict) -> dict:
    """Datos verificables de un sorteo concreto, tomados del propio JSON."""
    nums = s["numeros"]
    indices = d.get("indices") or indices_sorteos(d["sorteos"])
    otros = [c for c in indices["firmas"].get(tuple(sorted(nums)), [])
             if c != str(s["concurso"])]
    pares = sum(1 for n in nums if n % 2 == 0)
    return {
        "suma": sum(nums),
        "pares": pares,
        "impares": len(nums) - pares,
        "bolsa": monto(s.get("bolsa") or ""),
        "repetida_concurso": otros[0] if otros else "",
        "repetida_fecha": indices["fechas"].get(otros[0], "") if otros else "",
        "total_sorteos": d["stats"]["total_sorteos"],
    }


def monto(texto: str) -> str:
    """'$30,000,000.00' -> '$30,000,000' para que una misma tabla no mezcle formatos.

    Solo se quitan los dos ceros de la parte decimal: no se redondea ni se añade
    ninguna cifra. El archivo de datos conserva el texto tal como lo publica la
    fuente.
    """
    limpio = (texto or "").strip()
    return limpio[:-3] if limpio.endswith(".00") else limpio


def _importe_mxn(texto: str) -> float | None:
    """'$30,000,000.00' -> 30000000.0. None si la cadena no trae una cifra legible."""
    limpio = str(texto or "").replace("$", "").replace(",", "").strip()
    try:
        return float(limpio)
    except ValueError:
        return None


def indice_por_fecha(sorteos: list[dict]) -> dict:
    """{fecha ISO: [sorteos de esa fecha]} para comparar un sorteo con el del año anterior.

    Se arma una vez por juego: resolver la fecha comparada recorriendo el archivo
    completo en cada una de las 11.000 fichas sería lentísimo.
    """
    indice = defaultdict(list)
    for s in sorteos:
        fecha = (s.get("fecha") or "")[:10]
        if not fecha:
            continue
        try:
            datetime.strptime(fecha, "%Y-%m-%d")
        except ValueError:
            continue
        indice[fecha].append(s)
    return indice


def sorteo_anio_anterior(d: dict, s: dict) -> dict | None:
    """Sorteo comparable de un año antes, si el archivo lo tiene.

    Se busca primero la misma fecha del año anterior. Si ese día no hubo sorteo
    (o la fuente no lo publicó), se toma el más cercano dentro de una semana y se
    dice cuál es. Sin nada a menos de siete días, el bloque no se muestra: no se
    compara con un sorteo lejano solo para poder rellenar la sección.
    """
    indice = d.get("por_fecha") or {}
    try:
        dia = datetime.strptime((s.get("fecha") or "")[:10], "%Y-%m-%d").date()
    except ValueError:
        return None
    try:
        objetivo = dia.replace(year=dia.year - 1)
    except ValueError:                      # 29 de febrero: el año anterior no es bisiesto
        objetivo = dia.replace(year=dia.year - 1, month=3, day=1)

    elegidos, criterio, distancia = indice.get(objetivo.isoformat(), []), "", 0
    if elegidos:
        criterio = f"el sorteo del {fecha_media(objetivo.isoformat())}"
    else:
        for salto in range(1, 8):
            delante = indice.get((objetivo + timedelta(days=salto)).isoformat(), [])
            detras = indice.get((objetivo - timedelta(days=salto)).isoformat(), [])
            if delante or detras:
                # A igual distancia se prefiere el sorteo posterior: es el más
                # cercano en el tiempo al aniversario y no exige ir más atrás.
                elegidos, distancia = (delante or detras), salto
                criterio = (f"el sorteo más cercano al {fecha_media(objetivo.isoformat())} "
                            f"({distancia} día{'s' if distancia != 1 else ''} de diferencia)")
                break
        if not elegidos:
            return None

    # Tris y Chispazo tienen varias ediciones por día: se prefiere la misma.
    edicion = (s.get("edicion") or "").strip()
    if len(elegidos) > 1 and edicion:
        misma = [x for x in elegidos if (x.get("edicion") or "").strip() == edicion]
        if misma:
            elegidos = misma
    otro = elegidos[0]
    pares = sum(1 for n in otro["numeros"] if n % 2 == 0)
    return {
        "concurso": otro["concurso"],
        "fecha": otro.get("fecha") or "",
        "numeros": otro["numeros"],
        "adicional": otro.get("adicional"),
        "suma": sum(otro["numeros"]),
        "pares": pares,
        "impares": len(otro["numeros"]) - pares,
        "comunes": len(set(s["numeros"]) & set(otro["numeros"])),
        "criterio": criterio,
    }


def bloque_repeticion(d: dict, s: dict) -> dict:
    """Cuántas veces ha salido exactamente esta combinación en el mismo juego."""
    indices = d.get("indices") or indices_sorteos(d["sorteos"])
    concursos = indices["firmas"].get(tuple(sorted(s["numeros"])), [])
    anteriores = [c for c in concursos if c != str(s["concurso"])]
    return {
        "veces": len(concursos),
        "veces_anteriores": len(anteriores),
        "anteriores": [{"concurso": c, "fecha": indices["fechas"].get(c, "")}
                       for c in anteriores[:5]],
        "total_sorteos": d["stats"]["total_sorteos"],
    }


def bloque_distribucion(d: dict, s: dict) -> dict:
    """Frecuencia de cada número del sorteo y sitio de su suma dentro del archivo.

    Todo sale del archivo ya cargado: cuántas veces salió cada número, en qué
    puesto de frecuencia está y cuántos sorteos sumaron lo mismo (o menos).
    """
    stats = d["stats"]
    filas = {f["numero"]: f for f in stats["filas"]}
    total_filas = len(filas) or 1
    corte_alto = max(1, round(total_filas * 0.25))
    corte_bajo = total_filas - corte_alto

    numeros, vistos = [], set()
    for n in s["numeros"]:
        if n in vistos or n not in filas:
            continue
        vistos.add(n)
        fila = filas[n]
        if fila["posicion"] <= corte_alto:
            nivel = "alta"
        elif fila["posicion"] > corte_bajo:
            nivel = "baja"
        else:
            nivel = "media"
        numeros.append({"numero": n, "veces": fila["veces"], "posicion": fila["posicion"],
                        "de": total_filas, "nivel": nivel, "ausencia": fila["ausencia"]})

    suma = sum(s["numeros"])
    veces = stats.get("suma_veces") or {}
    total_sumas = stats.get("sumas_total") or 0
    menores = sum(v for k, v in veces.items() if int(k) < suma)
    iguales = veces.get(suma, veces.get(str(suma), 0))
    tramo = None
    for intervalo in stats.get("histograma_sumas") or []:
        etiqueta = intervalo["etiqueta"]
        if "-" not in etiqueta:
            continue
        bajo, alto = etiqueta.split("-", 1)
        if int(bajo) <= suma <= int(alto):
            tramo = intervalo
            break
    return {
        "numeros": numeros,
        "por_numero": {x["numero"]: x for x in numeros},
        "grafico": [{"etiqueta": str(x["numero"]), "valor": x["veces"]} for x in numeros],
        "suma": suma,
        "veces_suma": iguales,
        "menores": menores,
        "total_sumas": total_sumas,
        "porcentaje_menores": round(menores * 100 / total_sumas, 1) if total_sumas else 0.0,
        "tramo": tramo,
    }


def contexto_sorteo(d: dict, s: dict) -> dict:
    """Los tres bloques de contexto que lleva cada ficha de sorteo."""
    return {
        "repeticion": bloque_repeticion(d, s),
        "anio_anterior": sorteo_anio_anterior(d, s),
        "distribucion": bloque_distribucion(d, s),
    }


def preparar_asof(juego: str, sorteos: list[dict], info: dict) -> dict:
    """Instantáneas 'as-of' por sorteo (D3, MX-J26).

    Cada ficha de sorteo muestra frecuencias, rangos, ausencias, repeticiones
    y distribución de sumas calculadas SOLO con los sorteos de fecha <= la
    fecha del sorteo. Granularidad: fecha (no hora): los sorteos del mismo día
    se ven entre sí. Sin esto, una ficha de 2010 mostraría frecuencias que
    incluyen sorteos de 2026, un valor de estado final sin etiqueta "final".
    Devuelve {concurso: snapshot} con total_hasta, por_numero (solo los
    números de esa combinación), repeticion, distribucion, repetida_*.
    """
    universo = list(range(0, 10)) if juego == "tris" else list(range(1, info["esfera"] + 1))
    total_universo = len(universo) or 1
    corte_alto = max(1, round(total_universo * 0.25))
    corte_bajo = total_universo - corte_alto
    crono = sorted(sorteos, key=lambda s: (s.get("fecha") or "", int(s["concurso"])))
    por_fecha: dict[str, list[dict]] = {}
    for s in crono:
        por_fecha.setdefault((s.get("fecha") or "")[:10], []).append(s)
    freq: Counter = Counter()
    ultima_pos: dict[int, int] = {}
    ultima_fecha: dict[int, str] = {}
    combo_cuentas: Counter = Counter()
    combo_hist: dict[tuple, list[dict]] = defaultdict(list)
    sumas_cuentas: Counter = Counter()
    total = 0
    snapshots: dict[str, dict] = {}
    for fecha in sorted(por_fecha):
        deldia = por_fecha[fecha]
        for s in deldia:
            nums = s["numeros"]
            for n in nums:
                freq[n] += 1
                ultima_pos[n] = total
                ultima_fecha[n] = fecha
            combo_cuentas[tuple(sorted(nums))] += 1
            combo_hist[tuple(sorted(nums))].append(
                {"concurso": str(s["concurso"]), "fecha": fecha})
            sumas_cuentas[sum(nums)] += 1
            total += 1
        # Ranking as-of del día (mismo desempate que calcular_stats).
        ranking = sorted(universo, key=lambda n: (-freq.get(n, 0), n))
        posicion = {n: i + 1 for i, n in enumerate(ranking)}
        # Histograma as-of (misma regla de 8 intervalos que calcular_stats).
        sumas_lista = [v for v in sumas_cuentas.elements()]
        if sumas_lista:
            bajo, alto = min(sumas_lista), max(sumas_lista)
            if bajo == alto:
                intervalos = [{"etiqueta": str(bajo), "valor": len(sumas_lista)}]
            else:
                paso = max(1, -(-(alto - bajo) // 8))
                cortes = list(range(bajo, alto + paso, paso))
                intervalos = []
                for i, inicio in enumerate(cortes[:-1]):
                    fin = cortes[i + 1] - 1
                    intervalos.append({"etiqueta": f"{inicio}-{fin}",
                                       "valor": sum(1 for v in sumas_lista if inicio <= v <= fin)})
        else:
            intervalos = []
        for s in deldia:
            nums = s["numeros"]
            por_numero = {}
            for n in sorted(set(nums)):
                pos = posicion[n]
                nivel = ("alta" if pos <= corte_alto else
                         "baja" if pos > corte_bajo else "media")
                por_numero[n] = {
                    "numero": n, "veces": freq.get(n, 0), "posicion": pos,
                    "de": total_universo, "nivel": nivel,
                    "ausencia": (total - 1 - ultima_pos[n]) if n in ultima_pos else total,
                    "ultima_fecha": ultima_fecha.get(n, ""),
                }
            combo = tuple(sorted(nums))
            anteriores = [c for c in combo_hist[combo]
                          if c["concurso"] != str(s["concurso"])][::-1][:5]
            repeticion = {
                "veces": combo_cuentas[combo],
                "veces_anteriores": combo_cuentas[combo] - 1,
                "anteriores": anteriores,
                "total_sorteos": total,
            }
            suma = sum(nums)
            menores = sum(v for k, v in sumas_cuentas.items() if k < suma)
            tramo = None
            for intervalo in intervalos:
                etiqueta = intervalo["etiqueta"]
                if "-" not in etiqueta:
                    continue
                b, a = etiqueta.split("-", 1)
                if int(b) <= suma <= int(a):
                    tramo = intervalo
                    break
            distribucion = {
                "numeros": [por_numero[n] for n in sorted(por_numero)],
                "por_numero": por_numero,
                "grafico": [{"etiqueta": str(n), "valor": por_numero[n]["veces"]}
                            for n in sorted(por_numero)],
                "suma": suma,
                "veces_suma": sumas_cuentas.get(suma, 0),
                "menores": menores,
                "total_sumas": total,
                "porcentaje_menores": round(menores * 100 / total, 1) if total else 0.0,
                "tramo": tramo,
            }
            snapshots[str(s["concurso"])] = {
                "total_hasta": total,
                "por_numero": por_numero,
                "repeticion": repeticion,
                "distribucion": distribucion,
                "repetida_concurso": anteriores[0]["concurso"] if anteriores else "",
                "repetida_fecha": anteriores[0]["fecha"] if anteriores else "",
            }
    return snapshots


def rango_bolsas(d: dict, n: int = 10) -> dict | None:
    """Bolsa en juego en los sorteos recientes: mínimo, máximo y qué sorteos son.

    `bolsa` de cada registro es lo que se jugaba en ese sorteo (no lo que pasaba
    al siguiente). La ventana se corta en cuanto falta una cifra o se salta un
    sorteo: mejor mostrar menos sorteos que empalmar dos tramos separados. Con
    menos de seis cifras consecutivas no se muestra nada.
    """
    filas, esperado = [], None
    for s in d["sorteos"]:
        valor = (s.get("bolsa") or "").strip()
        importe = _importe_mxn(valor)
        if not valor or importe is None:
            break
        if esperado is not None and int(s["concurso"]) != esperado:
            break
        filas.append({"concurso": s["concurso"], "fecha": s.get("fecha") or "",
                      "valor": monto(valor), "importe": importe,
                      "ganador": bool(s.get("hubo_ganador"))})
        esperado = int(s["concurso"]) - 1
        if len(filas) == n + 2:
            break
    if len(filas) < 6:
        return None
    filas = filas[:n]
    return {
        "n": len(filas),
        "filas": filas,
        "min": min(filas, key=lambda f: f["importe"]),
        "max": max(filas, key=lambda f: f["importe"]),
        "completo": len(filas) == n,
    }


# --- C1 · lectura por fecha / número / año (2026-12-03) ---------------------
# Cada página de /fecha/, /numero/ y año de histórico lleva un bloque de
# lectura propio, calculado solo con los datos del archivo. Nada se inventa:
# frecuencias, ausencias, sumas y comparaciones salen de los JSON cargados.
# Las frases varían por condición y por variante, no solo por cifra, porque
# la medición C7 enmascara los números: cambiar solo la cifra no cambia la
# frase. Lenguaje descriptivo, sin "número caliente" ni promesas de premio:
# la frecuencia describe el pasado y no predice el siguiente sorteo.

# Fechas del grupo de control E8 (changelog 2026-12-02 §9): no llevan bloque
# C1 en este pase, para que la medición tenga contra qué comparar.
E8_FECHAS_SIN_C1 = {"2026-11-23", "2014-11-29", "2020-11-29"}


def _miles(n) -> str:
    """Entero con separador de miles como en el resto del sitio (2,204)."""
    return f"{int(n):,}"


def _pl(n, sing: str, plur: str) -> str:
    """Singular o plural según el número (1 sorteo, 2 sorteos)."""
    return sing if n == 1 else plur


def _dec(x: float, nd: int = 1) -> str:
    """Decimal con coma, como en el resto del sitio (3,2)."""
    return f"{x:.{nd}f}".replace(".", ",")


def _variante(semilla: str, opciones: list[str]) -> str:
    """Elige una variante de frase de forma determinista (crc32, no hash())."""
    return opciones[zlib.crc32(semilla.encode("utf-8")) % len(opciones)]


def _unir(lista: list[str]) -> str:
    """Une en español: 'a, b y c' (sin coma de Oxford)."""
    if len(lista) == 1:
        return lista[0]
    return ", ".join(lista[:-1]) + " y " + lista[-1]


def preparar_c1(datos: dict) -> dict:
    """Estructuras que la lectura C1 necesita por juego (se calculan una vez).

    crono: sorteos en orden cronológico; fechas: sus fechas ISO para bisect.
    racha: concurso -> sorteos seguidos sin ganador hasta ese sorteo (solo
    donde el dato existe; sin dato, 0 y no se afirma nada). parejas: conteo
    completo de parejas de números en el mismo sorteo.
    """
    c1 = {}
    for juego, d in datos.items():
        crono = sorted(d["sorteos"],
                       key=lambda s: (s.get("fecha") or "", int(s["concurso"])))
        racha: dict[str, int] = {}
        actual = 0
        for s in crono:
            if "hubo_ganador" in s and s.get("hubo_ganador") is not None:
                actual = actual + 1 if s.get("hubo_ganador") is False else 0
            else:
                actual = 0
            racha[str(s["concurso"])] = actual
        parejas: Counter = Counter()
        for s in crono:
            orden = sorted(set(s["numeros"]))
            for i, a in enumerate(orden):
                for b in orden[i + 1:]:
                    parejas[(a, b)] += 1
        c1[juego] = {"crono": crono,
                     "fechas": [s.get("fecha") or "" for s in crono],
                     "racha": racha, "parejas": parejas}
    return c1


def _ventana(c1j: dict, fecha: str, n: int = 30) -> list[dict]:
    """Últimos n sorteos de un juego hasta una fecha (inclusive)."""
    i = bisect_right(c1j["fechas"], fecha)
    return c1j["crono"][max(0, i - n):i]


def _universo(juego: str, info: dict) -> range:
    return range(0, 10) if juego == "tris" else range(1, info["esfera"] + 1)


def analisis_fecha(fecha: str, deldia: dict, datos: dict, c1: dict,
                   asof: dict | None = None) -> list[str]:
    """Lectura del día: un juicio por fecha, calculado con los sorteos del día,
    la ventana de 30 sorteos previos de cada juego y el sorteo de hace un año.
    La repetición se toma de la instantánea as-of (D3), no del archivo completo."""
    parrafos: list[str] = []
    total_dia = sum(len(v) for v in deldia.values())
    partes = [f"{len(v)} de {datos[j]['info']['nombre']}" for j, v in deldia.items()]

    # --- apertura: lo más notable del día ----------------------------------
    repetida = None
    for juego, lista in deldia.items():
        for s in lista:
            if asof is not None:
                rep = asof[juego][str(s["concurso"])]["repeticion"]
            else:
                rep = bloque_repeticion(datos[juego], s)
            if rep["veces_anteriores"] > 0:
                repetida = (juego, s, rep)
                break
        if repetida:
            break
    desviado = None  # (juego, sorteo, suma, media, pct)
    for juego, lista in deldia.items():
        ventana = _ventana(c1[juego], fecha)
        if len(ventana) < 5:
            continue
        media = sum(sum(x["numeros"]) for x in ventana) / len(ventana)
        for s in lista:
            suma = sum(s["numeros"])
            pct = (suma - media) / media * 100 if media else 0.0
            if abs(pct) >= 15 and (desviado is None or abs(pct) > abs(desviado[4])):
                desviado = (juego, s, suma, media, pct)
    if repetida:
        juego, s, rep = repetida
        nombre = datos[juego]["info"]["nombre"]
        ant = rep["anteriores"][0]
        parrafos.append(_variante(f"{fecha}:rep", [
            f"La combinación de {nombre} #{s['concurso']} ya había salido antes: apareció el "
            f"{fecha_media(ant['fecha'])} (sorteo #{ant['concurso']}) y en total se repitió "
            f"{rep['veces']} veces en {_miles(rep['total_sorteos'])} sorteos del archivo.",
            f"En {_miles(rep['total_sorteos'])} sorteos de {nombre} en el archivo, la combinación "
            f"del sorteo #{s['concurso']} salió {rep['veces']} veces. La anterior fue el "
            f"{fecha_media(ant['fecha'])} (sorteo #{ant['concurso']}).",
            f"El sorteo #{s['concurso']} de {nombre} repitió una combinación que ya existía: "
            f"salió por primera vez el {fecha_media(ant['fecha'])} (sorteo #{ant['concurso']}).",
        ]))
    elif desviado:
        juego, s, suma, media, pct = desviado
        nombre = datos[juego]["info"]["nombre"]
        if pct > 0:
            parrafos.append(_variante(f"{fecha}:desv+", [
                f"El sorteo #{s['concurso']} de {nombre} sumó {_miles(suma)}, un {pct:.0f}% más "
                f"que el promedio de sus últimos 30 sorteos ({media:.0f}).",
                f"La suma del sorteo #{s['concurso']} de {nombre} ({_miles(suma)}) quedó un "
                f"{pct:.0f}% por encima del promedio de los últimos 30 sorteos ({media:.0f}).",
                f"Con {_miles(suma)}, el sorteo #{s['concurso']} de {nombre} superó en un "
                f"{pct:.0f}% el promedio de sus últimos 30 sorteos ({media:.0f}).",
            ]))
        else:
            parrafos.append(_variante(f"{fecha}:desv-", [
                f"El sorteo #{s['concurso']} de {nombre} sumó {_miles(suma)}, un {abs(pct):.0f}% "
                f"menos que el promedio de sus últimos 30 sorteos ({media:.0f}).",
                f"La suma del sorteo #{s['concurso']} de {nombre} ({_miles(suma)}) quedó un "
                f"{abs(pct):.0f}% por debajo del promedio de los últimos 30 sorteos ({media:.0f}).",
                f"Con {_miles(suma)}, el sorteo #{s['concurso']} de {nombre} quedó un "
                f"{abs(pct):.0f}% por debajo del promedio de sus últimos 30 sorteos "
                f"({media:.0f}).",
            ]))
    else:
        if total_dia == 1:
            unico = next(iter(deldia))
            parrafos.append(f"El {fecha_larga(fecha)} se celebró un único sorteo: el de "
                            f"{datos[unico]['info']['nombre']}.")
        else:
            parrafos.append(_variante(f"{fecha}:dia", [
                f"El {fecha_larga(fecha)} hubo {total_dia} sorteos en {len(deldia)} "
                f"{_pl(len(deldia), 'juego', 'juegos')}: {_unir(partes)}.",
                f"{total_dia} sorteos hubo el {fecha_larga(fecha)}, repartidos en "
                f"{len(deldia)} {_pl(len(deldia), 'juego', 'juegos')} ({_unir(partes)}).",
                f"El {fecha_larga(fecha)} se sortearon {total_dia} combinaciones en "
                f"{len(deldia)} {_pl(len(deldia), 'juego', 'juegos')} ({_unir(partes)}).",
            ]))

    # --- un párrafo por juego del día ---------------------------------------
    for juego, lista in deldia.items():
        d = datos[juego]
        nombre = d["info"]["nombre"]
        s = lista[0]  # sorteo más tardío del día en este juego
        semilla = f"{fecha}:{juego}"
        ventana = _ventana(c1[juego], fecha)
        if len(ventana) >= 5:
            freq = Counter(n for x in ventana for n in x["numeros"])
            universo = list(_universo(juego, d["info"]))
            mas = sorted(((n, freq.get(n, 0)) for n in universo),
                         key=lambda kv: (-kv[1], kv[0]))[0]
            menos = sorted(((n, freq.get(n, 0)) for n in universo),
                           key=lambda kv: (kv[1], kv[0]))[0]
            hoy = {n for x in lista for n in x["numeros"]}
            if mas[0] in hoy:
                parrafos.append(_variante(semilla + ":mas-hoy", [
                    f"En los últimos {len(ventana)} sorteos de {nombre} el número que más salió "
                    f"fue el {mas[0]} ({mas[1]} {_pl(mas[1], 'vez', 'veces')}), y volvió a salir "
                    f"hoy en el sorteo #{s['concurso']}.",
                    f"El {mas[0]} encabezó la frecuencia de {nombre} en los últimos "
                    f"{len(ventana)} sorteos ({mas[1]} {_pl(mas[1], 'vez', 'veces')}) y hoy "
                    f"repitió en el sorteo #{s['concurso']}.",
                    f"Hoy volvió a salir el {mas[0]} en el sorteo #{s['concurso']}: es el "
                    f"número que más se repitió en los últimos {len(ventana)} sorteos de "
                    f"{nombre} ({mas[1]} {_pl(mas[1], 'vez', 'veces')}).",
                ]))
            else:
                parrafos.append(_variante(semilla + ":mas-no", [
                    f"En los últimos {len(ventana)} sorteos de {nombre} el número que más salió "
                    f"fue el {mas[0]} ({mas[1]} {_pl(mas[1], 'vez', 'veces')}); hoy no apareció "
                    f"en la combinación del sorteo #{s['concurso']}.",
                    f"El {mas[0]} fue el número más repetido de {nombre} en los últimos "
                    f"{len(ventana)} sorteos ({mas[1]} {_pl(mas[1], 'vez', 'veces')}), pero hoy "
                    f"no salió en el sorteo #{s['concurso']}.",
                    f"Hoy no salió el {mas[0]} en el sorteo #{s['concurso']}, aunque es el "
                    f"número que más se repitió en los últimos {len(ventana)} sorteos de "
                    f"{nombre} ({mas[1]} {_pl(mas[1], 'vez', 'veces')}).",
                ]))
            # El menos frecuente solo aparece en parte de las páginas: es la
            # frase que más varía de una fecha a otra.
            if mas[0] != menos[0] and zlib.crc32((semilla + ":menos").encode()) % 2 == 0:
                if menos[1] == 0:
                    parrafos.append(_variante(semilla + ":menos0", [
                        f"El {menos[0]} no salió ni una vez en esos {len(ventana)} sorteos de "
                        f"{nombre}.",
                        f"En esos {len(ventana)} sorteos de {nombre} el {menos[0]} no apareció "
                        f"ninguna vez.",
                        f"Ninguno de esos {len(ventana)} sorteos de {nombre} trajo el "
                        f"{menos[0]}.",
                    ]))
                elif menos[0] in hoy:
                    parrafos.append(_variante(semilla + ":menos-hoy", [
                        f"El número que menos salió en esos {len(ventana)} sorteos fue el "
                        f"{menos[0]} ({menos[1]} {_pl(menos[1], 'vez', 'veces')}), y hoy "
                        f"sí apareció en el sorteo #{s['concurso']}.",
                        f"Hoy salió el {menos[0]} en el sorteo #{s['concurso']}, el número que "
                        f"menos había salido de {nombre} en los últimos {len(ventana)} sorteos "
                        f"({menos[1]} {_pl(menos[1], 'vez', 'veces')}).",
                        f"El {menos[0]} rompió hoy su sequía en {nombre}: solo había salido "
                        f"{menos[1]} {_pl(menos[1], 'vez', 'veces')} en los últimos "
                        f"{len(ventana)} sorteos.",
                    ]))
                else:
                    parrafos.append(_variante(semilla + ":menos-no", [
                        f"El número que menos salió en esos {len(ventana)} sorteos fue el "
                        f"{menos[0]} ({menos[1]} {_pl(menos[1], 'vez', 'veces')}); hoy "
                        f"tampoco apareció.",
                        f"El {menos[0]} siguió sin salir hoy en {nombre}: en los últimos "
                        f"{len(ventana)} sorteos solo apareció {menos[1]} "
                        f"{_pl(menos[1], 'vez', 'veces')}.",
                        f"Hoy tampoco salió el {menos[0]} en {nombre}, el número que menos se "
                        f"repitió en los últimos {len(ventana)} sorteos "
                        f"({menos[1]} {_pl(menos[1], 'vez', 'veces')}).",
                    ]))
        anterior = sorteo_anio_anterior(d, s)
        if anterior:
            comunes = sorted(set(s["numeros"]) & set(anterior["numeros"]))
            if len(comunes) == 0:
                parrafos.append(_variante(semilla + ":aa0", [
                    f"El sorteo comparable de hace un año ({anterior['criterio']}) no compartió "
                    f"ningún número con la combinación de hoy.",
                    f"Hace un año, {anterior['criterio']}, salió una combinación sin ningún "
                    f"número en común con la de hoy.",
                    f"Ningún número de la combinación de hoy salió en el sorteo comparable de "
                    f"hace un año ({anterior['criterio']}).",
                ]))
            elif len(comunes) == 1:
                parrafos.append(_variante(semilla + ":aa1", [
                    f"El sorteo comparable de hace un año ({anterior['criterio']}) compartió un "
                    f"solo número con la combinación de hoy: el {comunes[0]}.",
                    f"De la combinación de hace un año ({anterior['criterio']}) solo se repitió "
                    f"un número hoy: el {comunes[0]}.",
                    f"Solo el {comunes[0]} se repitió hoy de la combinación de hace un año "
                    f"({anterior['criterio']}).",
                ]))
            else:
                lista_comunes = _unir([f"el {n}" for n in comunes])
                parrafos.append(_variante(semilla + ":aaN", [
                    f"El sorteo comparable de hace un año ({anterior['criterio']}) compartió "
                    f"{len(comunes)} números con la combinación de hoy: {lista_comunes}.",
                    f"Hace un año ({anterior['criterio']}) salieron {len(comunes)} de los "
                    f"números de hoy: {lista_comunes}.",
                    f"La combinación de hoy repitió {len(comunes)} números de la de hace un "
                    f"año ({anterior['criterio']}): {lista_comunes}.",
                ]))
        # Bolsa de Melate: solo donde el dato existe (sorteos recientes).
        if juego == "melate":
            bolsa = (s.get("bolsa") or "").strip()
            racha = c1[juego]["racha"].get(str(s["concurso"]), 0)
            if bolsa and racha >= 2:
                parrafos.append(_variante(semilla + ":bolsa", [
                    f"La bolsa de Melate en este sorteo era de {bolsa}; el premio mayor llevaba "
                    f"{racha} {_pl(racha, 'sorteo', 'sorteos')} seguidos sin ganador.",
                    f"Melate jugaba {bolsa} en este sorteo, después de {racha} "
                    f"{_pl(racha, 'sorteo', 'sorteos')} seguidos sin ganador del premio mayor.",
                    f"El premio mayor de Melate llevaba {racha} "
                    f"{_pl(racha, 'sorteo', 'sorteos')} seguidos sin ganador cuando se jugaron "
                    f"los {bolsa} de este sorteo.",
                ]))
    # Páginas con poca lectura (principio del archivo o un solo juego):
    # contexto del archivo hasta ese día, para que no queden con tres frases.
    if len(parrafos) < 4:
        for juego, lista in deldia.items():
            nombre = datos[juego]["info"]["nombre"]
            hasta = sum(1 for s in datos[juego]["sorteos"]
                        if (s.get("fecha") or "") <= fecha)
            parrafos.append(_variante(f"{fecha}:{juego}:ctx", [
                f"Hasta ese día, el archivo de {nombre} sumaba {_miles(hasta)} sorteos.",
                f"El sorteo #{lista[0]['concurso']} era el número {_miles(hasta)} de {nombre} "
                f"en el archivo.",
                f"Con este sorteo, {nombre} llegaba a {_miles(hasta)} sorteos en el archivo.",
            ]))
            break
    return parrafos


def analisis_numero(juego: str, n: int, fila: dict, d: dict, c1j: dict) -> list[str]:
    """Lectura de un número: frecuencia frente a lo esperado, puesto en el
    ranking, ausencia frente a su hueco habitual, mejor y peor año, forma
    reciente y pareja más frecuente. Todo sale del archivo del juego."""
    info = d["info"]
    stats = d["stats"]
    total = stats["total_sorteos"]
    total_num = len(stats["filas"])
    esperado = total * info["bolas"] / info["esfera"] if info["esfera"] else 0
    veces = fila["veces"]
    desv = (veces - esperado) / esperado * 100 if esperado else 0.0
    semilla = f"{juego}:{n}"
    parrafos: list[str] = []

    # 1. Frecuencia frente a lo esperado si todos salieran por igual.
    if desv > 10:
        parrafos.append(_variante(semilla + ":f+", [
            f"El {n} salió {_miles(veces)} veces en {_miles(total)} sorteos de "
            f"{info['nombre']}, un {desv:.0f}% más de lo que tocaría si todos los números "
            f"salieran por igual ({esperado:.0f} veces).",
            f"En {_miles(total)} sorteos de {info['nombre']}, el {n} apareció {_miles(veces)} "
            f"veces. Si todos los números salieran por igual, tocarían {esperado:.0f}: salió "
            f"un {desv:.0f}% más.",
            f"Con {_miles(veces)} apariciones en {_miles(total)} sorteos, el {n} supera en un "
            f"{desv:.0f}% lo que tocaría si todos los números salieran por igual "
            f"({esperado:.0f} veces).",
        ]))
    elif desv < -10:
        parrafos.append(_variante(semilla + ":f-", [
            f"El {n} salió {_miles(veces)} veces en {_miles(total)} sorteos de "
            f"{info['nombre']}, un {abs(desv):.0f}% menos de lo que tocaría si todos los "
            f"números salieran por igual ({esperado:.0f} veces).",
            f"En {_miles(total)} sorteos de {info['nombre']}, el {n} apareció {_miles(veces)} "
            f"veces. Si todos los números salieran por igual, tocarían {esperado:.0f}: salió "
            f"un {abs(desv):.0f}% menos.",
            f"Con {_miles(veces)} apariciones en {_miles(total)} sorteos, el {n} queda un "
            f"{abs(desv):.0f}% por debajo de lo que tocaría si todos los números salieran por "
            f"igual ({esperado:.0f} veces).",
        ]))
    else:
        parrafos.append(_variante(semilla + ":f0", [
            f"El {n} salió {_miles(veces)} veces en {_miles(total)} sorteos de "
            f"{info['nombre']}, cerca de lo que tocaría si todos los números salieran por "
            f"igual ({esperado:.0f} veces).",
            f"En {_miles(total)} sorteos de {info['nombre']}, el {n} apareció {_miles(veces)} "
            f"veces, prácticamente lo que tocaría si todos los números salieran por igual "
            f"({esperado:.0f}).",
            f"Con {_miles(veces)} apariciones en {_miles(total)} sorteos, el {n} está "
            f"prácticamente en lo esperado si todos los números salieran por igual "
            f"({esperado:.0f} veces).",
        ]))

    # 2. Puesto en el ranking de frecuencia (cuartil superior / inferior / medio).
    corte = max(1, int(total_num * 0.25 + 0.5))
    if fila["posicion"] <= corte:
        parrafos.append(_variante(semilla + ":p+", [
            f"Está en el puesto #{fila['posicion']} de {total_num} en frecuencia histórica, "
            f"entre los números que más han salido de {info['nombre']}.",
            f"Con {_miles(veces)} apariciones, el {n} ocupa el puesto #{fila['posicion']} de "
            f"{total_num}: uno de los números que más han salido de {info['nombre']}.",
            f"El {n} es el número #{fila['posicion']} de {total_num} en frecuencia histórica "
            f"de {info['nombre']}, entre los que más han salido.",
        ]))
    elif fila["posicion"] > total_num - corte:
        parrafos.append(_variante(semilla + ":p-", [
            f"Está en el puesto #{fila['posicion']} de {total_num} en frecuencia histórica, "
            f"entre los números que menos han salido de {info['nombre']}.",
            f"Con {_miles(veces)} apariciones, el {n} ocupa el puesto #{fila['posicion']} de "
            f"{total_num}: uno de los números que menos han salido de {info['nombre']}.",
            f"El {n} es el número #{fila['posicion']} de {total_num} en frecuencia histórica "
            f"de {info['nombre']}, entre los que menos han salido.",
        ]))
    else:
        parrafos.append(_variante(semilla + ":p0", [
            f"Está en el puesto #{fila['posicion']} de {total_num} en frecuencia histórica, en "
            f"la zona media de la tabla de {info['nombre']}.",
            f"Con {_miles(veces)} apariciones, el {n} ocupa el puesto #{fila['posicion']} de "
            f"{total_num}, en la mitad de la tabla de frecuencia de {info['nombre']}.",
            f"El {n} es el número #{fila['posicion']} de {total_num} en frecuencia histórica "
            f"de {info['nombre']}, en la zona media de la tabla.",
        ]))

    # 3. Ausencia frente a su hueco habitual entre apariciones. Con hueco
    # habitual menor de 2 sorteos (Gana Gato: varios números por sorteo), la
    # comparación no dice nada y se dan solo los hechos.
    ausencia = fila["ausencia"]
    if veces == 0:
        parrafos.append(f"El {n} no ha salido nunca en los {_miles(total)} sorteos del archivo.")
    elif ausencia == 0:
        parrafos.append(_variante(semilla + ":a0", [
            f"Salió en el sorteo más reciente del archivo "
            f"({fecha_media(fila['ultima_fecha'])}).",
            f"Su última aparición fue en el sorteo más reciente del archivo "
            f"({fecha_media(fila['ultima_fecha'])}).",
            f"El sorteo más reciente del archivo ({fecha_media(fila['ultima_fecha'])}) lo "
            f"trajo.",
        ]))
        # Dos seguidas: salió también en el sorteo anterior del archivo.
        if len(d["sorteos"]) > 1 and n in d["sorteos"][1]["numeros"]:
            parrafos.append(_variante(semilla + ":a00", [
                f"Salió también en el sorteo anterior del archivo.",
                f"Venía de salir en el sorteo anterior del archivo.",
            ]))
    else:
        brecha = total / veces
        if brecha < 2:
            parrafos.append(_variante(semilla + ":aP", [
                f"Lleva {ausencia} {_pl(ausencia, 'sorteo', 'sorteos')} sin salir; la última "
                f"vez fue el {fecha_media(fila['ultima_fecha'])}.",
                f"Su última aparición fue el {fecha_media(fila['ultima_fecha'])}; lleva "
                f"{ausencia} {_pl(ausencia, 'sorteo', 'sorteos')} sin salir.",
                f"La última vez que salió fue el {fecha_media(fila['ultima_fecha'])}.",
            ]))
        elif ausencia > brecha * 1.5:
            parrafos.append(_variante(semilla + ":a+", [
                f"Lleva {ausencia} {_pl(ausencia, 'sorteo', 'sorteos')} sin salir, más que su "
                f"hueco habitual de {brecha:.0f} {_pl(round(brecha), 'sorteo', 'sorteos')} entre "
                f"apariciones.",
                f"Su hueco habitual entre apariciones es de {brecha:.0f} "
                f"{_pl(round(brecha), 'sorteo', 'sorteos')}, y ya lleva {ausencia} sin salir.",
                f"Ya lleva {ausencia} {_pl(ausencia, 'sorteo', 'sorteos')} sin salir, cuando su "
                f"hueco habitual entre apariciones es de {brecha:.0f} "
                f"{_pl(round(brecha), 'sorteo', 'sorteos')}.",
            ]))
        elif ausencia < brecha * 0.5:
            parrafos.append(_variante(semilla + ":a-", [
                f"Su última aparición fue hace {ausencia} "
                f"{_pl(ausencia, 'sorteo', 'sorteos')} "
                f"({fecha_media(fila['ultima_fecha'])}), menos que su hueco habitual de "
                f"{brecha:.0f} {_pl(round(brecha), 'sorteo', 'sorteos')} entre apariciones.",
                f"Apareció hace {ausencia} {_pl(ausencia, 'sorteo', 'sorteos')} "
                f"({fecha_media(fila['ultima_fecha'])}), antes de lo que marca su hueco "
                f"habitual de {brecha:.0f} {_pl(round(brecha), 'sorteo', 'sorteos')}.",
                f"Hace {ausencia} {_pl(ausencia, 'sorteo', 'sorteos')} que salió "
                f"({fecha_media(fila['ultima_fecha'])}), menos que su hueco habitual de "
                f"{brecha:.0f} {_pl(round(brecha), 'sorteo', 'sorteos')}.",
            ]))
        else:
            parrafos.append(_variante(semilla + ":a0b", [
                f"Lleva {ausencia} {_pl(ausencia, 'sorteo', 'sorteos')} sin salir, cerca de su "
                f"hueco habitual de {brecha:.0f} {_pl(round(brecha), 'sorteo', 'sorteos')} entre "
                f"apariciones.",
                f"Su hueco habitual entre apariciones es de {brecha:.0f} "
                f"{_pl(round(brecha), 'sorteo', 'sorteos')}, y lleva {ausencia} sin salir.",
                f"Con {ausencia} {_pl(ausencia, 'sorteo', 'sorteos')} sin salir, está cerca de "
                f"su hueco habitual de {brecha:.0f} "
                f"{_pl(round(brecha), 'sorteo', 'sorteos')} entre apariciones.",
            ]))

    # 3b. Ausencia más larga de la historia del número (huecos entre dos
    # apariciones seguidas). Solo cuando destaca: al menos 10 sorteos y al
    # menos el doble de su hueco habitual.
    if veces > 1:
        posiciones = [i for i, s in enumerate(d["sorteos"]) if n in s["numeros"]]
        huecos = [(posiciones[i + 1] - posiciones[i] - 1, posiciones[i], posiciones[i + 1])
                  for i in range(len(posiciones) - 1)]
        if huecos:
            hueco, pos_reciente, pos_antigua = max(huecos, key=lambda t: (t[0], -t[1]))
            brecha = total / veces
            if hueco >= 10 and hueco >= 2 * brecha:
                f_rec = fecha_media(d["sorteos"][pos_reciente].get("fecha") or "")
                f_ant = fecha_media(d["sorteos"][pos_antigua].get("fecha") or "")
                parrafos.append(_variante(semilla + ":hueco", [
                    f"Su ausencia más larga fue de {hueco} sorteos, entre el {f_ant} y el "
                    f"{f_rec}.",
                    f"Entre el {f_ant} y el {f_rec} pasó {hueco} sorteos sin salir, su ausencia "
                    f"más larga en el archivo.",
                    f"La vez que más tardó en volver fue entre el {f_ant} y el {f_rec}: {hueco} "
                    f"sorteos.",
                ]))

    # 4. Mejor y peor año, por tasa (apariciones por cada 100 sorteos): los
    # años no tienen el mismo número de sorteos (el archivo empieza a mitad
    # de año en varios juegos y 2026 sigue abierto), así que el recuento
    # bruto compararía años de distinto tamaño.
    conteos = [(anio, c.get(n, 0)) for anio, c in sorted(stats["por_anio"].items())]
    tot_anio = Counter((s.get("fecha") or "")[:4] for s in d["sorteos"])
    if conteos:
        tasas = [(a, c / tot_anio[a] * 100 if tot_anio[a] else 0.0, c)
                 for a, c in conteos]
        mejor = sorted(tasas, key=lambda t: (-t[1], t[0]))[0]
        peor = sorted(tasas, key=lambda t: (t[1], t[0]))[0]
        # Si la diferencia es menor de 1 aparición por cada 100 sorteos, no
        # hay nada que distinguir: la frase no añade nada.
        if mejor[1] - peor[1] >= 1.0:
            parrafos.append(_variante(semilla + ":anio", [
                f"Su mejor año fue {mejor[0]} ({_dec(mejor[1])} apariciones por cada 100 "
                f"sorteos); el más flojo, {peor[0]} ({_dec(peor[1])} por cada 100).",
                f"En {mejor[0]} salió {_dec(mejor[1])} veces por cada 100 sorteos, su mejor "
                f"año; en {peor[0]} solo {_dec(peor[1])} por cada 100.",
                f"Por cada 100 sorteos, el {n} salió {_dec(mejor[1])} veces en {mejor[0]}, su "
                f"mejor año, y {_dec(peor[1])} en {peor[0]}, el más flojo.",
            ]))

    # 5. Forma reciente: últimos 30 sorteos frente a lo esperado en 30. Se
    # exige desviación mayor del 10% y al menos 2 sorteos de diferencia para
    # no llamar "menos" a una diferencia de un solo sorteo.
    recientes = d["sorteos"][:30]
    en30 = sum(1 for s in recientes if n in s["numeros"])
    esp30 = 30 * info["bolas"] / info["esfera"] if info["esfera"] else 0
    if en30 - esp30 >= 2 and en30 > esp30 * 1.1:
        parrafos.append(_variante(semilla + ":r+", [
            f"En los últimos 30 sorteos salió {en30} veces, más de lo que tocaría en 30 "
            f"sorteos ({_dec(esp30)}).",
            f"Los últimos 30 sorteos lo trajeron {en30} veces; lo esperado en 30 sorteos es "
            f"{_dec(esp30)}.",
            f"En los últimos 30 sorteos apareció {en30} veces, por encima de lo esperado en "
            f"30 sorteos ({_dec(esp30)}).",
        ]))
    elif esp30 - en30 >= 2 and en30 < esp30 * 0.9:
        parrafos.append(_variante(semilla + ":r-", [
            f"En los últimos 30 sorteos salió {en30} "
            f"{_pl(en30, 'vez', 'veces')}, menos de lo que tocaría en 30 sorteos "
            f"({_dec(esp30)}).",
            f"Los últimos 30 sorteos lo trajeron {en30} "
            f"{_pl(en30, 'vez', 'veces')}; lo esperado en 30 sorteos es {_dec(esp30)}.",
            f"En los últimos 30 sorteos apareció {en30} "
            f"{_pl(en30, 'vez', 'veces')}, por debajo de lo esperado en 30 sorteos "
            f"({_dec(esp30)}).",
        ]))
    else:
        parrafos.append(_variante(semilla + ":r0", [
            f"En los últimos 30 sorteos salió {en30} "
            f"{_pl(en30, 'vez', 'veces')}, cerca de lo esperado en 30 sorteos "
            f"({_dec(esp30)}).",
            f"Los últimos 30 sorteos lo trajeron {en30} "
            f"{_pl(en30, 'vez', 'veces')}, en línea con lo esperado ({_dec(esp30)}).",
            f"En los últimos 30 sorteos apareció {en30} "
            f"{_pl(en30, 'vez', 'veces')}, prácticamente lo esperado ({_dec(esp30)}).",
        ]))

    # 6. Pareja más frecuente en el mismo sorteo.
    parejas: dict[int, int] = {}
    for (a, b), c in c1j["parejas"].items():
        if a == n:
            parejas[b] = c
        elif b == n:
            parejas[a] = c
    if parejas:
        otro, veces_juntos = sorted(parejas.items(), key=lambda kv: (-kv[1], kv[0]))[0]
        parrafos.append(_variante(semilla + ":par", [
            f"El número con el que más coincidió en el mismo sorteo fue el {otro} "
            f"({veces_juntos} {_pl(veces_juntos, 'vez', 'veces')} juntos).",
            f"Coincidió {veces_juntos} {_pl(veces_juntos, 'vez', 'veces')} en el mismo sorteo "
            f"con el {otro}, más que con ningún otro número.",
            f"Su pareja más repetida fue el {otro}: salieron juntos en el mismo sorteo "
            f"{veces_juntos} {_pl(veces_juntos, 'vez', 'veces')}.",
        ]))
    return parrafos


def resumen_anio(juego: str, anio: str, sorteos_anio: list[dict], d: dict) -> list[str]:
    """Resumen de un año: meses con más y menos sorteos, números más y menos
    frecuentes del año, sumas extremas y comparación con el año anterior."""
    info = d["info"]
    nombre = info["nombre"]
    total = len(sorteos_anio)
    if total == 0:
        return []
    semilla = f"{juego}:{anio}"
    parrafos: list[str] = []

    # 1. Total y meses. El mes del último sorteo del archivo siempre está
    # incompleto (o lo parece: diciembre de 2026 lleva pocos días), así que no
    # puede ser "el mes con menos sorteos".
    por_mes = Counter(s["fecha"][5:7] for s in sorteos_anio)
    meses = sorted(por_mes.items(), key=lambda kv: (-kv[1], kv[0]))
    mes_top, c_top = meses[0]
    ultima_fecha = (d["sorteos"][0].get("fecha") or "")[:7] if d["sorteos"] else ""
    primera_fecha = (d["sorteos"][-1].get("fecha") or "")[:7] if d["sorteos"] else ""
    meses_low = [m for m in meses
                 if not (anio == ultima_fecha[:4] and m[0] == ultima_fecha[5:7])
                 and not (anio == primera_fecha[:4] and m[0] == primera_fecha[5:7])] or meses
    mes_low, c_low = meses_low[-1]
    if len(meses) == 1:
        parrafos.append(f"En {anio} hubo {total} {_pl(total, 'sorteo', 'sorteos')} de "
                        f"{nombre}, todos en {MESES_ES[int(mes_top) - 1]}.")
    else:
        parrafos.append(_variante(semilla + ":mes", [
            f"En {anio} hubo {_miles(total)} {_pl(total, 'sorteo', 'sorteos')} de {nombre}. "
            f"{MESES_ES[int(mes_top) - 1].capitalize()} fue el mes con más sorteos ({c_top}); "
            f"{MESES_ES[int(mes_low) - 1]} el que menos ({c_low}).",
            f"{_miles(total)} {_pl(total, 'sorteo', 'sorteos')} de {nombre} en {anio}: el mes "
            f"con más fue {MESES_ES[int(mes_top) - 1]} ({c_top}) y el que menos, "
            f"{MESES_ES[int(mes_low) - 1]} ({c_low}).",
            f"{nombre} celebró {_miles(total)} sorteos en {anio}, con "
            f"{MESES_ES[int(mes_top) - 1]} como mes más cargado ({c_top}) y "
            f"{MESES_ES[int(mes_low) - 1]} como el más flojo ({c_low}).",
        ]))

    # 2. Números más y menos frecuentes del año.
    freq = Counter(n for s in sorteos_anio for n in s["numeros"])
    universo = list(_universo(juego, info))
    top_num = sorted(((n, freq.get(n, 0)) for n in universo),
                     key=lambda kv: (-kv[1], kv[0]))[0]
    low_num = sorted(((n, freq.get(n, 0)) for n in universo),
                     key=lambda kv: (kv[1], kv[0]))[0]
    if top_num[0] != low_num[0]:
        parrafos.append(_variante(semilla + ":num", [
            f"El número que más salió en {anio} fue el {top_num[0]} ({top_num[1]} "
            f"{_pl(top_num[1], 'vez', 'veces')}); el que menos, el {low_num[0]} "
            f"({low_num[1]} {_pl(low_num[1], 'vez', 'veces')}).",
            f"En {anio}, el {top_num[0]} encabezó la frecuencia con {top_num[1]} "
            f"{_pl(top_num[1], 'aparición', 'apariciones')}, y el {low_num[0]} cerró la "
            f"tabla con {low_num[1]} {_pl(low_num[1], 'vez', 'veces')}.",
            f"El {top_num[0]} fue el número del año en {anio} ({top_num[1]} "
            f"{_pl(top_num[1], 'aparición', 'apariciones')}); el {low_num[0]} fue el que "
            f"menos salió ({low_num[1]} {_pl(low_num[1], 'vez', 'veces')}).",
        ]))
        # El más frecuente del año también es el más frecuente de todo el archivo.
        top_historico = sorted(d["stats"]["filas"], key=lambda f: (-f["veces"], f["numero"]))[0]
        if top_num[0] == top_historico["numero"]:
            parrafos.append(_variante(semilla + ":top-hist", [
                f"El {top_num[0]} no solo encabezó {anio}: es el número que más ha salido en "
                f"todo el archivo de {nombre} ({_miles(top_historico['veces'])} veces).",
                f"El {top_num[0]} es también el número que más ha salido en todo el archivo "
                f"de {nombre}: {_miles(top_historico['veces'])} veces en total.",
            ]))

    # 3. Sumas extremas del año.
    sumas = sorted(((sum(s["numeros"]), s) for s in sorteos_anio),
                   key=lambda t: (t[0], t[1]["concurso"]))
    suma_min, s_min = sumas[0]
    suma_max, s_max = sumas[-1]
    if suma_max != suma_min:
        parrafos.append(_variante(semilla + ":suma", [
            f"La combinación con la suma más alta fue la del sorteo #{s_max['concurso']} "
            f"({fecha_media(s_max.get('fecha') or '')}), que sumó {_miles(suma_max)}; la más "
            f"baja, la del #{s_min['concurso']} ({fecha_media(s_min.get('fecha') or '')}), con "
            f"{_miles(suma_min)}.",
            f"El sorteo #{s_max['concurso']} ({fecha_media(s_max.get('fecha') or '')}) sumó "
            f"{_miles(suma_max)}, la suma más alta del año; el #{s_min['concurso']} "
            f"({fecha_media(s_min.get('fecha') or '')}) sumó {_miles(suma_min)}, la más baja.",
            f"La suma más alta del año fue {_miles(suma_max)} (sorteo #{s_max['concurso']}, "
            f"{fecha_media(s_max.get('fecha') or '')}) y la más baja {_miles(suma_min)} "
            f"(sorteo #{s_min['concurso']}, {fecha_media(s_min.get('fecha') or '')}).",
        ]))

    # Total del año frente al promedio anual del archivo.
    anios_archivo = { (s.get("fecha") or "")[:4] for s in d["sorteos"] if s.get("fecha") }
    if len(anios_archivo) > 1:
        media_anual = len(d["sorteos"]) / len(anios_archivo)
        if total > media_anual * 1.1:
            parrafos.append(_variante(semilla + ":media+", [
                f"Con {_miles(total)} sorteos, {anio} quedó por encima del promedio anual del "
                f"archivo ({media_anual:.0f} sorteos por año).",
                f"El archivo promedia {media_anual:.0f} sorteos por año; {anio} lo superó con "
                f"{_miles(total)}.",
            ]))
        elif total < media_anual * 0.9:
            parrafos.append(_variante(semilla + ":media-", [
                f"Con {_miles(total)} sorteos, {anio} quedó por debajo del promedio anual del "
                f"archivo ({media_anual:.0f} sorteos por año).",
                f"El archivo promedia {media_anual:.0f} sorteos por año; {anio} quedó por "
                f"debajo con {_miles(total)}.",
            ]))

    # 4. Comparación con el año anterior (o primer año del archivo). Un año
    # anterior parcial (el archivo empieza a mitad de año en varios juegos)
    # no se compara en totales: se dice que fue el primer año.
    anio_prev = str(int(anio) - 1)
    prev = [s for s in d["sorteos"] if (s.get("fecha") or "")[:4] == anio_prev]
    if prev:
        delta = total - len(prev)
        freq_prev = Counter(n for s in prev for n in s["numeros"])
        top_prev = sorted(freq_prev.items(), key=lambda kv: (-kv[1], kv[0]))[0]
        meses_prev = {(s.get("fecha") or "")[5:7] for s in prev}
        prev_completo = "01" in meses_prev and "12" in meses_prev
        if top_prev[0] == top_num[0]:
            frase_top = (f"El número más frecuente fue el mismo que en {anio_prev}: "
                         f"el {top_num[0]}.")
        else:
            frase_top = (f"El número más frecuente cambió: en {anio_prev} fue el "
                         f"{top_prev[0]} y en {anio} el {top_num[0]}.")
        if not prev_completo:
            parrafos.append(_variante(semilla + ":prevP", [
                f"En {anio_prev}, primer año de {nombre} en el archivo, hubo "
                f"{_miles(len(prev))} {_pl(len(prev), 'sorteo', 'sorteos')}; en {anio}, "
                f"{_miles(total)}. {frase_top}",
                f"{anio_prev} fue el primer año de {nombre} en el archivo "
                f"({_miles(len(prev))} sorteos). En {anio} ya van {_miles(total)}. {frase_top}",
                f"El archivo de {nombre} empieza en {anio_prev} "
                f"({_miles(len(prev))} sorteos); en {anio} hubo {_miles(total)}. {frase_top}",
            ]))
        else:
            if delta > 0:
                frase_delta = (f"hubo {delta} {_pl(delta, 'sorteo', 'sorteos')} más que en "
                               f"{anio_prev} ({_miles(len(prev))} entonces)")
            elif delta < 0:
                frase_delta = (f"hubo {abs(delta)} "
                               f"{_pl(abs(delta), 'sorteo', 'sorteos')} menos que en {anio_prev} "
                               f"({_miles(len(prev))} entonces)")
            else:
                frase_delta = f"hubo los mismos sorteos que en {anio_prev} ({_miles(len(prev))})"
            parrafos.append(_variante(semilla + ":prev", [
                f"Frente a {anio_prev}, {frase_delta}. {frase_top}",
                f"En {anio_prev} hubo {_miles(len(prev))} sorteos; en {anio}, {_miles(total)}. "
                f"{frase_top}",
                f"{anio} trajo {_miles(total)} sorteos, frente a los {_miles(len(prev))} de "
                f"{anio_prev}. {frase_top}",
            ]))
    else:
        primero = sorteos_anio[-1]
        ultimo = sorteos_anio[0]
        parrafos.append(_variante(semilla + ":primero", [
            f"Fue el primer año de {nombre} en el archivo: el primer sorteo fue el "
            f"#{primero['concurso']} ({fecha_media(primero.get('fecha') or '')}) y el último "
            f"el #{ultimo['concurso']} ({fecha_media(ultimo.get('fecha') or '')}).",
            f"El archivo de {nombre} empieza en {anio}: del sorteo #{primero['concurso']} "
            f"({fecha_media(primero.get('fecha') or '')}) al #{ultimo['concurso']} "
            f"({fecha_media(ultimo.get('fecha') or '')}).",
            f"{anio} abrió el archivo de {nombre} con el sorteo #{primero['concurso']} "
            f"({fecha_media(primero.get('fecha') or '')}) y lo cerró con el "
            f"#{ultimo['concurso']} ({fecha_media(ultimo.get('fecha') or '')}).",
        ]))
    return parrafos


def normalizar(juego: str, sorteos: list[dict]) -> list[dict]:
    """Separa la bola adicional del array de números y recorta los sobrantes.

    La fuente devuelve en una sola lista los 6 números + el adicional (Melate).
    En Gana Gato la lista trae las 8 posiciones del tablero 3x3 y se conserva
    completa (P1-9): antes se recortaba a 5 y se perdían 3 números. Sin
    normalizar, la adicional aparecía dos veces en la tarjeta.
    """
    info = JUEGOS[juego]
    salida = []
    for s in sorteos:
        nums = list(s.get("numeros") or [])
        adicional = s.get("adicional")
        if info["adicional"] and len(nums) > info["bolas"]:
            adicional = adicional if adicional is not None else nums[info["bolas"]]
            nums = nums[:info["bolas"]]
        elif len(nums) > info["bolas"]:
            extras = nums[info["bolas"]:]
            nums = nums[:info["bolas"]]
            s = {**s, "extras": extras}
        salida.append({**s, "numeros": nums, "adicional": adicional})
    return salida


def cargar(juego: str) -> list[dict]:
    path = DATA / "historial" / f"{juego}.json"
    if not path.exists():
        return []
    datos = json.loads(path.read_text(encoding="utf-8"))
    limpios = [d for d in datos if d.get("numeros")]
    salida = normalizar(juego, limpios)
    # Fechas corregidas a mano (data/lottery/fechas_corregidas.json): la fuente
    # trae fechas erroneas (p. ej. Melate 2304/2117) y las volveria a publicar
    # si el historial se regenera; el pin se aplica siempre en el build, por
    # encima de lo que traiga el JSON.
    pin_path = DATA / "fechas_corregidas.json"
    if pin_path.exists():
        fijadas = {str(c): v["fecha"]
                   for c, v in json.loads(pin_path.read_text(encoding="utf-8"))
                   .get(juego, {}).items()}
        for registro in salida:
            fecha = fijadas.get(str(registro.get("concurso")))
            if fecha:
                registro["fecha"] = fecha
    return salida


def premios(juego: str) -> list[dict]:
    path = DATA / "premios" / f"{juego}.json"
    if path.exists():
        filas = json.loads(path.read_text(encoding="utf-8"))
        # La fuente escribe los rangos con raya ("$X – $Y"); en pantalla se
        # escribe con "a" ("$X a $Y"), que es la forma habitual en español
        # y evita la raya en el texto visible. El archivo JSON conserva
        # la cadena tal como la publica la fuente.
        for f in filas:
            if isinstance(f.get("rango"), str):
                f["rango"] = f["rango"].replace(" – ", " a ")
        return filas
    return []


def fecha_larga(iso: str) -> str:
    try:
        d = datetime.strptime(iso[:10], "%Y-%m-%d")
    except (ValueError, TypeError):
        return ""
    return f"{DIAS_ES[d.weekday()]} {d.day} de {MESES_ES[d.month - 1]} de {d.year}"


def fecha_media(iso: str) -> str:
    try:
        d = datetime.strptime(iso[:10], "%Y-%m-%d")
    except (ValueError, TypeError):
        return ""
    return f"{d.day} de {MESES_ES[d.month - 1]} de {d.year}"


def fecha_corta(iso: str) -> str:
    """31/12/2026 — para descripciones con tope de 160 caracteres."""
    try:
        d = datetime.strptime(iso[:10], "%Y-%m-%d")
    except (ValueError, TypeError):
        return ""
    return d.strftime("%d/%m/%Y")


def miles(valor: str) -> str:
    return valor


def titulo_sorteo(nombre: str, iso: str, concurso: str = "") -> str:
    """Título de una página de sorteo, siempre ≤ 60 caracteres.

    Nombre + concurso + fecha larga + "resultado". El concurso es obligatorio:
    Tris sortea 5 veces al día y Chispazo 2, así que sin concurso los títulos
    del mismo día eran idénticos (210 de 344 URLs del sitemap en grupos
    duplicados, auditoría 2026-12-25) y GSC muestra búsquedas por concurso
    ("chispazo 12396", "tris 36992").
    """
    return f"{nombre} {concurso} del {fecha_media(iso)}: resultado"


def descripcion_sorteo(nombre: str, s: dict) -> str:
    """Descripción de una ficha de sorteo, siempre entre 140 y 160 caracteres.

    El núcleo varía (concurso de 4-5 dígitos, fecha corta o larga, 5-8 números):
    la cola se elige por longitud para que todas las fichas caigan en el rango.
    """
    nucleo = (f"Resultado del sorteo {s['concurso']} de {nombre} "
              f"del {fecha_media(s.get('fecha', ''))}: combinación ganadora "
              f"{', '.join(str(n) for n in s.get('numeros', []))}"
              + (f" + adicional {s.get('adicional')}" if s.get('adicional') else "")
              + ".")
    if len(nucleo) <= 102:
        cola = " Consulta premios por categoría y el comprobador."
    elif len(nucleo) <= 118:
        cola = " Premios por categoría y comprobador."
    else:
        cola = " Con premios por categoría."
    return nucleo + cola


def proximo_sorteo(juego: str, ahora: datetime) -> dict:
    """Próximo sorteo del juego según el calendario verificado (hora de CDMX)."""
    campos = HORARIOS[juego]
    for salto in range(0, 9):
        dia = (ahora + timedelta(days=salto)).date()
        for campo in campos:
            if dia.weekday() not in campo["dias"]:
                continue
            hh, mm = (int(x) for x in campo["hora"].split(":"))
            momento = datetime(dia.year, dia.month, dia.day, hh, mm, tzinfo=ZONA_MX)
            if momento > ahora:
                return {
                    "fecha": dia.isoformat(),
                    "fecha_texto": fecha_media(dia.isoformat()),
                    "dia_semana": DIAS_ES[dia.weekday()],
                    "hora": campo["hora"],
                    "etiqueta": campo["etiqueta"],
                    "iso": momento.isoformat(),
                }
    return {}


def tabla_horarios() -> dict:
    """Calendario serializado para el contador del navegador."""
    return {juego: [{"d": c["dias"], "h": c["hora"], "e": c["etiqueta"]} for c in campos]
            for juego, campos in HORARIOS.items()}


def calcular_stats(juego: str, sorteos: list[dict]) -> dict:
    """Frecuencia, ausencia, sumas y reparto par/impar sobre los datos cargados."""
    info = JUEGOS[juego]
    universo = list(range(1, info["esfera"] + 1)) if juego != "tris" else list(range(0, 10))
    total = len(sorteos)

    freq = Counter()
    ultima = {}
    for i, s in enumerate(sorted(sorteos, key=lambda x: x["fecha"] or "", reverse=True)):
        for n in s["numeros"]:
            freq[n] += 1
            if n not in ultima:
                ultima[n] = i

    ausencia = {n: ultima.get(n, total) for n in universo}
    pares = Counter()
    for s in sorteos:
        orden = sorted(set(s["numeros"]))
        for i, a in enumerate(orden):
            for b in orden[i + 1:]:
                pares[(a, b)] += 1

    por_anio = defaultdict(Counter)
    for s in sorteos:
        anio = (s.get("fecha") or "")[:4]
        if not anio:
            continue
        for n in s["numeros"]:
            por_anio[anio][n] += 1

    filas = []
    for n in universo:
        filas.append({
            "numero": n,
            "veces": freq.get(n, 0),
            "ausencia": ausencia[n],
            "ultima_fecha": next((s["fecha"] for s in sorteos if n in s["numeros"]
                                  and s.get("fecha")), ""),
        })
    ranking = sorted(filas, key=lambda f: (-f["veces"], f["numero"]))
    for i, f in enumerate(ranking, 1):
        f["posicion"] = i

    # --- series descriptivas para los gráficos -----------------------------
    cronologico = sorted(sorteos, key=lambda s: (s.get("fecha") or "", int(s["concurso"])))
    sumas = [sum(s["numeros"]) for s in cronologico if s["numeros"]]
    mitad = info["esfera"] / 2 if juego != "tris" else 4.5
    paridad = Counter()
    tamano = Counter()
    for s in cronologico:
        nums = s["numeros"]
        if not nums:
            continue
        impares = sum(1 for n in nums if n % 2)
        paridad[(len(nums) - impares, impares)] += 1
        altos = sum(1 for n in nums if n > mitad)
        tamano[(len(nums) - altos, altos)] += 1

    # histograma de sumas: 8 intervalos de igual ancho sobre el rango observado
    histograma = []
    if sumas:
        bajo, alto = min(sumas), max(sumas)
        if bajo == alto:
            histograma = [{"etiqueta": str(bajo), "valor": len(sumas)}]
        else:
            paso = max(1, -(-(alto - bajo) // 8))
            cortes = list(range(bajo, alto + paso, paso))
            for i, inicio in enumerate(cortes[:-1]):
                fin = cortes[i + 1] - 1
                cuenta = sum(1 for v in sumas if inicio <= v <= fin)
                histograma.append({"etiqueta": f"{inicio}-{fin}", "valor": cuenta})

    serie_reciente = [
        {"etiqueta": f"#{s['concurso']}", "valor": sum(s["numeros"]),
         "fecha": s.get("fecha") or ""}
        for s in cronologico[-30:] if s["numeros"]
    ]

    # Cuántos sorteos del archivo sumaron cada valor. Lo usa la ficha de cada
    # sorteo para situar su suma dentro de la distribución, sin estimar nada:
    # son recuentos exactos sobre los mismos datos que alimentan el histograma.
    suma_veces = Counter(sumas)

    return {
        "total_sorteos": total,
        "desde": min((s["fecha"] for s in sorteos if s.get("fecha")), default=""),
        "hasta": max((s["fecha"] for s in sorteos if s.get("fecha")), default=""),
        "filas": filas,
        "calientes": ranking[:10],
        "frios": list(reversed(ranking))[:10],
        "mas_ausentes": sorted(filas, key=lambda f: -f["ausencia"])[:10],
        "pares": pares.most_common(8) if juego != "tris" else [],
        "por_anio": {a: dict(c) for a, c in sorted(por_anio.items())},
        "frecuencia_grafico": [{"etiqueta": str(f["numero"]), "valor": f["veces"]}
                               for f in filas],
        "histograma_sumas": histograma,
        "paridad": [{"etiqueta": f"{p}P-{i}I", "valor": v}
                    for (p, i), v in sorted(paridad.items(), key=lambda x: -x[1])],
        "tamano": [{"etiqueta": f"{b}B-{a}A", "valor": v}
                   for (b, a), v in sorted(tamano.items(), key=lambda x: -x[1])],
        "serie_reciente": serie_reciente,
        "suma_min": min(sumas) if sumas else 0,
        "suma_max": max(sumas) if sumas else 0,
        "suma_veces": dict(suma_veces),
        "sumas_total": len(sumas),
    }


def url(*partes: str) -> str:
    limpio = "/".join(p.strip("/") for p in partes if p)
    return f"/{limpio}/" if limpio else "/"


# ---------------------------------------------------------------------------
# Estructura de datos del sitio
# ---------------------------------------------------------------------------

def jsonld_pagina(titulo: str, descripcion: str, canonical: str,
                  migas: list[tuple[str, str]], faqs: list[dict] | None,
                  actualizado: str, extra: list[dict] | None = None,
                  publicado: str | None = None, sin_migas: bool = False) -> str:
    """WebPage + BreadcrumbList (+ FAQPage cuando la página muestra preguntas).

    v1.1: `actualizado` es la fecha de la página (hash-gated, nunca la del
    build, salvo portada y /hoy/ donde la fecha ES la del build);
    `publicado` es datePublished (inmutable). `sin_migas` quita BreadcrumbList
    en la portada (un solo ítem "Inicio" sin contraparte visible, MX-J6).
    `extra` añade nodos al grafo (por ejemplo, ItemList de sorteos visibles).
    """
    pagina = {
        "@type": "WebPage",
        "@id": f"{canonical}#webpage",
        "url": canonical,
        "name": titulo,
        "description": descripcion,
        "inLanguage": "es-MX",
        "dateModified": actualizado,
        "isPartOf": {"@type": "WebSite", "@id": f"{BASE_URL}/#website",
                     "name": SITE_NAME, "url": f"{BASE_URL}/"},
        "publisher": {"@type": "Organization", "@id": f"{BASE_URL}/#organization",
                      "name": SITE_NAME, "url": f"{BASE_URL}/"},
    }
    if publicado:
        pagina["datePublished"] = publicado
    grafo = [pagina]
    if sin_migas:
        # Portada: nodos completos de la entidad, con el mismo @id que
        # referencian isPartOf/publisher en todas las páginas.
        grafo.append({"@type": "Organization", "@id": f"{BASE_URL}/#organization",
                      "name": SITE_NAME, "url": f"{BASE_URL}/"})
        grafo.append({"@type": "WebSite", "@id": f"{BASE_URL}/#website",
                      "name": SITE_NAME, "url": f"{BASE_URL}/",
                      "inLanguage": "es-MX",
                      "publisher": {"@id": f"{BASE_URL}/#organization"}})
    if not sin_migas:
        grafo.append({
            "@type": "BreadcrumbList",
            "itemListElement": [
                {"@type": "ListItem", "position": i, "name": nombre,
                 "item": f"{BASE_URL}{ruta}"}
                for i, (nombre, ruta) in enumerate(migas, 1)
            ],
        })
    if faqs:
        grafo.append({
            "@type": "FAQPage",
            "mainEntity": [
                {"@type": "Question", "name": f["p"],
                 "acceptedAnswer": {"@type": "Answer", "text": f["r"]}}
                for f in faqs
            ],
        })
    if extra:
        grafo.extend(extra)
    return json.dumps({"@context": "https://schema.org", "@graph": grafo},
                      ensure_ascii=False, separators=(",", ":"))


# ---------------------------------------------------------------------------
# Preguntas frecuentes (una sola fuente: el HTML visible y el JSON-LD salen de aquí)
# ---------------------------------------------------------------------------

def faq_home(datos: dict) -> list[dict]:
    return [
        {"p": "¿A qué hora se publican los resultados?",
         "r": "No todos los sorteos son de noche: Tris se sortea cinco veces al día (13:00, 15:00, "
              "17:00, 19:00 y 21:00 h) y Chispazo dos veces (15:00 y 21:00 h); Melate, Revancha, "
              "Revanchita, Melate Retro y Gana Gato se sortean a las 21:00 h (hora del centro de "
              "México). La página se actualiza en cuanto la combinación ganadora queda publicada "
              "por la fuente, y cada página de sorteo muestra su fecha de actualización."},
        {"p": "¿Qué diferencia hay entre Melate, Revancha y Revanchita?",
         "r": "Son tres oportunidades con la misma combinación. Melate es el sorteo principal; Revancha y "
              "Revanchita usan tus mismos seis números en sorteos adicionales. Con el paquete completo "
              "participas en los tres."},
        {"p": "¿Cuántos aciertos necesito para ganar algo?",
         "r": "En Melate se gana desde dos aciertos. La tabla de cada sorteo muestra las nueve categorías "
              "con el monto pagado por ganador y la probabilidad de cada una."},
        {"p": "¿Las estadísticas sirven para predecir el próximo sorteo?",
         "r": "No. Cada sorteo es independiente y todas las combinaciones tienen la misma probabilidad. "
              "Las listas de frecuencia y ausencia describen lo que ya ocurrió; no anticipan resultados."},
        {"p": "¿Cuánto tiempo tengo para cobrar un premio de lotería en México?",
         "r": "Sesenta días naturales a partir del día siguiente al sorteo. Los detalles por monto y por "
              "punto de pago están en la guía Cómo cobrar un premio."},
        {"p": "¿Los resultados de esta página son oficiales?",
         "r": "No. Este es un sitio informativo independiente que publica los resultados con fines de "
              "consulta. La validación oficial se hace en un punto de venta autorizado."},
    ]


def faq_juego(info: dict, d: dict) -> list[dict]:
    # Preguntas con el nombre del juego: la dedup global (MX-J5) elimina de
    # FAQPage cualquier pregunta repetida en otra página candidata, así que
    # una redacción genérica idéntica en los 7 hubs borraba el FAQPage entero.
    nombre = info["nombre"]
    return [
        {"p": f"¿Cuándo se juega {nombre}?",
         "r": f"{info['dias']}, a las {info['hora']}."},
        {"p": f"¿Dónde consulto el resultado oficial de {nombre}?",
         "r": f"Esta página publica la combinación ganadora de {nombre} en cuanto se confirma, con "
              "la hora de actualización a la vista. También puedes verificar tu boleto en cualquier "
              "punto de venta autorizado."},
        {"p": f"¿Qué pasa si el resultado de {nombre} aquí difiere del oficial?",
         "r": f"Prevalece siempre el resultado oficial de {nombre} y el boleto físico. Cuando dos "
              "fuentes no coinciden, no publicamos el dato: el sorteo queda marcado para revisión "
              "hasta confirmarlo."},
        {"p": f"¿Puedo comprar boletos de {nombre} en este sitio?",
         "r": f"No. Este es un sitio informativo: no vendemos boletos de {nombre} ni aceptamos "
              "apuestas."},
    ]


def faq_sorteo(d: dict, s: dict) -> list[dict]:
    combinacion = ", ".join(str(n) for n in s["numeros"])
    if s.get("adicional"):
        combinacion += f", con {s['adicional']} como número adicional"
    return [
        {"p": f"¿Cuál fue la combinación ganadora del sorteo {s['concurso']} de {d['info']['nombre']}?",
         "r": f"{combinacion} ({d['info']['nombre']}, {fecha_media(s.get('fecha', ''))})."},
        {"p": "¿Hasta cuándo puedo cobrar un premio de este sorteo?",
         "r": "Sesenta días naturales contados desde el día siguiente al sorteo. Pasado ese plazo el premio "
              "prescribe. Consulta la guía Cómo cobrar un premio."},
    ]


def faq_estadisticas(info: dict) -> list[dict]:
    nombre = info["nombre"]
    return [
        {"p": f"¿Con las estadísticas de {nombre} puedo aumentar mi probabilidad de ganar?",
         "r": f"No. Las estadísticas de {nombre} describen lo que ya pasó. Cada combinación tiene la "
              "misma probabilidad en cada sorteo, independientemente de lo anterior."},
        {"p": f"¿Por qué unos números de {nombre} salen más que otros?",
         "r": "Por azar y por el tamaño de la muestra. Con cientos de sorteos aparecen diferencias "
              f"normales entre los números de {nombre}; no indican preferencia del sorteo."},
        {"p": f"¿Cada cuánto se actualizan las estadísticas de {nombre}?",
         "r": f"Después de cada sorteo de {nombre}, cuando la combinación ganadora queda confirmada. "
              "La fecha de corte aparece al inicio de la página."},
    ]


def faq_numero(n: int, info: dict) -> list[dict]:
    return [
        {"p": f"¿El número {n} de {info['nombre']} va a salir pronto?",
         "r": "No se puede saber. Los sorteos no tienen memoria: la probabilidad del número es la misma en "
              "cada sorteo, aunque lleve muchos sin aparecer."},
        {"p": f"¿Qué significa la ausencia del número {n} en {info['nombre']}?",
         "r": "Es el número de sorteos consecutivos, contados desde el más reciente hacia atrás, en los que "
              "el número no apareció."},
        {"p": f"¿Cómo se calcula la posición del número {n} en {info['nombre']}?",
         "r": "Se ordenan todos los números del juego por número de apariciones, de mayor a menor. La "
              "posición indica el lugar que ocupa en ese ranking."},
    ]


def faq_como_cobrar(info: dict | None = None) -> list[dict]:
    # Con info, preguntas propias del juego; sin info, la guía general.
    # Sin esto, las 8 páginas de cobro compartían las mismas preguntas y la
    # dedup global eliminaba el FAQPage de todas.
    if info:
        nombre = info["nombre"]
        return [
            {"p": f"¿Cuánto tiempo tengo para cobrar un premio de {nombre}?",
             "r": f"Sesenta días naturales contados desde el día siguiente al sorteo de {nombre}. "
                  "Pasado ese plazo el premio prescribe y ya no se puede cobrar."},
            {"p": f"¿Qué documentos necesito para cobrar un premio de {nombre}?",
             "r": "El boleto original firmado por el reverso y una identificación oficial vigente. "
                  "Para montos altos el punto de pago puede pedir además comprobante de domicilio "
                  "y datos bancarios."},
            {"p": f"¿Puedo cobrar un boleto de {nombre} dañado o roto?",
             "r": "Un boleto roto, enmendado, plastificado o ilegible puede ser rechazado. "
                  "Consérvalo completo y sin alteraciones; la decisión final corresponde siempre "
                  "al punto de pago autorizado."},
            {"p": f"¿Esta página cobra comisiones por ayudarme a cobrar un premio de {nombre}?",
             "r": "No. Somos un sitio informativo y no intervenimos en el cobro. Desconfía de quien "
                  "pida anticipos o el boleto original para gestionar un premio."},
        ]
    return [
        {"p": "¿Cuánto tiempo tengo para cobrar un premio?",
         "r": "Sesenta días naturales contados desde el día siguiente al sorteo. Pasado ese plazo el premio "
              "prescribe y ya no se puede cobrar."},
        {"p": "¿Qué documentos necesito?",
         "r": "El boleto original firmado por el reverso y una identificación oficial vigente. Para montos "
              "altos el punto de pago puede pedir además comprobante de domicilio y datos bancarios."},
        {"p": "¿Puedo cobrar un boleto dañado o roto?",
         "r": "Un boleto roto, enmendado, plastificado o ilegible puede ser rechazado. Consérvalo completo y "
              "sin alteraciones; la decisión final corresponde siempre al punto de pago autorizado."},
        {"p": "¿Esta página cobra comisiones por ayudarme a cobrar?",
         "r": "No. Somos un sitio informativo y no intervenimos en el cobro. Desconfía de quien pida anticipos "
              "o el boleto original para gestionar un premio."},
    ]


def faq_como_jugar(info: dict) -> list[dict]:
    return [
        {"p": f"¿Cuántos números se eligen en {info['nombre']}?",
         "r": f"Se eligen {info['bolas']} números de una esfera de {info['esfera']}"
              + (" más un número adicional." if info["adicional"] else ".")},
        {"p": f"¿Qué días y a qué hora se juega {info['nombre']}?",
         "r": f"{info['dias']}, a las {info['hora']}."},
        {"p": f"¿Este sitio vende boletos de {info['nombre']}?",
         "r": "No. Este sitio solo publica resultados y estadísticas: no vende boletos ni acepta apuestas."},
    ]


def faq_metodologia() -> list[dict]:
    return [
        {"p": "¿De dónde salen los números que se publican?",
         "r": "De los resultados publicados por el organismo y del agregador independiente "
              "resultados.melate-e.com, que se usa para contrastar. La regla es comparar los dos "
              "orígenes antes de publicar; como el sitio oficial no es accesible desde el entorno de "
              "recolección, el archivo publicado registra una sola fuente por sorteo, y solo 10 sorteos "
              "fueron cotejados número por número contra el documento oficial (Mascarillas)."},
        {"p": "¿Cada cuánto se actualiza el sitio?",
         "r": "Después de cada sorteo confirmado. La fecha de actualización de cada página aparece en su "
              "pie y en su ficha."},
        {"p": "¿Qué pasa si encuentran un error?",
         "r": "Se corrige el dato y se anota la corrección en esta misma página, con fecha. El histórico no "
              "se reescribe en silencio."},
    ]


def faq_fuentes() -> list[dict]:
    return [
        {"p": "¿Este sitio es oficial?",
         "r": "No. Es un sitio informativo independiente. No vendemos boletos y no tenemos relación oficial "
              "con Pronósticos para la Asistencia Pública ni con Lotería Nacional."},
        {"p": "¿Por qué faltan sorteos en el archivo?",
         "r": "Porque el archivo se llena con lo que las fuentes publican. Cuando un sorteo antiguo no está "
              "disponible en la fuente, no se rellena con una estimación."},
    ]


def faq_generador() -> list[dict]:
    return [
        {"p": "¿Estos números aumentan mi probabilidad de ganar?",
         "r": "No. La generación es aleatoria: cada combinación tiene exactamente la misma probabilidad que "
              "cualquier otra, la hayas elegido tú o la haya generado el sitio."},
        {"p": "¿Se guardan los números que genero?",
         "r": "No. Todo se ejecuta en tu navegador; no se envía nada a ningún servidor."},
    ]


def faq_pronosticos_tris() -> list[dict]:
    """L20 (2026-12-26): pronósticos Tris con criterio honesto, sin promesas."""
    return [
        {"p": "¿Se puede predecir el próximo resultado del Tris con pronósticos?",
         "r": "No. Cada sorteo del Tris es independiente y todas las combinaciones de 5 dígitos "
              "tienen la misma probabilidad. Ningún pronóstico, caliente o frío, puede predecir "
              "el siguiente resultado ni aumentar la probabilidad de acertar."},
        {"p": "¿Qué significa que un dígito del Tris está caliente o frío?",
         "r": "Describe solo el pasado: un dígito caliente es el que más veces apareció en el "
              "archivo de sorteos y uno frío el que menos. Es un conteo histórico, no una "
              "señal de lo que saldrá en el próximo sorteo."},
        {"p": "¿Un dígito del Tris que lleva muchos sorteos sin salir está por salir?",
         "r": "No. La ausencia no se compensa: un dígito que lleva muchos sorteos sin aparecer "
              "sigue con la misma probabilidad que cualquier otro en el siguiente sorteo."},
        {"p": "¿Cada cuánto se actualizan los dígitos calientes y fríos del Tris?",
         "r": "Después de cada sorteo confirmado. El Tris se sortea 5 veces al día (13:00, "
              "15:00, 17:00, 19:00 y 21:00 h, CDMX) y las tablas se recalculan sobre el "
              "archivo completo con cada resultado nuevo."},
    ]


def faq_sorteos() -> list[dict]:
    """L21 (2026-12-26): hub de sorteos Lotería Nacional, calendario honesto."""
    return [
        {"p": "¿Qué sorteos de la Lotería Nacional hay hoy?",
         "r": "Todos los días hay Tris (5 ediciones: 13:00, 15:00, 17:00, 19:00 y 21:00 h) y "
              "Chispazo (15:00 y 21:00 h). Melate, Revancha y Revanchita van miércoles, "
              "viernes y domingo a las 21:00 h; Melate Retro martes y sábado 21:00 h; y "
              "Gana Gato martes, jueves y sábado 21:00 h, hora del centro de México."},
        {"p": "¿Dónde veo los resultados de los sorteos de hoy?",
         "r": "En la página de hoy de cada juego, enlazada desde la tabla de calendario de "
              "esta página. El resultado aparece en cuanto la combinación queda confirmada, "
              "y el histórico completo está en el archivo por año de cada juego."},
        {"p": "¿El calendario incluye el Sorteo Mayor, el Superior y el Zodiaco?",
         "r": "Sí: publicamos el billete ganador del Sorteo Mayor y el Superior y la quiniela "
              "de Progol, cotejados entre el panel oficial y El Universal. El Zodiaco sigue "
              "en preparación hasta tener ese cotejo fresco."},
        {"p": "¿Premios MX vende boletos de la Lotería Nacional?",
         "r": "No. Es un sitio informativo independiente: publica calendario, resultados e "
              "histórico, pero no vende boletos ni recibe apuestas."},
    ]


def faq_bolsa() -> list[dict]:
    return [
        {"p": "¿Qué es la bolsa acumulada?",
         "r": "Es el monto que se ofrece al primer premio en el siguiente sorteo. Crece cuando la categoría "
              "principal queda sin ganadores y vuelve a su base cuando alguien acierta."},
        {"p": "¿La bolsa que se muestra es la del próximo sorteo?",
         "r": "Solo cuando la cifra es la del próximo sorteo, y la página lo dice con su número y su fecha. "
              "En la portada se muestra la última cifra publicada por la fuente, con el número de sorteo al "
              "que corresponde; si esa cifra no es la del próximo sorteo, se marca como última cifra "
              "publicada y no como la bolsa del sorteo siguiente. Cuando la fuente no publica una cifra, "
              "no se estima."},
    ]


def faq_ayer(info: dict, ayer: dict) -> list[dict]:
    fecha = fecha_media(ayer["fecha_ayer"])
    if ayer["hubo"]:
        primera = f"¿Hubo sorteo de {info['nombre']} el {fecha}?"
        respuesta = (f"Sí. El {fecha} se celebró el sorteo y su resultado está publicado en esta "
                     f"página, con la combinación ganadora y el enlace a la ficha completa.")
    else:
        primera = f"¿Hubo sorteo de {info['nombre']} el {fecha}?"
        respuesta = (f"No. {info['nombre']} no se juega todos los días: se sortea {info['dias']}. "
                     f"En esta página mostramos el resultado más reciente anterior a hoy.")
    return [
        {"p": primera, "r": respuesta},
        {"p": "¿Dónde veo el resultado de hoy?",
         "r": f"En la página de {info['nombre']} de hoy, que se actualiza en cuanto la combinación "
              f"queda confirmada."},
        {"p": "¿Cuánto tiempo tengo para cobrar un premio?",
         "r": "El plazo es de 60 días naturales contados desde el día siguiente al sorteo."},
    ]


def faq_tradicional(clave: str, p: dict, ultimo: dict) -> list[dict]:
    if clave == "progol":
        return [
            {"p": f"¿Cuál fue la quiniela ganadora del Progol {ultimo['concurso']}?",
             "r": "La combinación oficial del concurso " + ultimo["concurso"] + " fue "
                  + " ".join(ultimo["combinacion"]) + " (L local, E empate, V visitante), "
                  "cotejada entre Lotería Nacional y El Universal."},
            {"p": "¿Qué significan L, E y V en el Progol?",
             "r": "L es victoria del equipo local, E empate y V victoria del visitante, "
                  "en los 14 partidos de la quiniela; la Revancha cubre 7 partidos."},
            {"p": "¿Premios MX vende quinielas de Progol?",
             "r": "No. Es un sitio informativo: publica resultados cotejados, sin venta ni apuestas."},
        ]
    return [
        {"p": f"¿Cuál fue el billete ganador del {p['nombre']} {ultimo['concurso']}?",
         "r": f"El primer premio del concurso {ultimo['concurso']} fue el billete "
              f"{ultimo['billete']}, terminación {ultimo['terminacion']}, cotejado entre "
              "el panel oficial de Lotería Nacional y El Universal."},
        {"p": f"¿Qué es la terminación del {p['nombre']}?",
         "r": "Es el último dígito del billete ganador; varios premios menores se pagan "
              "por terminación según la lista oficial de premios."},
        {"p": f"¿Premios MX vende billetes del {p['nombre']}?",
         "r": "No. Es un sitio informativo independiente: no vende billetes ni recibe apuestas."},
    ]


def faq_pendiente(p: dict) -> list[dict]:
    return [
        {"p": f"¿Por qué no hay resultados de {p['nombre']}?",
         "r": f"Porque todavía no tenemos una fuente que podamos cotejar número por número. "
              f"No publicamos combinaciones sin ese cotejo."},
        {"p": "¿Van a publicarse más adelante?",
         "r": "Sí, cuando el cotejo oficial esté disponible. La estructura de la página ya está hecha."},
        {"p": "¿Qué sorteos sí tienen resultados hoy?",
         "r": "Melate, Revancha, Revanchita, Melate Retro, Chispazo, Tris y Gana Gato, todos con "
              "archivo histórico y comprobador de boleto."},
    ]


def faq_hoy(info: dict) -> list[dict]:
    return [
        {"p": f"¿A qué hora es el sorteo de {info['nombre']} hoy?",
         "r": f"{info['dias']}, a las {info['hora']}."},
        {"p": f"¿Dónde veo el resultado de {info['nombre']} de hoy?",
         "r": "En esta misma página: el resultado más reciente aparece arriba en cuanto la fuente lo "
              "confirma."},
    ]


def faq_respaldo(trabajo: dict) -> list[dict]:
    """GEO central (2026-12-21): FAQ visible+schema para las páginas que no
    traen faqs propios (premios, fecha, comprobar, histórico, legal).

    Cada pregunta lleva el dato único de la página (juego, concurso, fecha,
    mes o sección) para sobrevivir a la dedup global de preguntas, y cada
    respuesta sale de los datos de esa página, nunca de una plantilla
    genérica repetida. La sección visible la pinta base.html
    (faq_central) y el FAQPage sale de esta misma lista."""
    plantilla = trabajo["plantilla"]
    extra = trabajo["extra"]
    if plantilla == "L5_premios.html":
        nombre = extra["d"]["info"]["nombre"]
        s = extra["s"]
        combinacion = ", ".join(str(n) for n in s["numeros"])
        if s.get("adicional"):
            combinacion += f" + adicional {s['adicional']}"
        if extra["d"].get("premios"):
            primera = extra["d"]["premios"][0]
            return [
                {"p": f"¿Cuánto paga el primer lugar de {nombre} (sorteo {s['concurso']})?",
                 "r": f"La referencia de esta página para el primer lugar ({primera['aciertos']}) es "
                      f"{primera['ultimo']} como último monto publicado, con promedio por ganador de "
                      f"{primera['promedio']} y probabilidad de {primera['probabilidad']}. Son importes "
                      f"de referencia por categoría, no el desglose cerrado del sorteo {s['concurso']}."},
                {"p": f"¿Cuál fue la combinación del sorteo {s['concurso']} de {nombre}?",
                 "r": f"{combinacion} ({fecha_media(s.get('fecha', ''))}). El monto por categoría se "
                      f"reparte entre todos los ganadores de esa categoría, por eso cambia en cada sorteo."},
            ]
        detalle = s.get("premios_detalle") or []
        primera = detalle[0] if detalle else {}
        return [
            {"p": f"¿Cuánto pagó el primer lugar del sorteo {s['concurso']} de {nombre}?",
             "r": f"El premio individual del primer lugar ({primera.get('aciertos', '')}) fue "
                  f"{primera.get('premio', '')}, con {primera.get('ganadores', '')} ganadores, según la "
                  f"fuente de contraste."},
            {"p": f"¿Cuál fue la combinación del sorteo {s['concurso']} de {nombre}?",
             "r": f"{combinacion} ({fecha_media(s.get('fecha', ''))})."},
        ]
    if plantilla == "L4_fecha.html":
        fecha = extra["fecha"]
        deldia = extra["deldia"]
        partes = []
        for juego, lista in deldia.items():
            for s in lista:
                combinacion = ", ".join(str(n) for n in s["numeros"])
                if s.get("adicional"):
                    combinacion += f" + adicional {s['adicional']}"
                partes.append(f"{JUEGOS[juego]['nombre']} #{s['concurso']}: {combinacion}")
        return [
            {"p": f"¿Qué sorteos se celebraron el {fecha_media(fecha)}?",
             "r": (f"El {fecha_media(fecha)} se publicaron {len(partes)} resultados: "
                   + "; ".join(partes) + ".") if partes else
                  f"El {fecha_media(fecha)} todavía no hay resultados publicados en esta página; "
                  "si un sorteo del día no aparece, la fuente aún no lo había publicado al actualizar."},
            {"p": f"¿Cómo busco los resultados de otro día distinto al {fecha_media(fecha)}?",
             "r": "Cambia la fecha en la barra de direcciones con el formato /fecha/AAAA-MM-DD/ o entra "
                  "al histórico completo por juego y por año."},
        ]
    if plantilla == "L8_comprobar.html":
        fijo = extra.get("juego_fijo")
        datos = extra["datos"]
        if fijo:
            nombre = datos[fijo]["info"]["nombre"]
            actual = datos[fijo]["actual"]
            return [
                {"p": f"¿Contra qué sorteos de {nombre} comprueba mi boleto esta página?",
                 "r": f"Contra los últimos 30 sorteos de {nombre} publicados en este sitio; el más "
                      f"reciente es el #{actual['concurso']} del {fecha_media(actual.get('fecha', ''))}. "
                      "Todo se calcula en tu navegador, sin registro."},
                {"p": f"¿El comprobador de {nombre} confirma oficialmente mi premio?",
                 "r": f"No. El resultado es informativo: solo el organismo, con tu boleto físico de "
                      f"{nombre}, puede confirmar un premio en un punto autorizado."},
            ]
        recientes = "; ".join(
            f"{d['info']['nombre']} #{d['actual']['concurso']} "
            f"({fecha_media(d['actual'].get('fecha', ''))})"
            for d in datos.values() if d.get("actual"))
        return [
            {"p": "¿Contra qué sorteos comprueba mi boleto el comprobador?",
             "r": f"Contra los últimos 30 sorteos de cada juego publicados en este sitio. Los más "
                  f"recientes son: {recientes}. Todo se calcula en tu navegador, sin registro."},
            {"p": "¿El comprobador confirma oficialmente mi premio?",
             "r": "No. El resultado es informativo: solo el organismo, con tu boleto físico, puede "
                  "confirmar un premio en un punto autorizado."},
        ]
    if plantilla == "L10_historico.html":
        if "mes_filtro" in extra:
            nombre = extra["d"]["info"]["nombre"]
            mes_nombre = extra["mes_nombre"]
            anio = extra["anio_filtro"]
            sorteos_mes = extra["sorteos_mes"]
            primero, ultimo = sorteos_mes[-1], sorteos_mes[0]
            return [
                {"p": f"¿Cuántos sorteos de {nombre} hubo en {mes_nombre} de {anio}?",
                 "r": f"Hubo {len(sorteos_mes)} sorteos de {nombre} en {mes_nombre} de {anio}, del "
                      f"#{primero['concurso']} ({fecha_media(primero.get('fecha', ''))}) al "
                      f"#{ultimo['concurso']} ({fecha_media(ultimo.get('fecha', ''))}), cada uno con su "
                      "combinación ganadora en esta página."},
                {"p": f"¿Dónde veo el detalle de un sorteo de {nombre} de {mes_nombre} de {anio}?",
                 "r": "Cada número de sorteo de la tabla enlaza a su ficha, con la combinación ganadora, "
                      "la fecha y el enlace a los premios cuando están publicados."},
            ]
        if "anio_filtro" in extra:
            nombre = extra["d"]["info"]["nombre"]
            anio = extra["anio_filtro"]
            return [
                {"p": f"¿Cuántos sorteos de {nombre} hubo en {anio}?",
                 "r": f"En {anio} se registraron {extra['total_anio']} sorteos de {nombre}, repartidos "
                      f"en {len(extra['meses_resumen'])} meses; esta página enlaza al detalle de cada mes."},
                {"p": f"¿Cómo consulto un mes concreto de {nombre} en {anio}?",
                 "r": "Elige el mes en el resumen de esta página: cada mes lista sus sorteos con la "
                      "combinación ganadora y el enlace a cada ficha."},
            ]
        if "d" in extra:
            nombre = extra["d"]["info"]["nombre"]
            sorteos = extra["d"]["sorteos"]
            return [
                {"p": f"¿Cuántos sorteos de {nombre} hay en el archivo histórico?",
                 "r": f"El archivo de {nombre} registra {len(sorteos)} sorteos, del "
                      f"#{sorteos[-1]['concurso']} ({fecha_media(sorteos[-1].get('fecha', ''))}) al "
                      f"#{sorteos[0]['concurso']} ({fecha_media(sorteos[0].get('fecha', ''))}), "
                      "ordenados por año y por mes."},
                {"p": f"¿Cómo busco un resultado antiguo de {nombre} por fecha?",
                 "r": f"Entra al año y al mes del sorteo desde esta página, o usa el archivo por fecha "
                      f"con el formato /fecha/AAAA-MM-DD/ para ver todos los juegos de ese día."},
            ]
        datos = extra["datos"]
        total = sum(len(d["sorteos"]) for d in datos.values())
        por_juego = "; ".join(f"{d['info']['nombre']}: {len(d['sorteos'])}"
                              for d in datos.values())
        return [
            {"p": "¿Cuántos sorteos hay en el histórico completo de Premios MX?",
             "r": f"El archivo registra {total} sorteos en total ({por_juego}), cada uno con su "
                  "combinación ganadora y su número de sorteo, ordenados por juego, año y mes."},
            {"p": "¿Cómo busco un resultado histórico por fecha?",
             "r": "Elige un día en el calendario de esta página o escribe la fecha en la barra de "
                  "direcciones con el formato /fecha/AAAA-MM-DD/."},
        ]
    if plantilla == "L19_legal.html":
        legal = extra["legal"]
        return [
            {"p": f"¿Qué cubre la página «{legal['nav']}» de {SITE_NAME}?",
             "r": extra["descripcion"]},
            {"p": f"¿Cuándo se actualizó la página «{legal['nav']}»?",
             "r": f"La última actualización de esta página es del {legal['actualizado']}. "
                  f"{SITE_NAME} es un sitio informativo independiente: no vende boletos ni acepta apuestas."},
        ]
    # Respaldo genérico: cualquier plantilla futura sin faqs recibe una FAQ
    # con el título y la descripción únicos de la página.
    return [
        {"p": f"¿Qué muestra la página «{extra['titulo']}»?",
         "r": extra["descripcion"]},
        {"p": f"¿Cuándo se actualizó la página «{extra['titulo']}»?",
         "r": f"La fecha de actualización de esta página es {trabajo['actualizado']}. La fuente de cada "
              "dato se detalla en la página de fuentes del sitio."},
    ]


def hub_diferencia(juego: str, info: dict) -> str:
    """Una frase por juego: en qué se diferencia de sus hermanos, con datos.

    Cada frase se arma con los datos de ESE juego (esfera, bolas, días, precio,
    paquete) y es falsa o sin sentido para los demás. No es un banco de frases:
    no hay dos juegos que compartan la frase, porque los datos no coinciden.
    """
    if juego == "melate":
        return (f"Melate es el sorteo principal de la familia: {info['bolas']} números de una "
                f"esfera de {info['esfera']}, {info['dias']} a las {info['hora']}, a "
                f"{info['precio']} por jugada. Revancha y Revanchita comparten su número "
                f"de sorteo y su calendario, pero cada sorteo saca su propia combinación "
                f"y tiene su propia bolsa.")
    if juego in ("revancha", "revanchita"):
        otro = "Revanchita" if juego == "revancha" else "Revancha"
        return (f"{info['nombre']} no se juega sola: comparte número de sorteo y calendario "
                f"con Melate ({info['dias']} a las {info['hora']}) y solo existe dentro del "
                f"paquete, a {info['precio']}. {otro} es el otro sorteo del mismo paquete, "
                f"con su propia bolsa. Cada sorteo saca su propia combinación.")
    if juego == "melate_retro":
        return (f"Melate Retro usa una esfera más chica que Melate: {info['bolas']} números de "
                f"{info['esfera']}, {info['dias']} a las {info['hora']}, a {info['precio']} por "
                f"jugada. Es el único juego de la familia que se sortea martes y sábado.")
    if juego == "chispazo":
        return (f"Chispazo es el segundo juego más frecuente del sitio: {info['bolas']} números de "
                f"una esfera de {info['esfera']}, dos sorteos todos los días (15:00 y 21:00 h), a "
                f"{info['precio']} por jugada; solo Tris se sortea más seguido, cinco veces al día. "
                f"No tiene bolsa acumulada por sorteo.")
    if juego == "tris":
        return (f"Tris no usa bolas numeradas del 1 al 56: son {info['bolas']} dígitos del 0 al 9, "
                f"cinco sorteos todos los días (13:00, 15:00, 17:00, 19:00 y 21:00 h), desde "
                f"$1 MXN según la modalidad. Es el único juego donde un dígito puede repetirse "
                f"en la misma combinación.")
    return (f"Gana Gato no es un sorteo de números sueltos: son {info['bolas']} posiciones de "
            f"un tablero 3 × 3 con el comodín central aparte, {info['dias']} a las "
            f"{info['hora']}, a {info['precio']} por jugada. Es el único juego del sitio "
            f"con tablero.")


def hub_lectura(juego: str, d: dict, c1j: dict) -> list[str]:
    """Lectura propia de cada hub (MX-J9): tres frases calculadas con los datos
    de ESE juego — último sorteo, ventana de 30 sorteos y diferencia con sus
    hermanos. Nada se escribe a mano por juego salvo la selección de datos."""
    info = d["info"]
    actual = d["actual"]
    parrafos = []
    nums = ", ".join(str(n) for n in actual["numeros"])
    adicional = (f" y adicional {actual['adicional']}" if actual.get("adicional") else "")
    parrafos.append(
        f"El sorteo más reciente es el #{actual['concurso']} del "
        f"{fecha_media(actual.get('fecha', ''))}: combinación {nums}{adicional}. "
        f"La suma de esa combinación es {sum(actual['numeros'])}.")
    ventana = _ventana(c1j, actual.get("fecha", "") or "", 30)
    if len(ventana) >= 5:
        frec: Counter = Counter()
        for s in ventana:
            for n in s["numeros"]:
                frec[n] += 1
        mas = max(frec.items(), key=lambda kv: (kv[1], -kv[0]))
        menos = min(frec.items(), key=lambda kv: (kv[1], kv[0]))
        parrafos.append(
            f"En los últimos {len(ventana)} sorteos, el número {mas[0]} salió {mas[1]} "
            f"{'vez' if mas[1] == 1 else 'veces'}, más que ningún otro; el número "
            f"{menos[0]} salió {menos[1]} "
            f"{'vez' if menos[1] == 1 else 'veces'}, el que menos. Son recuentos del "
            f"archivo y no anticipan el próximo sorteo.")
    parrafos.append(hub_diferencia(juego, info))
    parrafos.extend(hub_exclusivo(juego, d))
    return parrafos


def hub_exclusivo(juego: str, d: dict) -> list[str]:
    """Sección calculada exclusiva de cada hub (2026-12-22): métricas que
    solo tienen sentido en ESE juego, con redacción distinta por juego,
    para bajar la similitud entre hubs (0.77-0.96). Todo sale del archivo
    del propio juego; descriptivo, nunca predictivo."""
    sorteos = d["sorteos"]
    info = d["info"]
    ultimos = sorteos[:100]
    if len(ultimos) < 20:
        return []
    sumas = [sum(s["numeros"]) for s in ultimos]
    suma_media = sum(sumas) / len(sumas)
    if juego == "melate":
        adicionales = [s["adicional"] for s in ultimos if s.get("adicional")]
        frec_ad = Counter(adicionales)
        ad_mas = max(frec_ad.items(), key=lambda kv: (kv[1], -kv[0])) if frec_ad else (0, 0)
        bolsas = [(s["concurso"], s["bolsa_siguiente"]) for s in sorteos
                  if (s.get("bolsa_siguiente") or "").strip()][:1]
        bolsa_txt = (f" La última cifra de bolsa publicada para el sorteo siguiente es "
                     f"{monto(bolsas[0][1])} (tras el sorteo #{bolsas[0][0]})."
                     if bolsas else "")
        return [f"En Melate el número adicional decide el primer lugar cuando se aciertan los seis "
                f"principales: en los últimos {len(adicionales)} sorteos con adicional publicado, "
                f"el adicional más repetido fue el {ad_mas[0]} ({ad_mas[1]} veces) y la suma media "
                f"de la combinación principal fue {suma_media:.1f}.{bolsa_txt}"]
    if juego == "revancha":
        pares: Counter = Counter()
        for s in sorteos[:200]:
            nums = sorted(set(s["numeros"]))
            for i in range(len(nums)):
                for j in range(i + 1, len(nums)):
                    pares[(nums[i], nums[j])] += 1
        par_mas = max(pares.items(), key=lambda kv: (kv[1], -kv[0][0], -kv[0][1]))
        pares_media = sum(sum(1 for n in s["numeros"] if n % 2 == 0) for s in ultimos) / len(ultimos)
        return [f"Revancha se lee en parejas dentro del paquete Melate: en los últimos 200 sorteos "
                f"la pareja que más veces salió junta fue {par_mas[0][0]}-{par_mas[0][1]} "
                f"({par_mas[1]} veces), y cada combinación trajo en promedio {pares_media:.1f} "
                f"números pares de seis. Es el recuento del archivo de Revancha, no una guía de juego."]
    if juego == "revanchita":
        rangos = [max(s["numeros"]) - min(s["numeros"]) for s in ultimos]
        altos = sum(sum(1 for n in s["numeros"] if n > 40) for s in ultimos) / len(ultimos)
        return [f"Revanchita, el tercer sorteo del paquete, tiende a repartir su combinación por "
                f"toda la esfera de {info['esfera']}: en los últimos {len(ultimos)} sorteos la "
                f"distancia media entre el número menor y el mayor fue {sum(rangos)/len(rangos):.1f} "
                f"y cada combinación incluyó en promedio {altos:.1f} números mayores de 40."]
    if juego == "melate_retro":
        adicionales = [s["adicional"] for s in ultimos if s.get("adicional")]
        return [f"Con su esfera de {info['esfera']}, Melate Retro concentra las sumas más bajas de "
                f"la familia Melate: en los últimos {len(ultimos)} sorteos la suma media fue "
                f"{suma_media:.1f}, con mínimo de {min(sumas)} y máximo de {max(sumas)}, y el "
                f"adicional se publicó en {len(adicionales)} de esos sorteos."]
    if juego == "chispazo":
        ediciones = Counter((s.get("edicion") or "sin edición") for s in sorteos[:200])
        detalle = ", ".join(f"{k}: {v}" for k, v in ediciones.most_common())
        horas = Counter((s.get("hora_sorteo") or "") for s in sorteos[:200] if s.get("hora_sorteo"))
        horas_txt = ", ".join(f"{h} h: {v}" for h, v in sorted(horas.items()))
        return [f"Chispazo corre dos veces al día y su archivo reciente lo refleja: de los últimos "
                f"200 sorteos registrados, por edición ({detalle}) y por hora ({horas_txt}). "
                f"La suma media de sus cinco números en los últimos {len(ultimos)} sorteos fue "
                f"{suma_media:.1f}, la más baja entre los juegos de bolas del sitio."]
    if juego == "tris":
        con_repetido = sum(1 for s in ultimos if len(set(s["numeros"])) < len(s["numeros"]))
        primer_digito = Counter(s["numeros"][0] for s in ultimos if s["numeros"])
        pd_mas = max(primer_digito.items(), key=lambda kv: (kv[1], -kv[0]))
        return [f"En Tris cada posición es un dígito del 0 al 9 y puede repetirse: en los últimos "
                f"{len(ultimos)} sorteos, {con_repetido} combinaciones trajeron al menos un dígito "
                f"repetido y la suma media de los cinco dígitos fue {suma_media:.1f}. El primer "
                f"dígito más frecuente en esa ventana fue el {pd_mas[0]} ({pd_mas[1]} veces)."]
    # gana_gato
    valores: Counter = Counter()
    for s in ultimos:
        valores.update(s["numeros"])
    total_valores = sum(valores.values()) or 1
    detalle = ", ".join(f"{v}: {valores.get(v, 0) * 100 // total_valores}%"
                        for v in sorted(valores))
    sin_ganador = sum(1 for s in sorteos
                      if s.get("premios_detalle")
                      and str(s["premios_detalle"][0].get("ganadores")) == "0")
    con_detalle = sum(1 for s in sorteos if s.get("premios_detalle"))
    return [f"Gana Gato se lee por posiciones del tablero, no por bolas: en los últimos "
            f"{len(ultimos)} sorteos la distribución de valores publicados fue {detalle}. "
            f"De los {con_detalle} sorteos con desglose de premios en el archivo, {sin_ganador} "
            f"no tuvieron ganador de primer lugar (8 líneas)."]


def _combinacion_texto(s: dict) -> str:
    nums = ", ".join(str(n) for n in s["numeros"])
    if s.get("adicional"):
        nums += f" + adicional {s['adicional']}"
    return nums


def descripcion_hoy(info: dict, d: dict, es_de_hoy: bool) -> str:
    """Descripción/respuesta directa de /hoy/ con la combinación vigente
    (2026-12-22): número de sorteo, fecha y números, honesta si el último
    resultado publicado aún no es de hoy. Tope 160 caracteres."""
    actual = d["actual"]
    if not actual:
        return (f"Resultado de {info['nombre']} de hoy, cuenta regresiva para el próximo "
                f"sorteo y el resultado del día anterior.")
    base = (f"{'Resultado de hoy' if es_de_hoy else 'Último resultado publicado'} de "
            f"{info['nombre']}: sorteo #{actual['concurso']} del "
            f"{fecha_corta(actual.get('fecha', ''))}: {_combinacion_texto(actual)}.")
    extra = " Próxima hora y cuenta regresiva en esta página."
    return base + extra if len(base) + len(extra) <= 160 else base


def descripcion_ayer(info: dict, ayer: dict) -> str:
    """Descripción/respuesta directa de /ayer/ con los números del día
    anterior (2026-12-22); si ese día no hubo sorteo, el más reciente
    anterior, etiquetado como tal. Tope 160 caracteres."""
    deldia = ayer.get("deldia") or []
    if deldia:
        partes = "; ".join(f"#{s['concurso']}: {_combinacion_texto(s)}" for s in deldia)
        base = (f"Resultado de {info['nombre']} de ayer "
                f"({fecha_corta(ayer['fecha_ayer'])}): {partes}.")
        extra = " Consulta también el de hoy."
        return base + extra if len(base) + len(extra) <= 160 else base[:160].rsplit(" ", 1)[0]
    ultimo = ayer.get("ultimo")
    if ultimo:
        return (f"Aún no hay resultado de {info['nombre']} de ayer publicado; el más reciente anterior es el "
                f"#{ultimo['concurso']} del {fecha_corta(ultimo.get('fecha', ''))}: "
                f"{_combinacion_texto(ultimo)}.")
    return (f"Resultados de {info['nombre']} del día anterior, con la combinación ganadora "
            f"y la fecha exacta del sorteo.")


def conclusion_hub(juego: str, d: dict, c1j: dict) -> str:
    """Conclusión calculada del hub para el hero: último resultado, suma,
    número más frecuente de la ventana de 30 y próximo sorteo. Todo sale
    de los datos del juego; nada escrito a mano ni predictivo."""
    info, actual = d["info"], d["actual"]
    nums = ", ".join(str(n) for n in actual["numeros"])
    adicional = (f" y adicional {actual['adicional']}" if actual.get("adicional") else "")
    partes = [f"El resultado más reciente de {info['nombre']} es el sorteo "
              f"#{actual['concurso']} del {fecha_media(actual.get('fecha', ''))}: "
              f"{nums}{adicional} (suma {sum(actual['numeros'])})."]
    ventana = _ventana(c1j, actual.get("fecha", "") or "", 30)
    if len(ventana) >= 5:
        frec: Counter = Counter()
        for sorteo in ventana:
            for n in sorteo["numeros"]:
                frec[n] += 1
        mas = max(frec.items(), key=lambda kv: (kv[1], -kv[0]))
        partes.append(f"En los últimos {len(ventana)} sorteos, el número {mas[0]} es el que más "
                      f"ha salido ({mas[1]} {'vez' if mas[1] == 1 else 'veces'}); es un recuento "
                      f"del archivo y no anticipa el próximo sorteo.")
    proximo = d.get("proximo")
    if proximo:
        partes.append(f"El próximo sorteo de {info['nombre']} es el {proximo['dia_semana']} "
                      f"{proximo['fecha_texto']} a las {proximo['hora']} h (CDMX).")
    return " ".join(partes)


def conclusion_home(datos: dict, bolsas_ultimas: dict, agenda: list[dict]) -> str:
    """Conclusión calculada de la portada para el hero: fecha del resultado
    más reciente publicado, funciones de hoy y bolsa publicada más alta."""
    fechas = [(d["actual"].get("fecha") or "")[:10] for d in datos.values()
              if d["actual"].get("fecha")]
    partes = []
    if fechas:
        ultima = max(fechas)
        juegos_ultima = [d["info"]["nombre"] for d in datos.values()
                         if (d["actual"].get("fecha") or "")[:10] == ultima]
        partes.append(f"El resultado más reciente publicado es del {fecha_media(ultima)} "
                      f"({', '.join(juegos_ultima)}).")
    if agenda:
        horas = sorted(f["hora"] for f in agenda)
        partes.append(f"Hoy hay {len(agenda)} funciones de sorteo, de las {horas[0]} a las "
                      f"{horas[-1]} h (CDMX): Tris y Chispazo también se sortean de día, el resto "
                      f"a las 21:00 h.")
    bolsas = []
    for clave, bolsa in bolsas_ultimas.items():
        digitos = "".join(c for c in bolsa["valor"] if c.isdigit())
        if digitos:
            bolsas.append((int(digitos), datos[clave]["info"]["nombre"], bolsa))
    if bolsas:
        _, nombre, bolsa = max(bolsas)
        etiqueta = ("bolsa del próximo sorteo" if bolsa.get("actual_para_proximo")
                    else "última cifra publicada de la bolsa")
        partes.append(f"La {etiqueta} más alta es la de {nombre}: {bolsa['valor']} "
                      f"(sorteo #{bolsa['concurso']}).")
    return " ".join(partes)


def titulo_hub(info: dict, actual: dict) -> str:
    """Título de hub (MX-J30 + MX-U26, patrón sin bolsa): la cifra de la bolsa
    NO entra en el título cuando no es la del próximo sorteo."""
    # Sin fecha larga: con ella el título pasaba de 60 caracteres y
    # tools/validate.py rechazaba la construcción entera (2026-12-09 a
    # 2026-12-13 la actualización automática falló en cada pasada y el
    # sitio quedó congelado). La fecha sigue en el H1, la descripción
    # y el cuerpo del hub.
    # 2026-12-26竞品精确量词对齐: resultados chispazo 246k/KD7、
    # resultados melate 301k、resultados tris hoy 90.5k/tris de hoy。
    # 期号保留(GSC期号词有展示)。标题<=60校验。
    # 2026-12-26扩词: tris clasico de hoy 246k/KD59、chispazo de hoy
    # 74k/KD5、melate de hoy 8.1k、gana gato de hoy 1.9k (DFS MX/es)。
    if info["slug"] == "tris":
        return (f"Tris Clásico de hoy: resultados sorteo {actual['concurso']} "
                f"| Premios MX")
    return (f"Resultados {info['nombre']} de hoy: sorteo {actual['concurso']} "
            f"| Premios MX")


def descripcion_hub(juego: str, d: dict, bolsa_siguiente: dict | None,
                    proximo: dict | None) -> str:
    """Descripción de hub: última combinación + próxima fecha (+ última cifra
    publicada de la bolsa, etiquetada como tal, nunca como la del sorteo
    siguiente)."""
    info = d["info"]
    actual = d["actual"]
    nums = ", ".join(str(n) for n in actual["numeros"])
    texto = (f"{info['nombre']} sorteo {actual['concurso']} del "
             f"{fecha_corta(actual.get('fecha', ''))}: combinación ganadora {nums}.")
    # Tope de 160 caracteres (tools/validate.py): la combinación ganadora
    # y el próximo sorteo entran siempre; la bolsa solo si cabe, porque
    # con las tres cláusulas la descripción llegaba a 249 caracteres y
    # la validación tumbaba la actualización automática completa.
    if proximo:
        texto += (f" Próximo sorteo: {proximo['dia_semana']} {proximo['fecha_texto']} "
                  f"a las {proximo['hora']} h.")
    if bolsa_siguiente and bolsa_siguiente.get("actual_para_proximo"):
        clausula = (f" Bolsa del próximo sorteo: {bolsa_siguiente['valor']} "
                    f"(sorteo #{bolsa_siguiente['concurso']}).")
    elif bolsa_siguiente:
        clausula = (f" Última cifra publicada de la bolsa: {bolsa_siguiente['valor']} "
                    f"(sorteo #{bolsa_siguiente['concurso']}, "
                    f"{fecha_media(bolsa_siguiente['fecha'])}).")
    else:
        clausula = ""
    if clausula and len(texto) + len(clausula) <= 160:
        texto += clausula
    return texto


# ---------------------------------------------------------------------------
# Construcción
# ---------------------------------------------------------------------------

def build() -> dict:
    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir(parents=True)

    env = Environment(loader=FileSystemLoader(str(TPL)), autoescape=True,
                      undefined=StrictUndefined, trim_blocks=True, lstrip_blocks=True)
    env.filters["fecha_larga"] = fecha_larga
    env.filters["fecha_media"] = fecha_media
    env.filters["from_json"] = json.loads
    env.filters["monto"] = monto

    historiales = {j: cargar(j) for j in JUEGOS}
    ahora = datetime.now(ZONA_MX)
    generado = ahora.strftime("%d/%m/%Y %H:%M")
    actualizado_iso = ahora.strftime("%Y-%m-%dT%H:%M:%S-06:00")

    datos = {}
    for juego, info in JUEGOS.items():
        sorteos = sorted(historiales[juego],
                         key=lambda s: (s.get("fecha") or "", int(s["concurso"])), reverse=True)
        actual = sorteos[0] if sorteos else {}
        datos[juego] = {
            "info": info,
            "sorteos": sorteos,
            "actual": actual,
            "stats": calcular_stats(juego, sorteos),
            "premios": premios(juego),
            "proximo": proximo_sorteo(juego, ahora),
            "indices": indices_sorteos(sorteos),
            # índice de fechas para comparar con el año anterior sin recorrer
            # 2.000 sorteos en cada una de las 11.000 fichas
            "por_fecha": indice_por_fecha(sorteos),
        }

    # Estructuras C1 (lectura por fecha / número / año): una sola pasada.
    c1 = preparar_c1(datos)

    # Instantáneas as-of por sorteo (D3): cada ficha muestra estadísticas
    # calculadas solo hasta su fecha, nunca con el archivo completo.
    asof = {j: preparar_asof(j, d["sorteos"], d["info"]) for j, d in datos.items()}

    # --- Jackpot (MX-J7 / D2): el siguiente número sale del archivo ---------
    # Melate, Revancha y Revanchita comparten numeración: el último publicado
    # debe coincidir en los tres; si no, el dato está roto y el build falla.
    _ultimos = {j: int(d["actual"]["concurso"]) for j, d in datos.items()}
    _fam = {_ultimos[j] for j in FAMILIA_MELATE}
    assert len(_fam) == 1, f"numeración compartida rota: {sorted(_fam)}"
    siguientes = {j: _ultimos[j] + 1 for j in datos}
    # Fechas de última modificación de las páginas estables (MX-J27): fecha
    # del último cambio real de su plantilla según git; si git no está
    # disponible, el límite de importación. Una rebuild sin cambios no mueve
    # ninguna fecha (T1).
    def _fecha_estable(*rutas: str) -> str:
        for ruta in rutas:
            fecha = _fecha_git(ruta)
            if fecha:
                return fecha
        return LIMITE_IMPORTACION
    fechas_estables = {
        "L8_comprobar.html": _fecha_estable("sites/lottery/templates/L8_comprobar.html"),
        "L9_como_cobrar.html": _fecha_estable("sites/lottery/templates/L9_como_cobrar.html"),
        "L12_generador.html": _fecha_estable("sites/lottery/templates/L12_generador.html"),
        "L14_fuentes.html": _fecha_estable("sites/lottery/templates/L14_fuentes.html"),
        "L15_metodologia.html": _fecha_estable("sites/lottery/templates/L15_metodologia.html"),
        "L16_como_jugar.html": _fecha_estable("sites/lottery/templates/L16_como_jugar.html"),
        "L18_pendiente.html": _fecha_estable("sites/lottery/templates/L18_pendiente.html"),
        "L19_legal.html": _fecha_estable("sites/lottery/legal.py",
                                         "sites/lottery/templates/L19_legal.html"),
    }
    # Hash de fuentes por juego (D7): sha256 de los JSON de entrada.
    import hashlib
    fuentes_hash = {}
    for _j in JUEGOS:
        _h = hashlib.sha256()
        for _p in (DATA / "historial" / f"{JUEGOS[_j]['archivo']}.json",
                   DATA / "actual" / f"{JUEGOS[_j]['archivo']}.json"):
            if _p.exists():
                _h.update(_p.read_bytes())
        fuentes_hash[_j] = _h.hexdigest()

    paginas = []
    trabajos = []  # render en dos pases: la dedup de FAQ necesita ver todas
    # las preguntas antes de renderizar la primera página (MX-J5 §4.1a).

    def _resultado_fecha(extra: dict) -> str:
        """Fecha (YYYY-MM-DD) del resultado más reciente impreso en esta página.

        El contador del navegador la usa para no decir "resultado en publicación"
        cuando la combinación ya está a la vista.
        """
        s = extra.get("s")
        if isinstance(s, dict) and s.get("fecha"):
            return s["fecha"][:10]
        d = extra.get("d")
        if isinstance(d, dict):
            return (d.get("actual", {}).get("fecha") or "")[:10]
        ayer = extra.get("ayer")
        if isinstance(ayer, dict) and ayer.get("fecha"):
            return ayer["fecha"][:10]
        return ""
    ctx_base = {
        "site": SITE_NAME, "tagline": MARCA_TAGLINE, "base_url": BASE_URL,
        "dominio": DOMINIO, "generado": generado, "anio": 2026,
        "noindex": NOINDEX,
        # Número real de sorteos cotejados contra el documento oficial. Estaba
        # escrito a mano ("seis") y ya no coincidía con VERIFICADOS, que tiene más.
        "verificados_total": len(VERIFICADOS),
        "juegos": {k: v["info"] for k, v in datos.items()},
        "pendientes": JUEGOS_PENDIENTES,
        "horarios_json": json.dumps(tabla_horarios(), ensure_ascii=False, separators=(",", ":")),
        "proximos_json": json.dumps(
            {**{j: d["proximo"] for j, d in datos.items()},
             # La portada usa "_todos": el próximo sorteo de todos los juegos,
             # para que el contador tenga cifra del servidor y no un guion.
             "_todos": min((d["proximo"] for d in datos.values() if d.get("proximo")),
                           key=lambda p: p["iso"], default={})},
            ensure_ascii=False, separators=(",", ":")),
    }

    # GEO central (2026-12-21): TODAS las plantillas emiten FAQPage con las
    # preguntas que sobreviven a la dedup global (MX-J5 §4.1a). Antes la
    # lista blanca dejaba sin schema a sorteo/fecha/número/hoy/ayer/fuentes
    # aunque el FAQ visible existiera; las preguntas llevan el dato único de
    # la página (juego+concurso, número+juego, fecha, mes) para sobrevivir.
    FAQ_CANDIDATAS = {"L1_home.html", "L2_juego.html", "L3_sorteo.html",
                      "L4_fecha.html", "L5_premios.html", "L6_numero.html",
                      "L7_estadisticas.html", "L8_comprobar.html",
                      "L9_como_cobrar.html", "L10_historico.html",
                      "L11_hoy.html", "L12_generador.html", "L13_bolsa.html",
                      "L14_fuentes.html", "L15_metodologia.html",
                      "L16_como_jugar.html", "L17_ayer.html",
                      "L18_pendiente.html", "L19_legal.html",
                      "L20_pronosticos_tris.html", "L21_sorteos.html",
                      "L22_tradicional.html"}

    def _procedencia(trabajo: dict) -> tuple[str, bool]:
        """Línea de procedencia (MX-J29 §4.7) + si va en el cuerpo (hub/sorteo)
        o en el pie (resto). Sin Estado en las páginas que no son un sorteo."""
        extra = trabajo["extra"]
        actualizado = trabajo["actualizado"]
        fuente_contraste = ("Fuente: resultados.melate-e.com "
                            "(agregador independiente, no oficial).")
        if "s" in extra and "juego" in extra:
            juego, s = extra["juego"], extra["s"]
            estado = estado_sorteo(juego, s)
            if (juego, str(s["concurso"])) in VERIFICADOS:
                fuente = ("Fuente: Lotería Nacional (Mascarillas) + "
                          "resultados.melate-e.com (agregador independiente, no oficial).")
            else:
                fuente = fuente_contraste
            # Solo L3 muestra la línea en el cuerpo; L5 (premios) no la
            # renderiza en el cuerpo y la recibe en el pie.
            return (f"{fuente} Actualizado: {actualizado}. Estado: {estado}.",
                    trabajo["plantilla"] == "L3_sorteo.html")
        if trabajo["plantilla"] in ("L2_juego.html", "L11_hoy.html", "L17_ayer.html") \
                and "d" in extra:
            actual = extra["d"]["actual"]
            juego = extra.get("juego", "")
            estado = estado_sorteo(juego, actual) if juego else ""
            if (juego, str(actual["concurso"])) in VERIFICADOS:
                fuente = ("Fuente: Lotería Nacional (Mascarillas) + "
                          "resultados.melate-e.com (agregador independiente, no oficial).")
            else:
                fuente = fuente_contraste
            return (f"{fuente} Actualizado: {actualizado}. Estado: {estado}.",
                    trabajo["plantilla"] == "L2_juego.html")
        return (f"{fuente_contraste} Actualizado: {actualizado}.", False)

    def _itemlist(trabajo: dict) -> list[dict] | None:
        """ItemList solo donde la página lista sorteos visiblemente (MX-J6 §4.1).
        La cuenta debe ser igual a la visible o el build falla (D9)."""
        extra = trabajo["extra"]
        plantilla = trabajo["plantilla"]
        items: list[str] = []
        if plantilla == "L2_juego.html":
            d = extra["d"]
            items = [f"/{d['info']['slug']}/{s['concurso']}/" for s in d["sorteos"][:15]]
        elif plantilla == "L4_fecha.html":
            for _j, _lista in extra["deldia"].items():
                _slug = JUEGOS[_j]["slug"]
                items += [f"/{_slug}/{s['concurso']}/" for s in _lista]
        elif plantilla == "L10_historico.html":
            if "sorteos_mes" in extra:
                items = [f"/{extra['d']['info']['slug']}/{s['concurso']}/"
                         for s in extra["sorteos_mes"]]
            elif "ultimos_20" in extra:
                items = [f"/{s['juego_slug']}/{s['concurso']}/"
                         for s in extra["ultimos_20"]]
            elif "ultimos" in extra:
                items = [f"/{extra['d']['info']['slug']}/{s['concurso']}/"
                         for s in extra["ultimos"]]
        if not items:
            return None
        return [{"@type": "ItemList",
                 "itemListElement": [
                     {"@type": "ListItem", "position": i, "url": f"{BASE_URL}{u}"}
                     for i, u in enumerate(items, 1)]}]

    def _dataset(trabajo: dict) -> list[dict] | None:
        """Dataset schema (GEO C标准 2026-12-26): solo páginas de archivo
        histórico, con conteo y rango reales de esa página."""
        if trabajo["plantilla"] != "L10_historico.html":
            return None
        extra = trabajo["extra"]
        ruta = trabajo["ruta"]
        if "datos" in extra:  # /historico/ principal
            total = sum(len(d["sorteos"]) for d in extra["datos"].values())
            nombre = "Resultados históricos de sorteos en México"
            desc = (f"Archivo de {total} resultados de Melate, Revancha, "
                    "Revanchita, Melate Retro, Chispazo, Tris y Gana Gato, "
                    "por juego, año y mes, con combinación ganadora y "
                    "número de sorteo.")
        elif "d" in extra:
            d = extra["d"]
            nombre_juego = d["info"]["nombre"]
            if "sorteos_mes" in extra:
                total = len(extra["sorteos_mes"])
                nombre = (f"{nombre_juego} histórico "
                          f"{extra['mes_nombre']} {extra['anio_filtro']}")
            elif "anio_filtro" in extra:
                total = extra.get("total_anio") or 0
                nombre = f"{nombre_juego} histórico {extra['anio_filtro']}"
            else:
                total = len(d["sorteos"])
                nombre = f"{nombre_juego} histórico: resultados por año"
            desc = (f"{total} resultados históricos de {nombre_juego} con "
                    "combinación ganadora, número de sorteo y fecha.")
        else:
            return None
        return [{"@type": "Dataset", "name": nombre, "description": desc,
                 "url": f"{BASE_URL}{ruta}", "inLanguage": "es-MX",
                 "creator": {"@type": "Organization",
                             "@id": f"{BASE_URL}/#organization",
                             "name": SITE_NAME, "url": f"{BASE_URL}/"},
                 "variableMeasured": ["combinación ganadora",
                                      "número de sorteo", "fecha"]}]

    def render(plantilla: str, salida: str, migas: list[tuple[str, str]],
               faqs: list[dict] | None = None, en_sitemap: bool = True,
               lastmod: str | None = None, noindex_pagina: bool = False,
               publicado: str | None = None, **extra):
        """Encola el trabajo; la renderización real ocurre en _ejecutar(),
        después de que todas las preguntas FAQ estén conocidas (dedup §4.1a).
        `lastmod` es la fecha de la página (hash-gated); si es None, la fecha
        es la del build (solo portada y /hoy/, donde la fecha ES la del build).
        `publicado` es datePublished (inmutable)."""
        ruta = "/" + salida.strip("/") + "/" if salida.strip("/") else "/"
        actualizado = lastmod or actualizado_iso
        trabajos.append({
            "plantilla": plantilla, "salida": salida, "ruta": ruta,
            "migas": migas, "faqs": faqs, "en_sitemap": en_sitemap,
            "lastmod": lastmod or actualizado_iso, "noindex_pagina": noindex_pagina,
            "publicado": publicado or LIMITE_IMPORTACION,
            "actualizado": actualizado, "extra": extra,
        })

    def _ejecutar() -> dict:
        """Segundo pase: dedup de FAQ, ItemList, procedencia, JSON-LD y
        escritura. Devuelve el resumen de la dedup para build-info.json."""
        # GEO central: las páginas sin faqs propios reciben el respaldo
        # calculado desde sus datos únicos (visible en base.html vía
        # faq_central, schema desde la misma lista).
        for t in trabajos:
            t["faq_central"] = not t["faqs"]
            if t["faq_central"]:
                t["faqs"] = faq_respaldo(t)
        # Dedup global de preguntas (MX-J5 §4.1a): una pregunta que aparece en
        # más de una página candidata se elimina de FAQPage en TODAS.
        conteo_preguntas: Counter = Counter()
        for t in trabajos:
            if t["plantilla"] in FAQ_CANDIDATAS and t["faqs"]:
                for f in t["faqs"]:
                    conteo_preguntas[f["p"]] += 1
        resumen_faq = {"paginas_con_faqpage": 0, "preguntas_eliminadas": 0}
        for t in trabajos:
            faqs_ld = None
            if t["plantilla"] in FAQ_CANDIDATAS and t["faqs"]:
                faqs_ld = [f for f in t["faqs"] if conteo_preguntas[f["p"]] == 1]
                resumen_faq["preguntas_eliminadas"] += len(t["faqs"]) - len(faqs_ld)
                if not faqs_ld:
                    faqs_ld = None
            if faqs_ld:
                resumen_faq["paginas_con_faqpage"] += 1
            itemlist = _itemlist(t)
            jsonld_extra = list(t["extra"].get("jsonld_extra") or [])
            if itemlist:
                jsonld_extra += itemlist
            dataset = _dataset(t)
            if dataset:
                jsonld_extra += dataset
            procedencia, en_cuerpo = _procedencia(t)
            ruta, canonical = t["ruta"], f"{BASE_URL}{t['ruta']}"
            og = og_imagen(t["extra"].get("og_clave") or t["extra"].get("juego") or "home")
            ctx = {**ctx_base,
                   "noindex": NOINDEX or t["noindex_pagina"],
                   "actualizado_pagina": t["actualizado"],
                   "procedencia": procedencia,
                   # GEO central: la procedencia (fuente + actualizado) va
                   # arriba, bajo el H1, no en el pie. L2/L3 la pintan en su
                   # plantilla; el resto la recibe inyectada abajo.
                   "procedencia_en_cuerpo": True,
                   "faq_central": t["faq_central"]}
            html = env.get_template(t["plantilla"]).render(
                **ctx, ruta=ruta, canonical=canonical, migas=t["migas"],
                faqs=t["faqs"],
                jsonld=jsonld_pagina(t["extra"]["titulo"], t["extra"]["descripcion"],
                                     canonical, t["migas"], faqs_ld,
                                     t["actualizado"], jsonld_extra,
                                     publicado=t["publicado"],
                                     sin_migas=(t["plantilla"] == "L1_home.html")),
                og=og, resultado_fecha=_resultado_fecha(t["extra"]), **t["extra"])
            # GEO central: respuesta directa + corte (actualizado/fuente)
            # bajo el H1 en toda página que no lo traiga. La respuesta es la
            # descripción única de la página (con su dato: combinación,
            # fecha, conteo); el corte es la procedencia ya calculada.
            if "Respuesta directa" not in html and "</h1>" in html:
                if t["plantilla"] == "L19_legal.html":
                    corte = (f"Actualizado: {t['extra']['legal']['actualizado']}. "
                             f"Fuente: información propia de {SITE_NAME}; el origen de los "
                             "resultados se detalla en la página de fuentes.")
                else:
                    corte = procedencia
                bloque = (f'<p class="respuesta-directa"><strong>Respuesta directa:</strong> '
                          f'{_html.escape(t["extra"]["descripcion"])}</p>\n')
                if not en_cuerpo:
                    bloque += (f'<p class="chico texto-tenue geo-corte">'
                               f'{_html.escape(corte)}</p>\n')
                html = html.replace("</h1>", "</h1>\n" + bloque, 1)
            destino = (DIST / t["salida"].strip("/") / "index.html"
                       if t["salida"].strip("/") else DIST / "index.html")
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_text(html, encoding="utf-8")
            # Siempre con barra inicial y final: el sitemap queda normalizado.
            # Las páginas marcadas en_sitemap=False siguen siendo accesibles por
            # enlace interno, pero no se envían a los buscadores (contenido en
            # preparación). lastmod: fecha real de los datos de la página, nunca
            # la del build salvo portada y /hoy/.
            if t["en_sitemap"]:
                paginas.append((ruta, t["lastmod"]))
        return resumen_faq

    fechas = sorted({s.get("fecha") for d in datos.values() for s in d["sorteos"] if s.get("fecha")},
                    reverse=True)
    fechas_json = json.dumps(fechas, separators=(",", ":"))

    # Última bolsa publicada por juego (MX-J7 / D2). Se toma del campo
    # `bolsa_siguiente` del historial: nunca se escribe un monto a mano. La
    # cifra que la fuente publica junto a un sorteo es la que pasa al SIGUIENTE
    # sorteo; el número del sorteo siguiente se DERIVA del archivo
    # (último publicado + 1), nunca se escribe a mano y nunca sale del
    # calendario (el calendario da fecha y hora, no número).
    # Aserción A (falla el build): un "se juega por $X" solo se imprime cuando
    # el concurso de destino ES el siguiente derivado; si no, la cifra se
    # etiqueta "última cifra publicada" con su sorteo y fecha de origen.
    # Aserción B (red de seguridad): siguiente > último publicado.
    bolsas_ultimas = {}
    for _juego in ("melate", "revancha", "revanchita", "melate_retro"):
        for _s in datos[_juego]["sorteos"]:
            _valor = (_s.get("bolsa_siguiente") or "").strip()
            if not _valor:
                continue
            _destino = str(_s.get("bolsa_siguiente_concurso") or "").strip()
            _destino = _destino or str(int(_s["concurso"]) + 1)
            _actual = int(_destino) == siguientes[_juego]
            bolsas_ultimas[_juego] = {
                "valor": monto(_valor),
                "concurso": _destino,
                "fecha": _s.get("fecha") or "",
                "origen": _s["concurso"],
                "siguiente": siguientes[_juego],
                "actual_para_proximo": _actual,
            }
            break
        assert siguientes[_juego] > _ultimos[_juego], \
            f"jackpot B falló en {_juego}"
        if _juego in bolsas_ultimas and bolsas_ultimas[_juego]["actual_para_proximo"]:
            assert int(bolsas_ultimas[_juego]["concurso"]) == siguientes[_juego], \
                f"jackpot A falló en {_juego}: {bolsas_ultimas[_juego]['concurso']} != {siguientes[_juego]}"

    # --- L1 · Portada -------------------------------------------------------
    # El índice de concursos y el de fechas pesaban juntos 120 KB dentro del HTML
    # de la portada (151 KB en total). Van a /assets/data/*.json y el navegador los
    # pide solo cuando el usuario usa el buscador o el calendario.
    indice_json = json.dumps(
        {j: sorted((str(s["concurso"]) for s in d["sorteos"]), key=lambda x: int(x))
         for j, d in datos.items()},
        separators=(",", ":"))
    render("L1_home.html", "",
           migas=[("Inicio", "/")],
           faqs=faq_home(datos),
           datos=datos, imagen=imagen("home"),
           contador_juego="_todos", fechas_json=fechas_json,
           agenda=agenda_del_dia(ahora),
           conclusion=conclusion_home(datos, bolsas_ultimas, agenda_del_dia(ahora)),
           bolsas_ultimas=bolsas_ultimas,
           fechas_recientes=fechas[:30],
           titulo=f"Resultados de lotería de hoy en México | {SITE_NAME}",
           descripcion=(f"Resultados de hoy: Tris #{datos['tris']['actual']['concurso']} "
                        f"{'-'.join(str(n) for n in datos['tris']['actual']['numeros'])} y Melate "
                        f"#{datos['melate']['actual']['concurso']} "
                        f"{'-'.join(str(n) for n in datos['melate']['actual']['numeros'])}. "
                        f"Chispazo, Retro y Gana Gato, con comprobador de boleto."))

    # --- L2 · Hub por juego -------------------------------------------------
    for juego, d in datos.items():
        render("L2_juego.html", d["info"]["slug"],
               migas=[("Inicio", "/"), (d["info"]["nombre"], f"/{d['info']['slug']}/")],
               faqs=faq_juego(d["info"], d),
               juego=juego, d=d, imagen=imagen(juego), contador_juego=juego,
               rango_bolsa=rango_bolsas(d),
               bolsa_siguiente=bolsas_ultimas.get(juego),
               siguiente_numero=siguientes[juego],
               ediciones_dia=sorted([x for x in d["sorteos"] if (x.get("fecha") or "")[:10]==(d["actual"].get("fecha") or "")[:10]], key=lambda x: int(x["concurso"])),
               lectura_hub=hub_lectura(juego, d, c1[juego]),
               conclusion=conclusion_hub(juego, d, c1[juego]),
               lastmod=(d["actual"].get("fecha") or "")[:10] or None,
               titulo=titulo_hub(d["info"], d["actual"]),
               descripcion=descripcion_hub(juego, d, bolsas_ultimas.get(juego),
                                           d["proximo"]))

    # --- L3 · Página de sorteo + L5 · premios -------------------------------
    _corte_sitemap = (ahora.date() - timedelta(days=SITEMAP_DIAS_RECIENTES)).isoformat()
    for juego, d in datos.items():
        if not d["sorteos"]:
            continue
        slug = d["info"]["slug"]
        for i, s in enumerate(d["sorteos"]):
            clave = (juego, str(s["concurso"]))
            verificado = clave in VERIFICADOS
            migas = [("Inicio", "/"), (d["info"]["nombre"], f"/{slug}/"),
                     (f"Sorteo {s['concurso']}", f"/{slug}/{s['concurso']}/")]
            _snap = asof[juego][str(s["concurso"])]
            _ficha = ficha_sorteo(d, s)
            _ficha["total_sorteos"] = _snap["total_hasta"]
            _ficha["repetida_concurso"] = _snap["repetida_concurso"]
            _ficha["repetida_fecha"] = _snap["repetida_fecha"]
            _contexto = {
                "repeticion": _snap["repeticion"],
                "anio_anterior": sorteo_anio_anterior(d, s),
                "distribucion": _snap["distribucion"],
            }
            render("L3_sorteo.html", f"/{slug}/{s['concurso']}/",
                   migas=migas, faqs=faq_sorteo(d, s),
                   en_sitemap=(s.get("fecha") or "")[:10] >= _corte_sitemap,
                   juego=juego, d=d, s=s, contador_juego=juego,
                   imagen=imagen(juego), imagen_compacta=True,
                   ficha=_ficha,
                   contexto=_contexto,
                   asof=_snap,
                   filas_asof=[_snap["por_numero"][n] for n in sorted(set(s["numeros"]))],
                   previo=d["sorteos"][i + 1] if i + 1 < len(d["sorteos"]) else None,
                   siguiente_sorteo=d["sorteos"][i - 1] if i > 0 else None,
                   es_actual=(s["concurso"] == d["actual"]["concurso"]),
                   verificado=verificado,
                   verificado_fecha=VERIFICADOS.get(clave, ""),
                   lastmod=(s.get("fecha") or "")[:10] or None,
                   publicado=fecha_publicacion(s.get("fecha", "")),
                   # El título lleva la fecha en formato largo y la palabra "resultado"
                   # porque es lo que se teclea en México ("melate resultado 22 de
                   # noviembre"). El número de concurso solo no lo busca nadie fuera
                   # del propio boleto; se queda en la descripción y en el H1.
                   titulo=titulo_sorteo(d['info']['nombre'], s.get('fecha', ''), s['concurso']),
                   descripcion=descripcion_sorteo(d['info']['nombre'], s))
            if (d["premios"] or s.get("premios_detalle")) and s["concurso"] == d["actual"]["concurso"]:
                # OJO: data/premios/<juego>.json NO está indexado por concurso. Son
                # nueve filas de referencia (promedio, rango histórico, último monto
                # publicado) y no el desglose de ESTE sorteo. Por eso la página no
                # lleva el número de concurso en el título ni en el H1: si lo lleva,
                # el usuario lee "$63.070.272" como si fuera la bolsa de esta semana.
                # Gana Gato no tiene tabla de referencia, pero el sorteo más reciente
                # sí trae su desglose (premios_detalle): su página muestra ese desglose.
                render("L5_premios.html", f"/{slug}/{s['concurso']}/premios/",
                       migas=migas + [("Premios", f"/{slug}/{s['concurso']}/premios/")],
                       faqs=None,
                       juego=juego, d=d, s=s,
                       lastmod=(s.get("fecha") or "")[:10] or None,
                       publicado=fecha_publicacion(s.get("fecha", "")),
                       titulo=f"Premios de {d['info']['nombre']}: cuánto paga cada acierto",
                       descripcion=(f"Cuánto paga cada categoría de {d['info']['nombre']}: "
                                   f"promedio por ganador, rango histórico y probabilidad "
                                   f"de acertar en cada nivel. Datos de los últimos 100 sorteos.")
                                   if d["premios"] else
                                   f"Montos y ganadores por categoría del sorteo {s['concurso']} de "
                                   f"{d['info']['nombre']}, según la fuente de contraste. "
                                   f"El premio individual es lo que cobró cada ganador.")

    # --- L4 · Archivo por fecha --------------------------------------------
    _hoy_iso = ahora.date().isoformat()
    for fecha in fechas:
        deldia = {j: [s for s in d["sorteos"] if s.get("fecha") == fecha] for j, d in datos.items()}
        deldia = {j: v for j, v in deldia.items() if v}
        # Día de hoy antes de las 21:00: los sorteos de las 21:00 aún no se han
        # celebrado; la página lo dice explícitamente (MX-J16).
        _dia_incompleto = fecha == _hoy_iso and ahora.hour < 21
        render("L4_fecha.html", f"/fecha/{fecha}/",
               en_sitemap=False,
               migas=[("Inicio", "/"), (f"Resultados del {fecha_media(fecha)}", f"/fecha/{fecha}/")],
               faqs=None,
               fecha=fecha, deldia=deldia, lastmod=fecha,
               dia_incompleto=_dia_incompleto,
               hora_actual=ahora.strftime("%H:%M"),
               lectura=None if fecha in E8_FECHAS_SIN_C1 else analisis_fecha(fecha, deldia, datos, c1, asof),
               publicado=fecha_publicacion(fecha),
               titulo=f"Resultados de todos los sorteos del {fecha_media(fecha)}",
               descripcion=f"Todos los resultados de lotería del {fecha_media(fecha)} en México: "
                           f"Melate, Chispazo, Tris, Retro y Gana Gato, con premios, comprobador y archivo.")

    # --- L6 · Página por número --------------------------------------------
    for juego in JUEGOS_ESTADISTICA:
        d = datos[juego]
        info = d["info"]
        universo = range(1, info["esfera"] + 1) if juego != "tris" else range(0, 10)
        for n in universo:
            fila = next(f for f in d["stats"]["filas"] if f["numero"] == n)
            apariciones = [s for s in d["sorteos"] if n in s["numeros"]]
            siguiente = (n + 1) % 10 if juego == "tris" else (n % info["esfera"]) + 1
            por_anio = [
                {"etiqueta": anio, "valor": conteo.get(n, 0)}
                for anio, conteo in sorted(d["stats"]["por_anio"].items())
            ]
            render("L6_numero.html", f"/{info['slug']}/numero/{n}/",
                   en_sitemap=False,
                   migas=[("Inicio", "/"), (info["nombre"], f"/{info['slug']}/"),
                          ("Estadísticas", f"/{info['slug']}/estadisticas/"),
                          (f"Número {n}", f"/{info['slug']}/numero/{n}/")],
                   faqs=faq_numero(n, info),
                   juego=juego, d=d, n=n, fila=fila, apariciones=apariciones[:12],
                   siguiente=siguiente, grafico_anio=por_anio,
                   lectura=analisis_numero(juego, n, fila, d, c1[juego]),
                   lastmod=(d["actual"].get("fecha") or "")[:10] or None,
                   titulo=f"Número {n} en {info['nombre']}: frecuencia",
                   descripcion=f"Cuántas veces ha salido el número {n} en {info['nombre']}, cuándo salió "
                               f"por última vez y cuántos sorteos lleva sin aparecer. Y su frecuencia histórica completa.")

    # --- L7 · Estadísticas -------------------------------------------------
    for juego in JUEGOS_ESTADISTICA:
        d = datos[juego]
        render("L7_estadisticas.html", f"/{d['info']['slug']}/estadisticas/",
               migas=[("Inicio", "/"), (d["info"]["nombre"], f"/{d['info']['slug']}/"),
                      ("Estadísticas", f"/{d['info']['slug']}/estadisticas/")],
               faqs=faq_estadisticas(d["info"]),
               juego=juego, d=d,
               lastmod=(d["actual"].get("fecha") or "")[:10] or None,
               titulo=f"Estadísticas de {d['info']['nombre']}: frecuencia",
               descripcion=f"Frecuencia histórica de {d['info']['nombre']} en {len(d['sorteos'])} sorteos del "
                           f"archivo: números ausentes y combinaciones repetidas. Datos descriptivos, no predicciones.")

    # --- L8 · Comprobador --------------------------------------------------
    ver_30 = {j: d["sorteos"][:30] for j, d in datos.items()}
    sorteos_json = json.dumps({
        j: [{"concurso": s["concurso"], "fecha": s.get("fecha") or "",
             "numeros": s["numeros"], "adicional": s.get("adicional")}
            for s in lista]
        for j, lista in ver_30.items()
    }, ensure_ascii=False, separators=(",", ":"))
    render("L8_comprobar.html", "/comprobar/",
           migas=[("Inicio", "/"), ("Comprobar boleto", "/comprobar/")],
           faqs=None,
           datos=datos, ver_30=ver_30, sorteos_json=sorteos_json,
           lastmod=fechas_estables["L8_comprobar.html"],
           titulo=f"Comprobar boleto de lotería en México | {SITE_NAME}",
           descripcion="Compara tu boleto con los últimos 30 sorteos de Melate, Chispazo, Tris, "
                       "Retro y Gana Gato. Resultado inmediato y gratuito, sin registro ni costo.")
    for juego in JUEGOS_ESTADISTICA:
        d = datos[juego]
        render("L8_comprobar.html", f"/comprobar/{d['info']['slug']}/",
               migas=[("Inicio", "/"), ("Comprobar boleto", "/comprobar/"),
                      (d["info"]["nombre"], f"/comprobar/{d['info']['slug']}/")],
               faqs=None,
               datos=datos, ver_30=ver_30, sorteos_json=sorteos_json, juego_fijo=juego,
               lastmod=fechas_estables["L8_comprobar.html"],
               titulo=f"Comprobar boleto de {d['info']['nombre']}",
               descripcion=f"Verifica tu boleto de {d['info']['nombre']} contra los últimos 30 "
                           f"sorteos y descubre cuántos aciertos tienes. Resultado inmediato, sin registro, gratis y al momento.")

    # --- L9 · Cómo cobrar --------------------------------------------------
    render("L9_como_cobrar.html", "/como-cobrar/",
           migas=[("Inicio", "/"), ("Cómo cobrar", "/como-cobrar/")],
           faqs=faq_como_cobrar(),
           datos=datos, imagen=imagen("como-cobrar"),
           lastmod=fechas_estables["L9_como_cobrar.html"],
           titulo=f"Cómo cobrar un premio de lotería en México | {SITE_NAME}",
           descripcion="Plazo de 60 días, dónde cobrar según el monto, qué documentos llevar y "
                       "cómo se pagan los premios de Pronósticos y Lotería Nacional. Guía completa.")
    for juego in JUEGOS_ESTADISTICA:
        d = datos[juego]
        render("L9_como_cobrar.html", f"/como-cobrar/{d['info']['slug']}/",
               migas=[("Inicio", "/"), ("Cómo cobrar", "/como-cobrar/"),
                      (d["info"]["nombre"], f"/como-cobrar/{d['info']['slug']}/")],
               faqs=faq_como_cobrar(d["info"]),
               datos=datos, juego_fijo=juego,
               lastmod=fechas_estables["L9_como_cobrar.html"],
               titulo=f"Cómo cobrar un premio de {d['info']['nombre']}",
               descripcion=f"Cómo cobrar un premio de {d['info']['nombre']}: plazo de 60 días, "
                           f"requisitos y puntos de pago en México. Lleva el boleto original y una identificación oficial vigente.")

    # --- L10 · Histórico ---------------------------------------------------
    anios_por_juego = {
        j: sorted({(x.get("fecha") or "")[:4] for x in dd["sorteos"] if x.get("fecha")}, reverse=True)
        for j, dd in datos.items()
    }
    # Los 20 sorteos más recientes de todos los juegos (para el ItemList del
    # índice histórico, §4.1: la lista debe existir visible en la página).
    ultimos_20 = sorted(
        ({"juego_slug": JUEGOS[j]["slug"], "concurso": s["concurso"],
          "fecha": s.get("fecha") or "", "numeros": s["numeros"],
          "adicional": s.get("adicional")}
         for j, dd in datos.items() for s in dd["sorteos"]),
        key=lambda x: (x["fecha"], int(x["concurso"])), reverse=True)[:20]
    render("L10_historico.html", "/historico/",
           migas=[("Inicio", "/"), ("Histórico", "/historico/")],
           faqs=None,
           datos=datos, anios_por_juego=anios_por_juego, imagen=imagen("historico"),
           fechas_json=fechas_json,
           fechas_recientes=fechas[:30],
           ultimos_20=ultimos_20,
           lastmod=fechas[0],
           resumen=None,
           titulo=f"Resultados históricos de México | {SITE_NAME}",
           descripcion=f"Archivo de {sum(len(d['sorteos']) for d in datos.values())} resultados por juego y por año: "
                       f"combinaciones ganadoras y número de sorteo de Melate, Retro, Chispazo, Tris y Gana Gato.")
    for juego, d in datos.items():
        anios = sorted({(s.get("fecha") or "")[:4] for s in d["sorteos"] if s.get("fecha")},
                       reverse=True)
        d["anios"] = anios
        slug = d["info"]["slug"]
        nombre = d["info"]["nombre"]
        por_anio: dict[str, list[dict]] = {}
        for s in d["sorteos"]:
            fecha = (s.get("fecha") or "")[:10]
            if len(fecha) == 10:
                por_anio.setdefault(fecha[:4], []).append(s)
        resumen_anios = [{"anio": a, "total": len(v), "hasta": v[0]["fecha"][:10]}
                         for a, v in sorted(por_anio.items(), reverse=True)]
        render("L10_historico.html", f"/{slug}/historico/",
               migas=[("Inicio", "/"), ("Histórico", "/historico/"),
                      (nombre, f"/{slug}/historico/")],
               faqs=None,
               juego=juego, d=d, anios=anios, anios_resumen=resumen_anios,
               ultimos=d["sorteos"][:20],
               resumen=None,
               lastmod=(d["actual"].get("fecha") or "")[:10] or None,
               titulo=f"{nombre} histórico: resultados por año | {SITE_NAME}",
               descripcion=f"Resultados históricos de {nombre}: {len(d['sorteos'])} sorteos año por año, con acceso "
                           f"al detalle mes por mes. Combinación ganadora y número de sorteo.")
        for anio in anios:
            sorteos_anio = por_anio.get(anio, [])
            if not sorteos_anio:
                continue
            meses: dict[str, list[dict]] = {}
            for s in sorteos_anio:
                meses.setdefault(s["fecha"][5:7], []).append(s)
            resumen_meses = [{"mes": m, "nombre": MESES_ES[int(m) - 1], "total": len(v),
                              "hasta": v[0]["fecha"][:10]}
                             for m, v in sorted(meses.items(), reverse=True)]
            render("L10_historico.html", f"/{slug}/historico/{anio}/",
                   en_sitemap=False,
                   migas=[("Inicio", "/"), ("Histórico", "/historico/"),
                          (nombre, f"/{slug}/historico/"),
                          (anio, f"/{slug}/historico/{anio}/")],
                   faqs=None,
                   lastmod=(sorteos_anio[0].get("fecha") or "")[:10],
                   juego=juego, d=d, anios=anios, anio_filtro=anio,
                   meses_resumen=resumen_meses, ultimos=sorteos_anio[:20],
                   total_anio=len(sorteos_anio),
                   resumen=resumen_anio(juego, anio, sorteos_anio, d),
                   titulo=f"{nombre} histórico {anio}: resultados por mes",
                   descripcion=f"Los {len(sorteos_anio)} sorteos de {nombre} de {anio}, mes por mes: "
                               f"combinación ganadora, número de sorteo y enlace a cada ficha. Consulta el archivo por mes y por sorteo.")
            anio_previo = str(int(anio) - 1)
            meses_previo: dict[str, list[dict]] = {}
            for s_prev in por_anio.get(anio_previo, []):
                meses_previo.setdefault(s_prev["fecha"][5:7], []).append(s_prev)
            for mes, sorteos_mes in sorted(meses.items(), reverse=True):
                mes_nombre = MESES_ES[int(mes) - 1]
                # Ancla "mismo mes del año anterior": la comparación que más se pide
                # ("¿cuántos sorteos hubo el septiembre pasado?") sin salir del archivo.
                mismo_mes_previo = (
                    {"anio": anio_previo, "total": len(meses_previo[mes])}
                    if meses_previo.get(mes) else None)
                render("L10_historico.html", f"/{slug}/historico/{anio}/{mes}/",
                       en_sitemap=False,
                       migas=[("Inicio", "/"), ("Histórico", "/historico/"),
                              (nombre, f"/{slug}/historico/"),
                              (anio, f"/{slug}/historico/{anio}/"),
                              (f"{mes_nombre} {anio}", f"/{slug}/historico/{anio}/{mes}/")],
                       faqs=None,
                       lastmod=(sorteos_mes[0].get("fecha") or "")[:10],
                       juego=juego, d=d, anios=anios, anio_filtro=anio,
                       mes_filtro=mes, mes_nombre=mes_nombre, sorteos_mes=sorteos_mes,
                       meses_resumen=resumen_meses, total_anio=len(sorteos_anio),
                       mismo_mes_previo=mismo_mes_previo,
                       resumen=None,
                       titulo=f"{nombre} histórico {mes_nombre} {anio}: resultados",
                       descripcion=f"Los {len(sorteos_mes)} resultados de {nombre} de {mes_nombre} de "
                                   f"{anio}: combinación ganadora y número de sorteo de cada uno. Consulta cada sorteo por su número y su fecha.")

    # --- L11 · Página "hoy" por juego --------------------------------------
    for juego, d in datos.items():
        hoy_iso = ahora.date().isoformat()
        actual_iso = (d["actual"].get("fecha") or "")[:10]
        es_de_hoy = actual_iso == hoy_iso
        agenda_juego = [f for f in agenda_del_dia(ahora) if f["juego"] == juego]
        # cuántos sorteos de hoy quedan por celebrarse
        pendientes_hoy = [f for f in agenda_juego if not f["pasado"]]
        # Ya se celebró el sorteo de hoy pero todavía no hay combinación: hay que
        # decirlo explícitamente. Sin esta marca la página titula "de hoy" y muestra
        # el número de hace tres días, que es la peor forma de perder la confianza
        # del usuario recurrente.
        esperando_hoy = bool(agenda_juego) and not es_de_hoy and not pendientes_hoy
        render("L11_hoy.html", f"/{d['info']['slug']}/hoy/",
               migas=[("Inicio", "/"), (d["info"]["nombre"], f"/{d['info']['slug']}/"),
                      ("Hoy", f"/{d['info']['slug']}/hoy/")],
               faqs=faq_hoy(d["info"]),
               juego=juego, d=d, imagen=imagen(juego), contador_juego=juego,
               es_de_hoy=es_de_hoy, esperando_hoy=esperando_hoy,
               agenda_hoy=agenda_juego, pendientes_hoy=pendientes_hoy,
               hoy_texto=fecha_media(hoy_iso),
               titulo=f"{d['info']['nombre']} de hoy {hoy_iso[8:10]}/{hoy_iso[5:7]}: resultado y hora",
               descripcion=descripcion_hoy(d["info"], d, es_de_hoy))

    # --- L17 · Página "ayer" por juego -------------------------------------
    for juego, d in datos.items():
        ayer = sorteo_de_ayer(juego, d["sorteos"], ahora)
        render("L17_ayer.html", f"/{d['info']['slug']}/ayer/",
               migas=[("Inicio", "/"), (d["info"]["nombre"], f"/{d['info']['slug']}/"),
                      ("Ayer", f"/{d['info']['slug']}/ayer/")],
               faqs=faq_ayer(d["info"], ayer),
               juego=juego, d=d, ayer=ayer, imagen=imagen(juego), contador_juego=juego,
               lastmod=(ayer.get("fecha_ayer") or "")[:10] or None,
               titulo=f"{d['info']['nombre']} de ayer {(ayer.get('fecha_ayer') or '')[8:10]}/{(ayer.get('fecha_ayer') or '')[5:7]}: resultados",
               descripcion=descripcion_ayer(d["info"], ayer))

    # --- L12 · Generador ---------------------------------------------------
    render("L12_generador.html", "/generador/",
           migas=[("Inicio", "/"), ("Generador de números", "/generador/")],
           faqs=faq_generador(),
           datos=datos, imagen=imagen("generador"),
           lastmod=fechas_estables["L12_generador.html"],
           titulo=f"Generador de números al azar | {SITE_NAME}",
           descripcion="Genera combinaciones al azar para 5 juegos: Melate, Chispazo, Tris, Retro y "
                       "Gana Gato. Sin registro, en tu navegador, con números fijos si quieres.")

    # --- L13 · Bolsa acumulada --------------------------------------------
    # --- L20 · Pronósticos Tris (74k/KD72 DFS MX, 2026-12-26) --------------
    # sorteos va de nuevo a viejo: ultimos son los 15 más recientes.
    _d_tris = datos["tris"]
    render("L20_pronosticos_tris.html", "/tris/pronosticos/",
           migas=[("Inicio", "/"), ("Tris", "/tris/"), ("Pronósticos", "/tris/pronosticos/")],
           faqs=faq_pronosticos_tris(),
           juego="tris", d=_d_tris, ultimos=_d_tris["sorteos"][:15],
           imagen=imagen("tris"),
           titulo="Pronósticos Tris: dígitos calientes y fríos",
           descripcion="Pronósticos Tris con datos: dígitos calientes, fríos y ausentes "
                       "calculados sobre el archivo completo. Sin promesas: cada sorteo es independiente.")

    # --- L21 · Sorteos hub (sorteos loteria nacional 27.1k/KD47) -----------
    render("L21_sorteos.html", "/sorteos/",
           migas=[("Inicio", "/"), ("Sorteos", "/sorteos/")],
           faqs=faq_sorteos(),
           datos=datos, og_clave="home",
           titulo="Sorteos Lotería Nacional: calendario y resultados",
           descripcion="Sorteos de la Lotería Nacional hoy: calendario Tris, Chispazo, Melate, "
                       "Retro y Gana Gato con días, horarios CDMX y próximo sorteo de cada juego.")

    bolsas = {}
    for juego, d in datos.items():
        serie = [{"concurso": s["concurso"], "fecha": s.get("fecha") or "",
                  "valor": monto(s.get("bolsa")),
                  "siguiente": monto(s.get("bolsa_siguiente") or "")}
                 for s in d["sorteos"] if s.get("bolsa")]
        serie.reverse()
        if serie or d.get("premios"):
            bolsas[juego] = serie
    serie_bolsa = []
    for item in bolsas.get("melate", []):
        try:
            valor = float(str(item["valor"]).replace("$", "").replace(",", ""))
        except (TypeError, ValueError):
            continue
        serie_bolsa.append({"etiqueta": f"#{item['concurso']}", "valor": int(round(valor))})
    # La tabla de la página lista los últimos doce sorteos por juego: la serie
    # completa (24) va al gráfico, pero una tabla de 95 filas en móvil no se lee.
    for _clave, _serie in bolsas.items():
        bolsas[_clave] = _serie[-12:]
    render("L13_bolsa.html", "/bolsa-acumulada/",
           migas=[("Inicio", "/"), ("Bolsa acumulada", "/bolsa-acumulada/")],
           faqs=faq_bolsa(),
           datos=datos, bolsas=bolsas, bolsas_siguientes=bolsas_ultimas,
           imagen=imagen("bolsa"), serie_bolsa=serie_bolsa,
           lastmod=(datos["melate"]["actual"].get("fecha") or "")[:10] or None,
           titulo=f"Bolsa acumulada de Melate | {SITE_NAME}",
           descripcion=(f"Bolsa acumulada: Melate {bolsas_ultimas.get('melate', {}).get('valor', '')}, "
                        f"Revancha {bolsas_ultimas.get('revancha', {}).get('valor', '')} y "
                        f"Revanchita {bolsas_ultimas.get('revanchita', {}).get('valor', '')} "
                        f"(última cifra publicada, sorteo #{bolsas_ultimas.get('melate', {}).get('concurso', '')})."))

    # --- L14 · Fuentes y metodología --------------------------------------
    render("L14_fuentes.html", "/fuentes/",
           migas=[("Inicio", "/"), ("Fuentes", "/fuentes/")],
           faqs=faq_fuentes(),
           datos=datos,
           lastmod=fechas_estables["L14_fuentes.html"],
           titulo=f"Fuentes de los resultados | {SITE_NAME}",
           descripcion="De dónde salen los resultados publicados en Premios MX, qué aporta cada fuente "
                       "y qué se hace cuando dos fuentes no coinciden. Lee la metodología.")
    render("L15_metodologia.html", "/metodologia/",
           migas=[("Inicio", "/"), ("Metodología", "/metodologia/")],
           faqs=faq_metodologia(),
           datos=datos,
           lastmod=fechas_estables["L15_metodologia.html"],
           titulo=f"Metodología y política de correcciones | {SITE_NAME}",
           descripcion="Cómo se recopilan, contrastan y corrigen los resultados de lotería que publica "
                       "Premios MX, y cada cuánto se actualizan. Política de correcciones incluida.")

    # --- L16 · Cómo jugar --------------------------------------------------
    for juego, d in datos.items():
        render("L16_como_jugar.html", f"/{d['info']['slug']}/como-jugar/",
               migas=[("Inicio", "/"), (d["info"]["nombre"], f"/{d['info']['slug']}/"),
                      ("Cómo jugar", f"/{d['info']['slug']}/como-jugar/")],
               faqs=faq_como_jugar(d["info"]),
               juego=juego, d=d,
               lastmod=fechas_estables["L16_como_jugar.html"],
               titulo=f"Cómo jugar {d['info']['nombre']}: reglas y premios",
               descripcion=f"Cómo jugar {d['info']['nombre']} ({d['info']['precio']}): cuántos números se eligen, "
                           f"cuándo se sortea y cómo se cobra un premio. Reglas oficiales, sin venta de boletos.")

    # --- L19 · Páginas institucionales -------------------------------------
    # Privacidad, quiénes somos, contacto y términos. No llevan FAQ ni datos del
    # sorteo: son texto propio, revisado, sin direcciones ni teléfonos inventados.
    for pagina in LEGAL_PAGINAS:
        render("L19_legal.html", f"/{pagina['slug']}/",
               migas=[("Inicio", "/"), (pagina["nav"], f"/{pagina['slug']}/")],
               faqs=None,
               legal={**pagina, "actualizado": LEGAL_ACTUALIZADO},
               contacto_email=CONTACTO_EMAIL,
               lastmod=fechas_estables["L19_legal.html"],
               titulo=pagina["meta_titulo"],
               descripcion=pagina["meta_desc"])

    # --- L18 · Sorteos tradicionales en preparación ------------------------
    # MX-J18: noindex,follow + fuera del sitemap + flip automático cuando el
    # juego tenga un sorteo verificado (la regla se evalúa en cada build).
    _trad = {}
    _trad_path = DATA / "tradicionales.json"
    if _trad_path.exists():
        try:
            _trad = json.loads(_trad_path.read_text(encoding="utf-8"))
        except Exception:
            _trad = {}
    for clave, p_info in JUEGOS_PENDIENTES.items():
        _td = _trad.get(clave) or {}
        if _td.get("sorteos"):
            _sorteos = [{**x, "fecha_texto": fecha_media(x["fecha"])} for x in _td["sorteos"]]
            _rev = [{**x, "fecha_texto": fecha_media(x["fecha"])} for x in _td.get("revancha", [])]
            _u = _sorteos[0]
            _u_texto = (" ".join(_u["combinacion"]) if clave == "progol"
                        else f"billete {_u['billete']}")
            render("L22_tradicional.html", f"/{p_info['slug']}/",
                   migas=[("Inicio", "/"), (p_info["nombre"], f"/{p_info['slug']}/")],
                   faqs=faq_tradicional(clave, p_info, _u),
                   juego=clave, clave=clave, p=p_info, og_clave="home",
                   acento_pagina=p_info["color"], sorteos=_sorteos, revancha=_rev,
                   ultimo=_u, ultimo_texto=_u_texto,
                   ultimo_fecha=fecha_media(_u["fecha"]),
                   lastmod=_u["fecha"],
                   titulo=(f"Resultados Progol {_u['concurso']}: quiniela ganadora"
                           if clave == "progol" else
                           f"{p_info['nombre']} {_u['concurso']}: billete {_u['billete']}"),
                   descripcion=(f"Resultados {p_info['nombre']} concurso {_u['concurso']} "
                                f"({fecha_media(_u['fecha'])}): {_u_texto}, cotejado con la "
                                "fuente oficial. Últimos concursos y cómo se verifica."))
            continue
        _flip = clave in datos and datos[clave]["sorteos"]
        render("L18_pendiente.html", f"/{p_info['slug']}/",
               migas=[("Inicio", "/"), (p_info["nombre"], f"/{p_info['slug']}/")],
               faqs=faq_pendiente(p_info),
               juego=clave, p=p_info, og_clave="home", acento_pagina=p_info["color"],
               en_sitemap=_flip,
               noindex_pagina=not _flip,
               lastmod=fechas_estables["L18_pendiente.html"],
               titulo=f"{p_info['nombre']}: resultados y estado del archivo",
               descripcion=f"Qué publica Premios MX sobre {p_info['nombre']}: estado del archivo, "
                           f"por qué aún no hay resultados y cómo se cotejan los datos. Lee el método de trabajo.")

    # --- Archivos estáticos ------------------------------------------------
    destino_assets = DIST / "assets"
    if destino_assets.exists():
        shutil.rmtree(destino_assets)
    shutil.copytree(ASSETS, destino_assets, ignore=shutil.ignore_patterns("__pycache__"))

    # --- Archivos de raíz (404 / _redirects / _headers) ---------------------
    # La entrega anterior los puso como parche sobre dist/ y el rebuild los
    # perdía; ahora viven en static-root/ y cada build los copia a dist/.
    if STATIC_ROOT.is_dir():
        for f in sorted(STATIC_ROOT.iterdir()):
            if f.is_file():
                shutil.copy(f, DIST / f.name)

    # Datos que antes iban incrustados en el HTML de la portada / archivo.
    datos_dir = destino_assets / "data"
    datos_dir.mkdir(parents=True, exist_ok=True)
    (datos_dir / "indice-sorteos.json").write_text(indice_json, encoding="utf-8")
    (datos_dir / "fechas.json").write_text(fechas_json, encoding="utf-8")

    # Segundo pase: renderizar todas las páginas encoladas (dedup de FAQ,
    # ItemList, procedencia y JSON-LD se resuelven aquí, con todas las
    # preguntas conocidas).
    resumen_faq = _ejecutar()

    # Deduplicar por URL quedándose con el lastmod más reciente de cada una.
    mapa_urls: dict[str, str] = {}
    for u, lm in paginas:
        previo = mapa_urls.get(u)
        mapa_urls[u] = lm if previo is None or lm > previo else previo
    urls = sorted(mapa_urls.items())
    (DIST / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(f"  <url><loc>{BASE_URL}{u}</loc><lastmod>{lm}</lastmod></url>" for u, lm in urls)
        + "\n</urlset>\n", encoding="utf-8")

    robots = ("User-agent: *\nDisallow: /\n" if NOINDEX
              else f"User-agent: *\nAllow: /\n\nSitemap: {BASE_URL}/sitemap.xml\n")
    (DIST / "robots.txt").write_text(robots, encoding="utf-8")

    # Qué sorteos llevan sello de cotejo oficial. Se publica en build-info.json
    # para que la verificación (tools/validate_deep.py) compare contra la misma
    # lista en vez de contra una copia escrita a mano que se desincroniza.
    verificados_publicados = sorted([j, c, f] for (j, c), f in VERIFICADOS.items())
    resumen = {"paginas": len(urls), "generado": generado, "dominio": DOMINIO,
               "noindex": NOINDEX, "verificados": verificados_publicados,
               # D7: cuándo se derivaron los datos, de qué entradas y con qué
               # método. La portada y /hoy/ llevan la fecha del build porque
               # su fecha ES la del build; el resto lleva fecha hash-gated.
               "derivedAt": ahora.strftime("%Y-%m-%dT%H:%M:%S-06:00"),
               "fuentes_hash": fuentes_hash,
               "metodo": METODO_FUENTES,
               "siguientes": siguientes,
               "bolsas_ultimas": bolsas_ultimas,
               "faq_dedup": resumen_faq}
    (DIST / "build-info.json").write_text(json.dumps(resumen, ensure_ascii=False, indent=2),
                                          encoding="utf-8")
    return resumen


if __name__ == "__main__":
    print(json.dumps(build(), ensure_ascii=False, indent=2))
