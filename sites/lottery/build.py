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

import json
import os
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

# Editor del sitio (C5). Un solo autor para todo el sitio; el nombre no se
# reutiliza en ningún otro sitio del grupo. Presentación por rol, sin
# credenciales inventadas: lo que hace es mantener los resultados.
AUTOR_NOMBRE = "Alejandro Mendoza"
AUTOR_SLUG = "alejandro-mendoza"
AUTOR_CARGO = "Editor de Premios MX"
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
        "precio_nota": "Paquete completo: Melate $15 + Revancha $10 + Revanchita $5, con la misma combinación.",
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


def analisis_fecha(fecha: str, deldia: dict, datos: dict, c1: dict) -> list[str]:
    """Lectura del día: un juicio por fecha, calculado con los sorteos del día,
    la ventana de 30 sorteos previos de cada juego y el sorteo de hace un año."""
    parrafos: list[str] = []
    total_dia = sum(len(v) for v in deldia.values())
    partes = [f"{len(v)} de {datos[j]['info']['nombre']}" for j, v in deldia.items()]

    # --- apertura: lo más notable del día ----------------------------------
    repetida = None
    for juego, lista in deldia.items():
        for s in lista:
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


def miles(valor: str) -> str:
    return valor


def titulo_sorteo(nombre: str, iso: str) -> str:
    """Título de una página de sorteo, siempre ≤ 60 caracteres.

    Mantiene las tres piezas que sí se buscan: nombre del juego, fecha larga en
    español ("22 de noviembre de 2026") y la palabra "resultado". El sufijo
    " y premios" se quitó en 2026-11-26 (P2-10): los 9.548 títulos que lo
    llevaban rompían la uniformidad con Melate Retro (que ya era solo
    ": resultado") y alargaban el título sin aportar búsquedas.
    """
    return f"{nombre} del {fecha_media(iso)}: resultado"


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
                  actualizado: str, extra: list[dict] | None = None) -> str:
    """WebPage + BreadcrumbList (+ FAQPage cuando la página muestra preguntas).

    `extra` añade nodos al grafo (por ejemplo, la ficha Person del autor).
    """
    grafo = [
        {
            "@type": "WebPage",
            "@id": f"{canonical}#webpage",
            "url": canonical,
            "name": titulo,
            "description": descripcion,
            "inLanguage": "es-MX",
            "dateModified": actualizado,
            "isPartOf": {"@type": "WebSite", "name": SITE_NAME, "url": f"{BASE_URL}/"},
            "publisher": {"@type": "Organization", "name": SITE_NAME, "url": f"{BASE_URL}/"},
        },
        {
            "@type": "BreadcrumbList",
            "itemListElement": [
                {"@type": "ListItem", "position": i, "name": nombre,
                 "item": f"{BASE_URL}{ruta}"}
                for i, (nombre, ruta) in enumerate(migas, 1)
            ],
        },
    ]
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
         "r": "Los sorteos se celebran por la noche y la página se actualiza en cuanto la combinación "
              "ganadora queda confirmada por la fuente oficial. Cada página de sorteo muestra la hora "
              "de actualización."},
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
        {"p": "¿Cuánto tiempo tengo para cobrar un premio?",
         "r": "Sesenta días naturales a partir del día siguiente al sorteo. Los detalles por monto y por "
              "punto de pago están en la guía Cómo cobrar un premio."},
        {"p": "¿Los resultados de esta página son oficiales?",
         "r": "No. Este es un sitio informativo independiente que publica los resultados con fines de "
              "consulta. La validación oficial se hace en un punto de venta autorizado."},
    ]


