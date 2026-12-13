#!/usr/bin/env python3
"""Verificación de la profundización del sitio de lotería.

Cubre los puntos P0/P1 del encargo que no estaban en validate.py:
imágenes, JSON-LD, cuenta regresiva, animación, compartir, enlaces internos,
sellos de verificación, gráficos y presupuesto de peso por página.

Uso: python3 tools/validate_deep.py [--json]
"""

from __future__ import annotations

import argparse
import html as html_mod
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist" / "lottery"
ASSETS = ROOT / "sites" / "lottery" / "assets"
DATA = ROOT / "data" / "lottery"

RE_LDJSON = re.compile(r'<script type="application/ld\+json">(.*?)</script>', re.S)
RE_TITULO = re.compile(r"<title>(.*?)</title>", re.S)
RE_HREF = re.compile(r'href="(/[^"#]*)?"')
RE_CANVAS = re.compile(r'data-grafico=\'([^\']+)\'')
RE_CHINO = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")


def texto_visible(html: str) -> str:
    limpio = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", html, flags=re.S | re.I)
    limpio = re.sub(r"<[^>]+>", " ", limpio)
    return html_mod.unescape(re.sub(r"\s+", " ", limpio))


def paginas(base: Path) -> list[Path]:
    return sorted(base.rglob("*.html"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    errores: list[str] = []
    avisos: list[str] = []
    datos: dict = {}

    if not DIST.exists():
        print("No existe dist/lottery; ejecuta primero el build.")
        return 1

    htmls = paginas(DIST)
    datos["paginas"] = len(htmls)

    # ------------------------------------------------------------------
    # 1 · Imágenes
    # ------------------------------------------------------------------
    img_dir = DIST / "assets" / "img"
    imagenes = sorted(img_dir.glob("*.webp")) if img_dir.exists() else []
    datos["imagenes"] = len(imagenes)
    if len(imagenes) < 12:
        errores.append(f"solo hay {len(imagenes)} imágenes WebP en dist/assets/img (se esperaban 12)")
    for img in imagenes:
        peso = img.stat().st_size
        if peso > 120 * 1024:
            errores.append(f"imagen {img.name} pesa {peso // 1024} KB (> 120 KB)")

    # las imágenes declaradas deben existir y estar referenciadas
    referenciadas = set()
    for f in htmls:
        for m in re.finditer(r'/assets/img/([\w\-]+\.webp)', f.read_text(encoding="utf-8")):
            referenciadas.add(m.group(1))
    faltan_archivo = [n for n in referenciadas if not (img_dir / n).exists()]
    if faltan_archivo:
        errores.append(f"se enlazan imágenes que no existen: {faltan_archivo}")
    datos["imagenes_referenciadas"] = len(referenciadas)
    if len(referenciadas) < 10:
        errores.append(f"solo {len(referenciadas)} imágenes distintas enlazadas (se esperaban 12)")

    # toda imagen debe tener alt, width y height
    sin_alt = 0
    for f in htmls:
        for tag in re.findall(r"<img\b[^>]*>", f.read_text(encoding="utf-8")):
            if "alt=" not in tag or "width=" not in tag or "height=" not in tag:
                sin_alt += 1
    if sin_alt:
        errores.append(f"{sin_alt} etiquetas <img> sin alt/width/height")

    # ------------------------------------------------------------------
    # 2 · JSON-LD
    # ------------------------------------------------------------------
    paginas_sin_ld, ld_malos, faq_incoherentes = [], [], []
    con_faqpage = 0
    for f in htmls:
        rel = "/" + str(f.relative_to(DIST).parent).strip(".")
        html = f.read_text(encoding="utf-8")
        bloques = RE_LDJSON.findall(html)
        if len(bloques) != 1:
            paginas_sin_ld.append((rel, len(bloques)))
            continue
        try:
            dato = json.loads(bloques[0])
        except json.JSONDecodeError as exc:
            ld_malos.append((rel, str(exc)[:60]))
            continue
        if RE_CHINO.search(bloques[0]):
            ld_malos.append((rel, "caracteres chinos en JSON-LD"))
        tipos = [n.get("@type") for n in dato.get("@graph", [])]
        # Portada sin BreadcrumbList a propósito (MX-J6: un solo ítem
        # "Inicio" sin contraparte visible).
        if "WebPage" not in tipos or (rel != "/" and "BreadcrumbList" not in tipos):
            ld_malos.append((rel, f"faltan tipos: {tipos}"))
        if "FAQPage" in tipos:
            con_faqpage += 1
            visible = texto_visible(html)
            for nodo in dato["@graph"]:
                if nodo.get("@type") != "FAQPage":
                    continue
                for q in nodo.get("mainEntity", []):
                    texto = q["acceptedAnswer"]["text"]
                    if texto not in visible:
                        faq_incoherentes.append((rel, texto[:60]))
                    if q["name"] not in visible:
                        faq_incoherentes.append((rel, q["name"][:60]))

    if paginas_sin_ld:
        errores.append(f"{len(paginas_sin_ld)} páginas sin exactamente 1 bloque JSON-LD: {paginas_sin_ld[:3]}")
    if ld_malos:
        errores.append(f"{len(ld_malos)} JSON-LD inválidos: {ld_malos[:3]}")
    if faq_incoherentes:
        errores.append(f"{len(faq_incoherentes)} preguntas/respuestas del schema no coinciden con el texto "
                       f"visible: {faq_incoherentes[:3]}")
    datos["faqpage"] = con_faqpage
    # v1.1 dedup (MX-J5): FAQPage solo en candidatas con preguntas únicas;
    # el conteo de diseño es 11 (portada, hubs y tutoriales).
    if con_faqpage < 10:
        errores.append(f"solo {con_faqpage} páginas con FAQPage (se esperaban las de inicio, hubs y tutoriales)")

    # ------------------------------------------------------------------
    # 3 · Cuenta regresiva y animación
    # ------------------------------------------------------------------
    con_contador = 0
    for f in htmls:
        html = f.read_text(encoding="utf-8")
        if "data-contador" in html:
            con_contador += 1
            if "datos-horarios" not in html:
                errores.append(f"página con contador sin tabla de horarios: {f}")
    datos["paginas_con_contador"] = con_contador

    inicio = (DIST / "index.html").read_text(encoding="utf-8")
    for ruta in ["index.html", "melate/index.html", "tris/index.html", "chispazo/index.html"]:
        html = (DIST / ruta).read_text(encoding="utf-8")
        if "data-contador" not in html:
            errores.append(f"{ruta} sin cuenta regresiva")
        if "bolas-anim" not in html:
            errores.append(f"{ruta} sin animación de bolas")

    if "prefers-reduced-motion" not in (DIST / "assets" / "base.css").read_text(encoding="utf-8"):
        errores.append("base.css no respeta prefers-reduced-motion")

    # ------------------------------------------------------------------
    # 4 · Compartir
    # ------------------------------------------------------------------
    con_compartir = sum(1 for f in htmls if "data-compartir" in f.read_text(encoding="utf-8"))
    datos["paginas_con_compartir"] = con_compartir
    if con_compartir < 1600:
        errores.append(f"solo {con_compartir} páginas con botón de compartir")
    appjs = (DIST / "assets" / "app.js").read_text(encoding="utf-8")
    if "wa.me" not in appjs:
        errores.append("app.js no arma el enlace de WhatsApp")
    if "navigator.clipboard" not in appjs:
        errores.append("app.js no copia el enlace al portapapeles")

    # ------------------------------------------------------------------
    # 5 · Enlaces internos en páginas de sorteo
    # ------------------------------------------------------------------
    sorteos = [f for f in htmls if re.search(r"/(melate|revancha|revanchita|melate-retro|chispazo|tris|gana-gato)/\d+/index\.html$", str(f))]
    pocos = []
    for f in sorteos[:200]:
        html = f.read_text(encoding="utf-8")
        destinos = {h for h in RE_HREF.findall(html) if h and h != "/"}
        if len(destinos) < 5:
            pocos.append((str(f.relative_to(DIST)), len(destinos)))
    if pocos:
        errores.append(f"{len(pocos)} páginas de sorteo con menos de 5 enlaces internos: {pocos[:3]}")
    datos["paginas_sorteo"] = len(sorteos)

    # ------------------------------------------------------------------
    # 6 · Sello de verificación
    # ------------------------------------------------------------------
    # La lista de sorteos cotejados sale de build-info.json (la misma que usa el
    # generador) y la fecha, del archivo de datos. Antes estaba escrita a mano aquí
    # con 6 entradas mientras el generador sellaba 10: la verificación fallaba por
    # desincronización, no por un error del sitio.
    info = json.loads((DIST / "build-info.json").read_text(encoding="utf-8"))
    verificados_ok: dict[tuple[str, str], str] = {}
    if "verificados" not in info:
        errores.append("build-info.json no declara los sorteos cotejados (verificados)")
    for juego_v, concurso_v, _cotejo in info.get("verificados", []):
        ruta_v = DATA / "historial" / f"{juego_v}.json"
        if not ruta_v.exists():
            continue
        for registro in json.loads(ruta_v.read_text(encoding="utf-8")):
            if str(registro.get("concurso")) == str(concurso_v) and registro.get("fecha"):
                # clave (juego, concurso): Chispazo tiene dos ediciones el mismo día,
                # así que emparejar solo por fecha mezclaría 11919 con 11920.
                verificados_ok[(juego_v, str(concurso_v))] = registro["fecha"][:10]
    sellos, mal_marcados = 0, []
    for f in sorteos:
        html = f.read_text(encoding="utf-8")
        texto = texto_visible(html)
        if "Verificado con el PDF oficial" in texto:
            sellos += 1
            concurso, juego = f.parent.name, f.parent.parent.name.replace("-", "_")
            esperado = verificados_ok.get((juego, concurso))
            m = re.search(r'data-sorteo="(\d{4}-\d{2}-\d{2})"', html)
            fecha_pagina = m.group(1) if m else ""
            if esperado is None or fecha_pagina != esperado:
                mal_marcados.append((str(f.relative_to(DIST)), (juego, concurso, fecha_pagina, esperado)))
        elif "pendiente de verificación oficial" not in texto:
            mal_marcados.append((str(f.relative_to(DIST)), "sin sello ni aviso"))
    datos["sellos_verificado"] = sellos
    if sellos != len(verificados_ok):
        errores.append(f"hay {sellos} sellos de verificación (se esperaban {len(verificados_ok)})")
    if mal_marcados:
        errores.append(f"{len(mal_marcados)} páginas con sello mal puesto o sin aviso: {mal_marcados[:3]}")

    # ------------------------------------------------------------------
    # 7 · Gráficos coherentes con los datos
    # ------------------------------------------------------------------
    juegos = {
        "melate": (56, 6), "revancha": (56, 6), "revanchita": (56, 6),
        "melate-retro": (39, 6), "chispazo": (28, 5), "tris": (10, 5), "gana-gato": (5, 8),
    }
    graficos = 0
    for slug, (esfera, bolas) in juegos.items():
        f = DIST / slug / "estadisticas" / "index.html"
        if not f.exists():
            errores.append(f"falta la página de estadísticas de {slug}")
            continue
        html = f.read_text(encoding="utf-8")
        bloques = RE_CANVAS.findall(html)
        if len(bloques) < 4:
            errores.append(f"{slug}: solo {len(bloques)} gráficos (se esperaban 5)")
            continue
        total_sorteos = int(re.search(r"calculados sobre (\d+) sorteos", texto_visible(html)).group(1))
        for i, bloque in enumerate(bloques):
            try:
                conf = json.loads(html_mod.unescape(bloque))
            except json.JSONDecodeError:
                errores.append(f"{slug}: gráfico {i} con JSON inválido")
                continue
            graficos += 1
            valores = [d["valor"] for d in conf["datos"]]
            suma = sum(valores)
            if i == 0 and suma != total_sorteos * bolas:
                errores.append(f"{slug}: la frecuencia suma {suma}, se esperaba {total_sorteos * bolas}")
            if i in (2, 3) and suma != total_sorteos:
                errores.append(f"{slug}: gráfico {i} suma {suma}, se esperaba {total_sorteos} sorteos")
            if conf.get("tipo") == "linea" and i == 4 and len(valores) > 30:
                errores.append(f"{slug}: la serie reciente tiene {len(valores)} puntos (> 30)")
    datos["graficos"] = graficos
    if not (DIST / "melate" / "estadisticas" / "index.html").exists() or \
            "La frecuencia histórica no predice los resultados futuros" not in \
            (DIST / "melate" / "estadisticas" / "index.html").read_text(encoding="utf-8"):
        errores.append("falta la advertencia de que la frecuencia no predice")

    # gráfico pequeño en la página de número
    num = (DIST / "melate" / "numero" / "7" / "index.html").read_text(encoding="utf-8")
    if "data-grafico" not in num:
        errores.append("la página de número no tiene gráfico")

    # ------------------------------------------------------------------
    # 8 · Peso por página y páginas nuevas
    # ------------------------------------------------------------------
    pesos = [(f.stat().st_size, str(f.relative_to(DIST))) for f in htmls]
    pesos.sort(reverse=True)
    datos["pagina_mas_pesada"] = {"bytes": pesos[0][0], "ruta": pesos[0][1]}
    if pesos[0][0] > 120 * 1024:
        errores.append(f"la página más pesada supera 120 KB: {pesos[0][1]} = {pesos[0][0] // 1024} KB")

    nuevas = ["melate/hoy", "tris/hoy", "chispazo/hoy", "melate-retro/hoy", "revancha/hoy",
              "revanchita/hoy", "gana-gato/hoy", "generador", "bolsa-acumulada", "fuentes",
              "metodologia", "melate/como-jugar", "tris/como-jugar", "chispazo/como-jugar",
              "melate-retro/como-jugar", "revancha/como-jugar", "revanchita/como-jugar",
              "gana-gato/como-jugar"]
    faltan = [n for n in nuevas if not (DIST / n / "index.html").exists()]
    if faltan:
        errores.append(f"faltan páginas nuevas: {faltan}")
    datos["paginas_nuevas"] = len(nuevas) - len(faltan)

    # ------------------------------------------------------------------
    # 9 · Lenguaje prohibido en el sitio de lotería
    # ------------------------------------------------------------------
    frases = ["predicción", "predicciones del próximo", "números calientes", "número caliente",
              "más probable que salga", "garantizado", "seguro de ganar", "apuesta en"]
    for f in htmls:
        texto = texto_visible(f.read_text(encoding="utf-8")).lower()
        for frase in frases:
            if frase in texto:
                errores.append(f"frase no permitida '{frase}' en {f.relative_to(DIST)}")

    # ------------------------------------------------------------------
    # 10 · Generador y comprobador
    # ------------------------------------------------------------------
    gen = (DIST / "generador" / "index.html").read_text(encoding="utf-8")
    if "Generado al azar. No aumenta la probabilidad de ganar." not in gen:
        errores.append("el generador no lleva la advertencia obligatoria")
    comp = (DIST / "comprobar" / "index.html").read_text(encoding="utf-8")
    if 'id="datos-sorteos"' not in comp:
        errores.append("el comprobador no carga los 30 sorteos")
    if "localStorage" not in appjs:
        errores.append("el comprobador no guarda los números en el navegador")

    # ------------------------------------------------------------------
    # Salida
    # ------------------------------------------------------------------
    if args.json:
        print(json.dumps({"errores": errores, "avisos": avisos, "datos": datos},
                         ensure_ascii=False, indent=2))
        return 0 if not errores else 1

    print("Verificación profunda · Sorteos MX\n")
    for clave in sorted(datos):
        print(f"  {clave}: {datos[clave]}")
    print()
    if errores:
        print(f"{len(errores)} problemas:")
        for e in errores:
            print("  ✗ " + e)
    else:
        print("TODO OK — sin problemas")
    for a in avisos:
        print("  ! " + a)
    return 0 if not errores else 1


if __name__ == "__main__":
    sys.exit(main())
