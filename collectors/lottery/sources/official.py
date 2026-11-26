"""Fuente primaria: sitio oficial de Lotería Nacional / Pronósticos.

ADVERTENCIA DE ESTADO (ver docs/D1-数据源验证报告.md):
  Desde la máquina de construcción, *.gob.mx queda bloqueado en el túnel del proxy
  (CONNECT 502 en los seis hosts). Por eso este módulo NO puede validarse en local:
  está escrito contra la estructura documentada en el reporte D1 (snapshots de
  Wayback + rutas confirmadas) y debe ejecutarse desde el Worker de Cloudflare,
  GitHub Actions o un VPS con salida permitida.

Nada de este módulo inventa datos: si la fuente no responde, devuelve error y el
colector NO publica nada (ver collect.py).
"""

from __future__ import annotations

import base64
import re
import unicodedata
from datetime import date
from urllib.parse import quote

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from common.http import get  # noqa: E402

BASE = "https://www.loterianacional.gob.mx"
BASE_ALT = "https://loterianacional.gob.mx"
PRONOSTICOS = "https://www.pronosticos.gob.mx"
COMERCIAL = "https://comercializadores.pronosticos.gob.mx"

# Paneles confirmados en el snapshot 2026-10-17 del sitio oficial (ver D1 §4.1).
# El nombre real del control es `pnlResul<Juego>` y el parámetro `view` va en base64.
PANELES = {
    "melate": "pnlResulMelates",
    "revancha": "pnlResulMelates",       # comparte panel con Melate
    "revanchita": "pnlResulMelates",
    "melate_retro": "pnlResulMelateRetro",
    "gana_gato": "pnlResulGanaGato",
    "sorteo_mayor": "pnlResulMayor",
    "sorteo_superior": "pnlResulSuperior",
    "sorteo_zodiaco": "pnlResulZodiaco",
    "progol": "pnlResulProgol",
    "protouch": "pnlResulProtouch",
    # Melate/Tris/Chispazo electrónicos: el panel no apareció en el snapshot.
    # Se dejan como candidatos y el colector prueba en orden; si ninguno responde,
    # se registra en la cola de revisión manual (no se adivina).
    "tris": "pnlResulTris",
    "chispazo": "pnlResulChispazo",
}

CANDIDATOS_VIEW = {
    "tris": ["pnlResulTris", "pnlResulTrises", "pnlResulTrisElectronico"],
    "chispazo": ["pnlResulChispazo", "pnlResulChispazos"],
    "melate": ["pnlResulMelates", "pnlResulMelate"],
}

CLUSTER = {
    "melate": 1, "revancha": 1, "revanchita": 1, "melate_retro": 1,
    "tris": 1, "chispazo": 1, "gana_gato": 1, "progol": 1, "protouch": 1,
    "sorteo_mayor": 2, "sorteo_superior": 2, "sorteo_zodiaco": 2,
}


def _b64(value: str) -> str:
    return base64.b64encode(value.encode()).decode()


def url_resultados(juego: str, panel: str) -> str:
    cluster = CLUSTER.get(juego, 1)
    return f"{BASE}/Home/Resultados?view={quote(_b64(panel))}&cluster={cluster}"


def fetch_resultados(juego: str) -> tuple[str, str, bytes]:
    """Devuelve (url, html, error). Prueba los paneles candidatos en orden."""
    candidatos = CANDIDATOS_VIEW.get(juego) or [PANELES[juego]]
    ultimo_error = ""
    for panel in candidatos:
        url = url_resultados(juego, panel)
        resp = get(url, retries=2, retry_wait=10)
        if resp.ok and len(resp.body) > 2000:
            return url, resp.text, ""
        ultimo_error = f"{url} -> status={resp.status} err={resp.error or 'vacío'}"
    return "", "", ultimo_error


# ---------------------------------------------------------------------------
# PDF de premios (Mascarillas)
# ---------------------------------------------------------------------------

def variantes_pdf(fecha: date) -> list[str]:
    """Tres formatos observados históricamente + el actual con `?v=`.

    Actual (2026):  resultados YYYY-MM-DD.pdf?v=DDMMYYYYHHMMSS   (minúsculas, 1 espacio)
    Viejo (2018):   RESULTADOS YYYY-MM-DD.pdf                    (mayúsculas, 1 espacio)
    Viejo (2015):   RESULTADOS  YYYY-MM-DD.pdf                   (mayúsculas, 2 espacios)
    """
    iso = fecha.isoformat()
    base = "Documentos/juegos/Concursosysorteos/Mascarillas"
    con_v = fecha.strftime("%d%m%Y") + "000000"
    return [
        f"{PRONOSTICOS}/{base}/resultados {iso}.pdf?v={con_v}",
        f"{BASE}/{base}/resultados {iso}.pdf?v={con_v}",
        f"{PRONOSTICOS}/{base}/resultados {iso}.pdf",
        f"{PRONOSTICOS}/{base}/RESULTADOS {iso}.pdf",
        f"{PRONOSTICOS}/{base}/RESULTADOS%20%20{iso}.pdf",
    ]


def fetch_mascarilla(fecha: date) -> tuple[str, bytes, str]:
    """Prueba variantes hasta encontrar el PDF real. Devuelve (url, bytes, error)."""
    for url in variantes_pdf(fecha):
        resp = get(url, retries=1)
        if resp.ok and resp.body[:4] == b"%PDF":
            return url, resp.body, ""
    return "", b"", f"ninguna variante respondió para {fecha.isoformat()}"


# ---------------------------------------------------------------------------
# Parseo del HTML de resultados
# ---------------------------------------------------------------------------

def _norm(texto: str) -> str:
    texto = unicodedata.normalize("NFD", texto)
    return "".join(c for c in texto if unicodedata.category(c) != "Mn").lower()


def parse_resultados(html: str, juego: str) -> dict:
    """Extrae concurso, fecha, números y bolsa del HTML oficial.

    Estructura esperada (ASP.NET MVC, paneles `pnlResul*`):
      - número de sorteo en un span con el texto "Sorteo" o "Concurso"
      - fecha en formato dd/mm/yyyy
      - bolas en elementos con clase que contenga "bola" o "numero"
    Al no poder ejecutarse contra el sitio real desde esta máquina, el parser es
    tolerante y devuelve `parsed=False` cuando no encuentra lo mínimo; el colector
    lo manda a revisión manual en ese caso.
    """
    out = {"juego": juego, "parsed": False, "concurso": "", "fecha": "", "numeros": [],
           "adicional": None, "bolsa": "", "fuente": "oficial"}

    m = re.search(r"(?:Sorteo|Concurso)\s*(?:No\.?|Nº|#)?\s*(\d{3,6})", html, re.I)
    if m:
        out["concurso"] = m.group(1)

    m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", html)
    if m:
        out["fecha"] = f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}"

    bolas = re.findall(r'class="[^"]*(?:bola|numero|ball)[^"]*"[^>]*>\s*(\d{1,2})\s*<', html, re.I)
    if bolas:
        nums = [int(b) for b in bolas]
        # Gana Gato publica 8 posiciones (tablero 3x3) y no tiene adicional (P1-9).
        if juego == "gana_gato":
            out["numeros"] = nums[:8]
        else:
            out["numeros"] = nums[:6] if juego != "tris" else nums[:5]
            if len(nums) > len(out["numeros"]):
                out["adicional"] = nums[len(out["numeros"])]

    m = re.search(r"\$[\d,\.]{7,}", html)
    if m:
        out["bolsa"] = m.group(0)

    out["parsed"] = bool(out["concurso"] and out["numeros"])
    return out