def faq_juego(info: dict, d: dict) -> list[dict]:
    return [
        {"p": f"¿Cuándo se juega {info['nombre']}?",
         "r": f"{info['dias']}, a las {info['hora']}."},
        {"p": "¿Dónde consulto el resultado oficial?",
         "r": "Esta página publica la combinación ganadora en cuanto se confirma, con la hora de "
              "actualización a la vista. También puedes verificar tu boleto en cualquier punto de venta "
              "autorizado."},
        {"p": "¿Qué pasa si la página muestra un resultado distinto al oficial?",
         "r": "Prevalece siempre el resultado oficial y el boleto físico. Cuando dos fuentes no coinciden, "
              "no publicamos el dato: el sorteo queda marcado para revisión hasta confirmarlo."},
        {"p": "¿Puedo comprar boletos en este sitio?",
         "r": "No. Este es un sitio informativo: no vendemos boletos ni aceptamos apuestas."},
    ]


def faq_sorteo(d: dict, s: dict) -> list[dict]:
    combinacion = ", ".join(str(n) for n in s["numeros"])
    if s.get("adicional"):
        combinacion += f", con {s['adicional']} como número adicional"
    return [
        {"p": f"¿Cuál fue la combinación ganadora del sorteo {s['concurso']}?",
         "r": f"{combinacion} ({d['info']['nombre']}, {fecha_media(s.get('fecha', ''))})."},
        {"p": "¿Hasta cuándo puedo cobrar un premio de este sorteo?",
         "r": "Sesenta días naturales contados desde el día siguiente al sorteo. Pasado ese plazo el premio "
              "prescribe. Consulta la guía Cómo cobrar un premio."},
    ]


def faq_estadisticas(info: dict) -> list[dict]:
    return [
        {"p": "¿Con estos datos puedo aumentar mi probabilidad de ganar?",
         "r": "No. Las estadísticas describen lo que ya pasó. Cada combinación tiene la misma probabilidad "
              "en cada sorteo, independientemente de lo anterior."},
        {"p": "¿Por qué dos números salen más que otros?",
         "r": "Por azar y por el tamaño de la muestra. Con cientos de sorteos aparecen diferencias normales "
              "entre números; no indican preferencia del sorteo."},
        {"p": "¿Cada cuánto se actualizan estas estadísticas?",
         "r": "Después de cada sorteo, cuando la combinación ganadora queda confirmada. La fecha de corte "
              "aparece al inicio de la página."},
    ]


def faq_numero(n: int, info: dict) -> list[dict]:
    return [
        {"p": f"¿El número {n} va a salir pronto?",
         "r": "No se puede saber. Los sorteos no tienen memoria: la probabilidad del número es la misma en "
              "cada sorteo, aunque lleve muchos sin aparecer."},
        {"p": "¿Qué significa la ausencia que se muestra arriba?",
         "r": "Es el número de sorteos consecutivos, contados desde el más reciente hacia atrás, en los que "
              "el número no apareció."},
        {"p": f"¿Cómo se calcula la posición del número {n}?",
         "r": "Se ordenan todos los números del juego por número de apariciones, de mayor a menor. La "
              "posición indica el lugar que ocupa en ese ranking."},
    ]


def faq_como_cobrar() -> list[dict]:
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
        {"p": f"¿Cuándo se juega {info['nombre']}?",
         "r": f"{info['dias']}, a las {info['hora']}."},
        {"p": f"¿Este sitio vende boletos de {info['nombre']}?",
         "r": "No. Este sitio solo publica resultados y estadísticas: no vende boletos ni acepta apuestas."},
    ]


