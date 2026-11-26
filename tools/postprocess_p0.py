#!/usr/bin/env python3
"""Aplica los arreglos P0 sobre dist/lottery ya generado, sin volver a correr el build.

Solo manipula texto HTML/XML y archivos JSON de datos. No importa ni ejecuta
nada del proyecto.

Arreglos que aplica:
  1. sitemap.xml con <lastmod> real por URL (antes no tenía lastmod).
  2. Título, og:title y H1 de las páginas de sorteo con la fecha larga.
  3. Página de premios sin el número de concurso en título/H1 (los montos son
     de referencia, no de esa fecha).
  4. data-resultado en <body> para que el contador sepa si el resultado ya está
     impreso en la página.
  5. Aviso de estado en las páginas /<juego>/hoy/ cuando el resultado del día
     todavía no existe.
  6. Correcciones de texto sobre afirmaciones de doble fuente.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
DIST = RAIZ / "dist" / "lottery"
DATA = RAIZ / "data" / "lottery" / "historial"

MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
         "agosto", "septiembre", "octubre", "noviembre", "diciembre"]

ZONA_MX = timezone(timedelta(hours=-6))

# slug de URL -> (archivo de historial, nombre visible, horario de hoy)
JUEGOS = {
    "melate":       ("melate",       "Melate",       "21:00"),
    "revancha":     ("revancha",     "Revancha",     "21:00"),
    "revanchita":   ("revanchita",   "Revanchita",   "21:00"),
    "melate-retro": ("melate_retro", "Melate Retro", "21:00"),
    "chispazo":     ("chispazo",     "Chispazo",     "15:00 y 21:00"),
    "tris":         ("tris",         "Tris",         "13:00, 15:00, 17:00, 19:00 y 21:00"),
    "gana-gato":    ("gana_gato",    "Gana Gato",    "21:00"),
}


def fecha_media(iso: str) -> str:
    try:
        anio, mes, dia = iso[:10].split("-")
    except (ValueError, AttributeError):
        return ""
    return f"{int(dia)} de {MESES[int(mes) - 1]} de {anio}"


def cargar() -> dict[str, dict]:
    """slug -> {'por_concurso': {concurso: fecha}, 'ultimo': (concurso, fecha)}"""
    salida = {}
    for slug, (archivo, _nombre, _hora) in JUEGOS.items():
        datos = json.loads((DATA / f"{archivo}.json").read_text(encoding="utf-8"))
        por_concurso = {}
        for s in datos:
            f = (s.get("fecha") or "")[:10]
            if f and str(s.get("concurso", "")).isdigit():
                por_concurso[str(s["concurso"])] = f
        ultimo = max(por_concurso.items(), key=lambda kv: (kv[1], int(kv[0])), default=("", ""))
        salida[slug] = {"por_concurso": por_concurso, "ultimo": ultimo}
    return salida


PATRON_SORTEO = re.compile(r"^/([a-z-]+)/(\d+)/$")
PATRON_PREMIOS = re.compile(r"^/([a-z-]+)/(\d+)/premios/$")
PATRON_ANIO = re.compile(r"^/([a-z-]+)/historico/(\d{4})/$")


def lastmod_de(ruta: str, hist: dict, generado_iso: str) -> str:
    m = PATRON_SORTEO.match(ruta) or PATRON_PREMIOS.match(ruta)
    if m and m.group(1) in hist:
        f = hist[m.group(1)]["por_concurso"].get(m.group(2))
        if f:
            return f
    m = PATRON_ANIO.match(ruta)
    if m and m.group(1) in hist:
        anio = m.group(2)
        fechas = [f for f in hist[m.group(1)]["por_concurso"].values() if f.startswith(anio)]
        if fechas:
            return max(fechas)
    mf = re.match(r"^/fecha/(\d{4}-\d{2}-\d{2})/$", ruta)
    if mf:
        return mf.group(1)

    # Hub y páginas de servicio: fecha del último resultado del juego.
    m = re.match(r"^/([a-z-]+)/", ruta)
    if m and m.group(1) in hist:
        ultimo = hist[m.group(1)]["ultimo"][1]
        if ultimo:
            return ultimo
    return generado_iso


def rehacer_sitemap(hist: dict, generado_iso: str) -> int:
    ruta_xml = DIST / "sitemap.xml"
    xml = ruta_xml.read_text(encoding="utf-8")
    urls = re.findall(r"<loc>https://[^/]+([^<]*)</loc>", xml)
    lineas = []
    for u in urls:
        lineas.append(f"  <url><loc>{{BASE}}{u}</loc><lastmod>{lastmod_de(u, hist, generado_iso)}</lastmod></url>")
    base = re.search(r"<loc>(https://[^/]+)", xml)
    base_url = base.group(1) if base else "https://premiosmx.com"
    nuevo = ('<?xml version="1.0" encoding="UTF-8"?>\n'
             '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
             + "\n".join(l.replace("{BASE}", base_url) for l in lineas)
             + "\n</urlset>\n")
    ruta_xml.write_text(nuevo, encoding="utf-8")
    return len(urls)


def arreglar_sorteos(hist: dict) -> tuple[int, int]:
    """Título, og:title y H1 de las páginas de sorteo con fecha larga."""
    n_sorteo = n_premios = 0
    for slug, (archivo, nombre, _hora) in JUEGOS.items():
        carpeta = DIST / slug
        if not carpeta.is_dir():
            continue
        h = hist[slug]
        for sub in carpeta.iterdir():
            if not sub.is_dir() or not sub.name.isdigit():
                continue
            concurso = sub.name
            fecha = h["por_concurso"].get(concurso)
            if not fecha:
                continue
            fm = fecha_media(fecha)
            if not fm:
                continue

            # Página del sorteo
            f = sub / "index.html"
            if f.is_file():
                t = f.read_text(encoding="utf-8")
                viejo_t = f"{nombre} {concurso}: premios y números"
                nuevo_t = f"{nombre} del {fm}: resultado y premios"
                viejo_h1 = f"{nombre} {concurso}: números ganadores y premios"
                nuevo_h1 = f"{nombre} del {fm}: números ganadores (sorteo {concurso})"
                nuevo = t.replace(f"<title>{viejo_t}</title>", f"<title>{nuevo_t}</title>")
                nuevo = nuevo.replace(f'content="{viejo_t}"', f'content="{nuevo_t}"')
                nuevo = nuevo.replace(f">{viejo_h1}</h1>", f">{nuevo_h1}</h1>")
                nuevo = marcar_body(nuevo, fecha)
                if nuevo != t:
                    f.write_text(nuevo, encoding="utf-8")
                    n_sorteo += 1

            # Página de premios: sin número de concurso
            g = sub / "premios" / "index.html"
            if g.is_file():
                t = g.read_text(encoding="utf-8")
                viejo_t = f"Premios de {nombre} {concurso} por acierto"
                nuevo_t = f"Premios de {nombre}: cuánto paga cada acierto"
                viejo_h1 = f"Premios de {nombre} {concurso} por acierto"
                nuevo_h1 = f"Premios de {nombre}: cuánto paga cada acierto"
                nuevo = t.replace(f"<title>{viejo_t}</title>", f"<title>{nuevo_t}</title>")
                nuevo = nuevo.replace(f'content="{viejo_t}"', f'content="{nuevo_t}"')
                nuevo = nuevo.replace(f">{viejo_h1}</h1>", f">{nuevo_h1}</h1>")
                nuevo = marcar_body(nuevo, fecha)
                if nuevo != t:
                    g.write_text(nuevo, encoding="utf-8")
                    n_premios += 1
    return n_sorteo, n_premios


def marcar_body(html: str, fecha: str) -> str:
    """Inserta data-resultado en <body> si aún no está."""
    if "data-resultado=" in html:
        return html
    return re.sub(r"<body([^>]*)>", rf'<body\1 data-resultado="{fecha}">', html, count=1)


def arreglar_hubs(hist: dict) -> int:
    """data-resultado en las páginas de hub, hoy, ayer, estadísticas y número."""
    n = 0
    for slug, (archivo, _nombre, _hora) in JUEGOS.items():
        base = hist[slug]["ultimo"][1]
        if not base:
            continue
        for patron in (f"{slug}/index.html", f"{slug}/hoy/index.html",
                       f"{slug}/ayer/index.html", f"{slug}/estadisticas/index.html"):
            f = DIST / patron
            if not f.is_file():
                continue
            t = f.read_text(encoding="utf-8")
            nuevo = marcar_body(t, base)
            if nuevo != t:
                f.write_text(nuevo, encoding="utf-8")
                n += 1
    # Portada: la fecha más reciente de todos los juegos
    fechas = [v["ultimo"][1] for v in hist.values() if v["ultimo"][1]]
    if fechas:
        f = DIST / "index.html"
        t = f.read_text(encoding="utf-8")
        nuevo = marcar_body(t, max(fechas))
        if nuevo != t:
            f.write_text(nuevo, encoding="utf-8")
            n += 1
    return n


def aviso_hoy(hist: dict, ahora: datetime) -> tuple[int, str]:
    """Aviso de estado en /<juego>/hoy/ cuando el resultado de hoy no existe."""
    hoy_iso = ahora.date().isoformat()
    hoy_txt = fecha_media(hoy_iso)
    filas = []
    for slug, (archivo, nombre, hora) in JUEGOS.items():
        f = DIST / slug / "hoy" / "index.html"
        if not f.is_file():
            continue
        ultimo_c, ultimo_f = hist[slug]["ultimo"]
        es_de_hoy = ultimo_f == hoy_iso
        filas.append((slug, nombre, hora, ultimo_f, es_de_hoy))
        if es_de_hoy:
            continue
        if hora.split(" y ")[0] and len(hora) > 5:  # varios sorteos al día
            detalle = f"El último sorteo del día es a las {hora} h (CDMX)."
        else:
            detalle = f"El sorteo de hoy es a las {hora} h (CDMX)."
        bloque = (
            f'<div class="aviso margen-abajo" role="status">\n'
            f'  <strong>Todavía no hay resultado de {nombre} de hoy ({hoy_txt}).</strong>\n'
            f'  <p class="chico">{detalle} El último resultado publicado es del '
            f'{fecha_media(ultimo_f)} y aparece abajo.</p>\n'
            f'</div>\n'
        )
        t = f.read_text(encoding="utf-8")
        if "Todavía no hay resultado de" in t:
            continue
        # Insertar justo después del bloque hero de la página
        nuevo = t.replace("</section>\n\n<section class=\"hoja\" aria-labelledby=\"resultado-hoy\">",
                          "</section>\n\n" + bloque + "\n<section class=\"hoja\" aria-labelledby=\"resultado-hoy\">",
                          1)
        if nuevo == t:
            # variante sin salto exacto
            idx = t.find('<section class="hoja" aria-labelledby="resultado-hoy">')
            if idx == -1:
                continue
            nuevo = t[:idx] + bloque + t[idx:]
        f.write_text(nuevo, encoding="utf-8")
    resumen = ", ".join(f"{n}->{f} ({'hoy' if e else 'atrasado'})" for _s, n, _h, f, e in filas)
    return len(filas), resumen


REEMPLAZOS_TEXTO = [
    # Portada: la afirmación de doble fuente no se sostiene en todo el archivo.
    ("<li>Cada combinación se contrasta con un segundo origen antes de publicarse. Si no coinciden, no se\n"
     "    publica y queda marcada para revisión.</li>\n"
     "    <li>Los sorteos cotejados número por número contra el documento oficial llevan el sello\n"
     "    \"Verificado\". Los que aún no se han cotejado lo dicen con claridad.</li>",
     "<li>Los sorteos nuevos se publican solo cuando la combinación coincide en dos orígenes. Si las dos\n"
     "    fuentes no coinciden, el sorteo no se publica y queda marcado para revisión manual.</li>\n"
     "    <li>El archivo histórico importado de fuentes públicas se identifica como no cotejado. Solo los sorteos\n"
     "    comparados número por número contra el documento oficial llevan el sello\n"
     "    \"Verificado\". Los que aún no se han cotejado lo dicen con claridad.</li>"),

    # Página de juego
    ("Fuente: resultados publicados por el organismo y verificados contra un segundo origen.",
     "Fuente: resultados publicados por el organismo; los sorteos nuevos se cotejan con un segundo origen."),

    # Página de fuentes
    ("<li><strong>Contraste.</strong> Cada sorteo nuevo se compara con un segundo origen independiente. Si las\n"
     "    dos fuentes coinciden, el sorteo se publica. Si no coinciden, no se publica y queda marcado para\n"
     "    revisión.</li>",
     "<li><strong>Contraste.</strong> Los sorteos nuevos se comparan con un segundo origen independiente. Si las\n"
     "    dos fuentes coinciden, el sorteo se publica; si no coinciden, no se publica y queda marcado para\n"
     "    revisión. El archivo histórico previo se importó de fuentes públicas agregadas y no tiene\n"
     "    contraste: esas páginas no muestran sello de verificación.</li>"),

    # Contador: el reloj apunta al sorteo, no al cierre de ventas
    ("Faltan <span data-cd-restante>unos minutos</span> para el cierre de ventas.",
     "Faltan <span data-cd-restante>unos minutos</span> para el sorteo."),
]


def aplicar_textos() -> int:
    n = 0
    for f in DIST.rglob("*.html"):
        t = f.read_text(encoding="utf-8")
        nuevo = t
        for viejo, fresh in REEMPLAZOS_TEXTO:
            if viejo in nuevo:
                nuevo = nuevo.replace(viejo, fresh)
        if nuevo != t:
            f.write_text(nuevo, encoding="utf-8")
            n += 1
    return n


def main() -> None:
    ahora = datetime.now(ZONA_MX)
    generado_iso = ahora.strftime("%Y-%m-%dT%H:%M:%S-06:00")
    hist = cargar()

    total_sitemap = rehacer_sitemap(hist, generado_iso)
    n_sorteo, n_premios = arreglar_sorteos(hist)
    n_hubs = arreglar_hubs(hist)
    n_hoy, resumen_hoy = aviso_hoy(hist, ahora)
    n_textos = aplicar_textos()

    print(json.dumps({
        "ahora_cdmx": ahora.strftime("%Y-%m-%d %H:%M"),
        "sitemap_urls": total_sitemap,
        "paginas_sorteo_actualizadas": n_sorteo,
        "paginas_premios_actualizadas": n_premios,
        "hubs_marcados": n_hubs,
        "paginas_hoy_revisadas": n_hoy,
        "estado_hoy": resumen_hoy,
        "archivos_con_texto_corregido": n_textos,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