def faq_metodologia() -> list[dict]:
    return [
        {"p": "¿De dónde salen los números que se publican?",
         "r": "De los resultados publicados por el organismo y de un segundo origen independiente que se "
              "usa para contrastar. Cuando los dos coinciden se publica; cuando no, el sorteo no se publica "
              "hasta aclararlo."},
        {"p": "¿Cada cuánto se actualiza el sitio?",
         "r": "Después de cada sorteo confirmado. La hora de generación aparece en el pie de todas las "
              "páginas y en cada página de resultado."},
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


def faq_autor() -> list[dict]:
    return [
        {"p": "¿Quién publica los resultados de Premios MX?",
         "r": "Alejandro Mendoza, editor del sitio. Recopila los resultados después de cada sorteo, los "
              "contrasta con un segundo origen y los publica solo cuando coinciden."},
        {"p": "¿Puedo pedirle un pronóstico o un número recomendado?",
         "r": "No. El sitio no publica pronósticos ni números recomendados: cada sorteo es independiente y "
              "todas las combinaciones tienen la misma probabilidad."},
        {"p": "¿Cómo reporto un error en un resultado?",
         "r": "Escribe por correo indicando el juego, el número de sorteo y el enlace de la página. Se revisa "
              "contra la fuente y, si hay un error, se corrige y se deja constancia en la metodología."},
    ]


def faq_generador() -> list[dict]:
    return [
        {"p": "¿Estos números aumentan mi probabilidad de ganar?",
         "r": "No. La generación es aleatoria: cada combinación tiene exactamente la misma probabilidad que "
              "cualquier otra, la hayas elegido tú o la haya generado el sitio."},
        {"p": "¿Se guardan los números que genero?",
         "r": "No. Todo se ejecuta en tu navegador; no se envía nada a ningún servidor."},
    ]


def faq_bolsa() -> list[dict]:
    return [
        {"p": "¿Qué es la bolsa acumulada?",
         "r": "Es el monto que se ofrece al primer premio en el siguiente sorteo. Crece cuando la categoría "
              "principal queda sin ganadores y vuelve a su base cuando alguien acierta."},
        {"p": "¿La bolsa que se muestra es la del próximo sorteo?",
         "r": "En la portada, sí: es la cifra que la fuente publica para el sorteo siguiente, con su número. En "
              "cada ficha de sorteo se muestra la bolsa que se jugaba en ese sorteo, que es la cifra que la "
              "fuente publicó junto al sorteo anterior. Cuando la fuente no publica una cifra, no se estima."},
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

    paginas = []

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

    def render(plantilla: str, salida: str, migas: list[tuple[str, str]],
               faqs: list[dict] | None = None, en_sitemap: bool = True,
               lastmod: str | None = None, **extra):
        ruta = "/" + salida.strip("/") + "/" if salida.strip("/") else "/"
        canonical = f"{BASE_URL}{ruta}"
        og = og_imagen(extra.get("og_clave") or extra.get("juego") or "home")
        html = env.get_template(plantilla).render(
            **ctx_base, ruta=ruta, canonical=canonical, migas=migas, faqs=faqs,
            jsonld=jsonld_pagina(extra["titulo"], extra["descripcion"], canonical,
                                 migas, faqs, actualizado_iso,
                                 extra.get("jsonld_extra")),
            og=og, resultado_fecha=_resultado_fecha(extra), **extra)
        destino = DIST / salida.strip("/") / "index.html" if salida.strip("/") else DIST / "index.html"
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(html, encoding="utf-8")
        # Siempre con barra inicial y final: el sitemap queda normalizado.
        # Las páginas marcadas en_sitemap=False siguen siendo accesibles por enlace
        # interno, pero no se envían a los buscadores (contenido en preparación).
        # lastmod: fecha real de los datos de la página (no la del build). Si no se
        # indica, se usa la del build. Sin esto, Google recibe 14.000 URLs sin
        # ninguna señal de frescura y rastrea el archivo histórico con la misma
        # prioridad que las páginas de hoy.
        if en_sitemap:
            paginas.append((ruta, lastmod or actualizado_iso))

    fechas = sorted({s.get("fecha") for d in datos.values() for s in d["sorteos"] if s.get("fecha")},
                    reverse=True)
    fechas_json = json.dumps(fechas, separators=(",", ":"))

    # Última bolsa publicada por juego (P1-6: tarjeta de la portada). Se toma
    # del mismo campo `bolsa` del historial que alimenta /bolsa-acumulada/:
    # nunca se escribe un monto a mano. Si un juego no tiene cifra, no se
    # muestra monto (la plantilla pone el aviso de "sin cifra publicada").
    # La cifra que la fuente publica junto a un sorteo es la que pasa al
    # SIGUIENTE. Antes se etiquetaba con el número del sorteo ya celebrado
    # (#4295 con la bolsa del 4296): ahora se usa el concurso de destino cuando
    # la fuente lo dice y, si no, el siguiente.
    bolsas_ultimas = {}
    for _juego in ("melate", "revancha", "revanchita", "melate_retro"):
        for _s in datos[_juego]["sorteos"]:
            _valor = (_s.get("bolsa_siguiente") or "").strip()
            if not _valor:
                continue
            _destino = str(_s.get("bolsa_siguiente_concurso") or "").strip()
            bolsas_ultimas[_juego] = {
                "valor": monto(_valor),
                "concurso": _destino or str(int(_s["concurso"]) + 1),
                "fecha": _s.get("fecha") or "",
                "origen": _s["concurso"],
            }
            break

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
           bolsas_ultimas=bolsas_ultimas,
           fechas_recientes=fechas[:30],
           titulo=f"Resultados de lotería de hoy en México | {SITE_NAME}",
           descripcion="Resultados de Melate, Chispazo, Tris, Melate Retro y Gana Gato actualizados cada sorteo, con premios por categoría, frecuencia y comprobador de boleto.")

    # --- L2 · Hub por juego -------------------------------------------------
    for juego, d in datos.items():
        render("L2_juego.html", d["info"]["slug"],
               migas=[("Inicio", "/"), (d["info"]["nombre"], f"/{d['info']['slug']}/")],
               faqs=faq_juego(d["info"], d),
               juego=juego, d=d, imagen=imagen(juego), contador_juego=juego,
               rango_bolsa=rango_bolsas(d),
               bolsa_siguiente=bolsas_ultimas.get(juego),
               lastmod=(d["actual"].get("fecha") or "")[:10] or None,
               titulo=f"{d['info']['nombre']}: resultados y premios | {SITE_NAME}",
               descripcion=f"Resultados de {d['info']['nombre']}, tabla de premios por acierto, "
                           f"frecuencia histórica y comprobador de boleto. Consulta el último sorteo y la bolsa en juego.")

    # --- L3 · Página de sorteo + L5 · premios -------------------------------
    for juego, d in datos.items():
        if not d["sorteos"]:
            continue
        slug = d["info"]["slug"]
        for i, s in enumerate(d["sorteos"]):
            clave = (juego, str(s["concurso"]))
            verificado = clave in VERIFICADOS
            migas = [("Inicio", "/"), (d["info"]["nombre"], f"/{slug}/"),
                     (f"Sorteo {s['concurso']}", f"/{slug}/{s['concurso']}/")]
            render("L3_sorteo.html", f"/{slug}/{s['concurso']}/",
                   migas=migas, faqs=faq_sorteo(d, s),
                   juego=juego, d=d, s=s, contador_juego=juego,
                   imagen=imagen(juego), imagen_compacta=True,
                   ficha=ficha_sorteo(d, s),
                   contexto=contexto_sorteo(d, s),
                   previo=d["sorteos"][i + 1] if i + 1 < len(d["sorteos"]) else None,
                   siguiente_sorteo=d["sorteos"][i - 1] if i > 0 else None,
                   es_actual=(s["concurso"] == d["actual"]["concurso"]),
                   verificado=verificado,
                   verificado_fecha=VERIFICADOS.get(clave, ""),
                   lastmod=(s.get("fecha") or "")[:10] or None,
                   # El título lleva la fecha en formato largo y la palabra "resultado"
                   # porque es lo que se teclea en México ("melate resultado 22 de
                   # noviembre"). El número de concurso solo no lo busca nadie fuera
                   # del propio boleto; se queda en la descripción y en el H1.
                   titulo=titulo_sorteo(d['info']['nombre'], s.get('fecha', '')),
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
                       titulo=f"Premios de {d['info']['nombre']}: cuánto paga cada acierto",
                       descripcion=(f"Cuánto paga cada categoría de {d['info']['nombre']}: "
                                   f"promedio por ganador, rango histórico y probabilidad "
                                   f"de acertar en cada nivel. Datos de los últimos cien sorteos.")
                                   if d["premios"] else
                                   f"Montos y ganadores por categoría del sorteo {s['concurso']} de "
                                   f"{d['info']['nombre']}, según la fuente de contraste. "
                                   f"El premio individual es lo que cobró cada ganador.")

    # --- L4 · Archivo por fecha --------------------------------------------
    for fecha in fechas:
        deldia = {j: [s for s in d["sorteos"] if s.get("fecha") == fecha] for j, d in datos.items()}
        deldia = {j: v for j, v in deldia.items() if v}
        render("L4_fecha.html", f"/fecha/{fecha}/",
               migas=[("Inicio", "/"), (f"Resultados del {fecha_media(fecha)}", f"/fecha/{fecha}/")],
               faqs=None,
               fecha=fecha, deldia=deldia, lastmod=fecha,
               lectura=None if fecha in E8_FECHAS_SIN_C1 else analisis_fecha(fecha, deldia, datos, c1),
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
               titulo=f"Estadísticas de {d['info']['nombre']}: frecuencia",
               descripcion=f"Frecuencia histórica, números ausentes y combinaciones repetidas de "
                           f"{d['info']['nombre']}. Datos descriptivos, no predicciones. Consulta gráficos y tablas por número.")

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
           titulo=f"Comprobar boleto de lotería en México | {SITE_NAME}",
           descripcion="Compara tu boleto con la combinación ganadora de Melate, Chispazo, Tris, "
                       "Retro y Gana Gato. Resultado inmediato y gratuito, sin registro ni costo.")
    for juego in JUEGOS_ESTADISTICA:
        d = datos[juego]
        render("L8_comprobar.html", f"/comprobar/{d['info']['slug']}/",
               migas=[("Inicio", "/"), ("Comprobar boleto", "/comprobar/"),
                      (d["info"]["nombre"], f"/comprobar/{d['info']['slug']}/")],
               faqs=None,
               datos=datos, ver_30=ver_30, sorteos_json=sorteos_json, juego_fijo=juego,
               titulo=f"Comprobar boleto de {d['info']['nombre']}",
               descripcion=f"Verifica tu boleto de {d['info']['nombre']} contra los últimos 30 "
                           f"sorteos y descubre cuántos aciertos tienes. Resultado inmediato, sin registro, gratis y al momento.")

    # --- L9 · Cómo cobrar --------------------------------------------------
    render("L9_como_cobrar.html", "/como-cobrar/",
           migas=[("Inicio", "/"), ("Cómo cobrar", "/como-cobrar/")],
           faqs=faq_como_cobrar(),
           datos=datos, imagen=imagen("como-cobrar"),
           titulo=f"Cómo cobrar un premio de lotería en México | {SITE_NAME}",
           descripcion="Plazo de 60 días, dónde cobrar según el monto, qué documentos llevar y "
                       "cómo se pagan los premios de Pronósticos y Lotería Nacional. Guía completa.")
    for juego in JUEGOS_ESTADISTICA:
        d = datos[juego]
        render("L9_como_cobrar.html", f"/como-cobrar/{d['info']['slug']}/",
               migas=[("Inicio", "/"), ("Cómo cobrar", "/como-cobrar/"),
                      (d["info"]["nombre"], f"/como-cobrar/{d['info']['slug']}/")],
               faqs=faq_como_cobrar(),
               datos=datos, juego_fijo=juego,
               titulo=f"Cómo cobrar un premio de {d['info']['nombre']}",
               descripcion=f"Requisitos, plazo y puntos de pago para cobrar un premio de "
                           f"{d['info']['nombre']} en México. Lleva el boleto original y una identificación oficial vigente a la mano.")

    # --- L10 · Histórico ---------------------------------------------------
    anios_por_juego = {
        j: sorted({(x.get("fecha") or "")[:4] for x in dd["sorteos"] if x.get("fecha")}, reverse=True)
        for j, dd in datos.items()
    }
    render("L10_historico.html", "/historico/",
           migas=[("Inicio", "/"), ("Histórico", "/historico/")],
           faqs=None,
           datos=datos, anios_por_juego=anios_por_juego, imagen=imagen("historico"),
           fechas_json=fechas_json,
           fechas_recientes=fechas[:30],
           resumen=None,
           titulo=f"Histórico completo de sorteos en México | {SITE_NAME}",
           descripcion="Archivo de resultados por juego y por año: combinaciones ganadoras y número "
                       "de sorteo de Melate, Retro, Chispazo, Tris y Gana Gato. Consulta por fecha.")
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
               titulo=f"Histórico de {nombre} por año",
               descripcion=f"Archivo completo de {nombre} año por año: cuántos sorteos hay en cada "
                           f"uno y acceso al detalle mes por mes. Combinación ganadora y número de sorteo.")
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
                   migas=[("Inicio", "/"), ("Histórico", "/historico/"),
                          (nombre, f"/{slug}/historico/"),
                          (anio, f"/{slug}/historico/{anio}/")],
                   faqs=None,
                   lastmod=(sorteos_anio[0].get("fecha") or "")[:10],
                   juego=juego, d=d, anios=anios, anio_filtro=anio,
                   meses_resumen=resumen_meses, ultimos=sorteos_anio[:20],
                   total_anio=len(sorteos_anio),
                   resumen=resumen_anio(juego, anio, sorteos_anio, d),
                   titulo=f"{nombre} {anio}: resultados por mes",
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
                       titulo=f"{nombre} {mes_nombre} {anio}: resultados del mes",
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
               titulo=f"{d['info']['nombre']} de hoy: resultado y próxima hora",
               descripcion=f"Resultado de {d['info']['nombre']} de hoy, cuenta regresiva para el "
                           f"próximo sorteo y el resultado del día anterior. Actualizado en cuanto se confirma el sorteo.")

    # --- L17 · Página "ayer" por juego -------------------------------------
    for juego, d in datos.items():
        ayer = sorteo_de_ayer(juego, d["sorteos"], ahora)
        render("L17_ayer.html", f"/{d['info']['slug']}/ayer/",
               migas=[("Inicio", "/"), (d["info"]["nombre"], f"/{d['info']['slug']}/"),
                      ("Ayer", f"/{d['info']['slug']}/ayer/")],
               faqs=faq_ayer(d["info"], ayer),
               juego=juego, d=d, ayer=ayer, imagen=imagen(juego), contador_juego=juego,
               titulo=f"{d['info']['nombre']} de ayer: resultados del sorteo",
               descripcion=f"Resultados de {d['info']['nombre']} del día anterior, con la combinación "
                           f"ganadora y la fecha exacta del sorteo. Consulta también el resultado de hoy y su horario.")

    # --- L12 · Generador ---------------------------------------------------
    render("L12_generador.html", "/generador/",
           migas=[("Inicio", "/"), ("Generador de números", "/generador/")],
           faqs=faq_generador(),
           datos=datos, imagen=imagen("generador"),
           titulo=f"Generador de números al azar | {SITE_NAME}",
           descripcion="Genera combinaciones al azar para Melate, Chispazo, Tris, Retro y Gana Gato. "
                       "Sin registro, en tu navegador. Con números fijos si quieres conservar algunos.")

    # --- L13 · Bolsa acumulada --------------------------------------------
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
           titulo=f"Bolsa acumulada de Melate | {SITE_NAME}",
           descripcion="Cuánto ofrece el primer premio de Melate, Revancha y Revanchita, con la fecha "
                       "de la última cifra publicada por la fuente. Serie histórica y próximo sorteo.")

    # --- L14 · Fuentes y metodología --------------------------------------
    render("L14_fuentes.html", "/fuentes/",
           migas=[("Inicio", "/"), ("Fuentes", "/fuentes/")],
           faqs=faq_fuentes(),
           datos=datos,
           titulo=f"Fuentes de los resultados | {SITE_NAME}",
           descripcion="De dónde salen los resultados publicados en Premios MX, qué aporta cada fuente "
                       "y qué se hace cuando dos fuentes no coinciden. Lee la metodología.")
    render("L15_metodologia.html", "/metodologia/",
           migas=[("Inicio", "/"), ("Metodología", "/metodologia/")],
           faqs=faq_metodologia(),
           datos=datos,
           titulo=f"Metodología y política de correcciones | {SITE_NAME}",
           descripcion="Cómo se recopilan, contrastan y corrigen los resultados de lotería que publica "
                       "Premios MX, y cada cuánto se actualizan. Política de correcciones incluida.")

    # --- L20 · Autor ---------------------------------------------------------
    # Página del editor (C5): presentación por rol, sin credenciales inventadas.
    # La metodología y las fuentes ya existían; lo que faltaba era la autoría.
    render("L20_autor.html", f"/autor/{AUTOR_SLUG}/",
           migas=[("Inicio", "/"), ("Sobre nosotros", "/sobre-nosotros/"),
                  (AUTOR_NOMBRE, f"/autor/{AUTOR_SLUG}/")],
           faqs=faq_autor(),
           datos=datos,
           jsonld_extra=[{
               "@type": "Person",
               "@id": f"{BASE_URL}/autor/{AUTOR_SLUG}/#autor",
               "url": f"{BASE_URL}/autor/{AUTOR_SLUG}/",
               "name": AUTOR_NOMBRE,
               "jobTitle": AUTOR_CARGO,
               "description": "Editor de Premios MX: recopila los resultados de lotería de México, "
                              "los contrasta con un segundo origen antes de publicarlos y mantiene "
                              "el archivo histórico desde 2010.",
           }],
           titulo=f"{AUTOR_NOMBRE} · {AUTOR_CARGO} | {SITE_NAME}",
           descripcion=f"Quién mantiene los resultados de {SITE_NAME}: qué hace {AUTOR_NOMBRE}, "
                       "qué no hace y cómo se corrige un error en un resultado publicado.")

    # --- L16 · Cómo jugar --------------------------------------------------
    for juego, d in datos.items():
        render("L16_como_jugar.html", f"/{d['info']['slug']}/como-jugar/",
               migas=[("Inicio", "/"), (d["info"]["nombre"], f"/{d['info']['slug']}/"),
                      ("Cómo jugar", f"/{d['info']['slug']}/como-jugar/")],
               faqs=faq_como_jugar(d["info"]),
               juego=juego, d=d,
               titulo=f"Cómo jugar {d['info']['nombre']}: reglas y premios",
               descripcion=f"Cuántos números se eligen en {d['info']['nombre']}, cuándo se sortea, "
                           f"cuántas categorías hay y cómo se cobra un premio. Reglas oficiales, sin venta de boletos.")

    # --- L19 · Páginas institucionales -------------------------------------
    # Privacidad, quiénes somos, contacto y términos. No llevan FAQ ni datos del
    # sorteo: son texto propio, revisado, sin direcciones ni teléfonos inventados.
    for pagina in LEGAL_PAGINAS:
        render("L19_legal.html", f"/{pagina['slug']}/",
               migas=[("Inicio", "/"), (pagina["nav"], f"/{pagina['slug']}/")],
               faqs=None,
               legal={**pagina, "actualizado": LEGAL_ACTUALIZADO},
               contacto_email=CONTACTO_EMAIL,
               lastmod=ahora.strftime("%Y-%m-%d"),
               titulo=pagina["meta_titulo"],
               descripcion=pagina["meta_desc"])

    # --- L18 · Sorteos tradicionales en preparación ------------------------
    for clave, p_info in JUEGOS_PENDIENTES.items():
        render("L18_pendiente.html", f"/{p_info['slug']}/",
               migas=[("Inicio", "/"), (p_info["nombre"], f"/{p_info['slug']}/")],
               faqs=faq_pendiente(p_info),
               juego=clave, p=p_info, og_clave="home", acento_pagina=p_info["color"],
               en_sitemap=False,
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
               "noindex": NOINDEX, "verificados": verificados_publicados}
    (DIST / "build-info.json").write_text(json.dumps(resumen, ensure_ascii=False, indent=2),
                                          encoding="utf-8")
    return resumen


if __name__ == "__main__":
    print(json.dumps(build(), ensure_ascii=False, indent=2))
