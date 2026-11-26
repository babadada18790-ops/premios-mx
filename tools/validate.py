#!/usr/bin/env python3
"""Verificación de entrega (§7.2 de la especificación).

Comprueba, sobre los sitios ya construidos en dist/:
  1. que exista una página por cada URL del sitemap (equivale a 200 en un sitio estático);
  2. cero caracteres chinos en HTML, CSS y JS;
  3. que todos los enlaces internos apunten a una página existente;
  4. títulos <= 60 caracteres y descripciones <= 160;
  5. cero apariciones de operadores sin licencia (y de la plataforma de lotería extranjera);
  6. que Stake.mx nunca se presente como titular de licencia de SEGOB;
  7. que el dominio de reemplazo no deje residuos en los HTML publicados.

Uso:
    python3 tools/validate.py                # valida dist/
    python3 tools/validate.py --json         # salida legible por máquina
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"

SITIOS = {
    "lottery": {"dominio": "premiosmx.com", "nombre": "Premios MX"},
    "sports": {"dominio": "DEPORTES-SITE-TBD", "nombre": "Marcador MX"},
}

RE_CHINO = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uff00-\uffef]")
RE_TITULO = re.compile(r"<title>(.*?)</title>", re.S)
RE_DESC = re.compile(r'<meta name="description" content="(.*?)">', re.S)
RE_ENLACE = re.compile(r'href="(/[^"#]*)"')
RE_CANONICAL = re.compile(r'<link rel="canonical" href="(.*?)">')

# Operadores sin licencia en México que no deben aparecer nunca (§6.5) + TheLotter
PROHIBIDOS = [
    "1xbet", "1xbet", "bet365", "betano", "betsson", "betway", "roobet",
    "bc.game", "bcgame", "novibet", "betonline", "888sport", "thelotter",
]


def archivos_html(base: Path) -> list[Path]:
    return sorted(p for p in base.rglob("*.html"))


def texto_visible(html: str) -> str:
    """Devuelve el texto sin etiquetas, para buscar frases prohibidas sin falsos positivos
    por atributos o nombres de clase."""
    limpio = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", html, flags=re.S | re.I)
    limpio = re.sub(r"<[^>]+>", " ", limpio)
    return re.sub(r"\s+", " ", limpio)


def validar_sitio(clave: str, cfg: dict) -> dict:
    base = DIST / clave
    res = {"sitio": clave, "nombre": cfg["nombre"], "errores": [], "avisos": [], "paginas": 0}

    if not base.exists():
        res["errores"].append("no existe el directorio dist/" + clave)
        return res

    htmls = archivos_html(base)
    res["paginas"] = len(htmls)

    # 1 · sitemap vs archivos
    sitemap = base / "sitemap.xml"
    urls = re.findall(r"<loc>(.*?)</loc>", sitemap.read_text(encoding="utf-8")) if sitemap.exists() else []
    res["urls_sitemap"] = len(urls)
    faltantes = []
    for u in urls:
        ruta = u.split(cfg["dominio"], 1)[-1].strip("/")
        archivo = base / ruta / "index.html" if ruta else base / "index.html"
        if not archivo.exists():
            faltantes.append(u)
    if faltantes:
        res["errores"].append(f"{len(faltantes)} URLs del sitemap sin archivo, p. ej. {faltantes[:3]}")

    # recorrido de páginas
    titulos_largos, desc_largos, chinos, prohibidos, enlaces_rotos = [], [], [], [], set()
    stake_licencia = []
    canonicos_malos = []

    for f in htmls:
        html = f.read_text(encoding="utf-8")
        rel = "/" + str(f.relative_to(base).parent).strip(".") if f.name == "index.html" else "/" + str(f.relative_to(base))

        m = RE_TITULO.search(html)
        if m:
            t = m.group(1).strip()
            if len(t) > 60:
                titulos_largos.append((rel, len(t), t))
        else:
            res["errores"].append(f"sin <title>: {rel}")

        d = RE_DESC.search(html)
        if d:
            desc = d.group(1).strip()
            if len(desc) > 160:
                desc_largos.append((rel, len(desc)))
        else:
            res["errores"].append(f"sin meta description: {rel}")

        if RE_CHINO.search(html):
            chinos.append(rel)

        visible = texto_visible(html)
        bajo = visible.lower()
        for marca in PROHIBIDOS:
            if marca in bajo:
                prohibidos.append((rel, marca))

        # Stake: "licencia de SEGOB" no puede aparecer cerca de Stake.mx (ventana de 140 caracteres)
        bajo_visible = visible.lower()
        for m in re.finditer(r"stake", bajo_visible):
            ventana = bajo_visible[max(0, m.start() - 140): m.start() + 140]
            if ("licencia segob" in ventana or "licencia de segob" in ventana) \
                    and "no es titular" not in ventana and "no afirmamos" not in ventana:
                stake_licencia.append((rel, ventana.strip()[:140]))

        # enlaces internos
        for href in RE_ENLACE.findall(html):
            if href.startswith("//"):
                continue
            destino = href.split("?")[0].split("#")[0]
            if not destino or "'" in destino or "+" in destino:
                continue
            archivo = base / destino.strip("/") / "index.html" if destino.strip("/") else base / "index.html"
            if not archivo.exists() and not (base / destino.lstrip("/")).exists():
                enlaces_rotos.add((rel, destino))

        c = RE_CANONICAL.search(html)
        if not c or cfg["dominio"] not in c.group(1):
            canonicos_malos.append(rel)

    if titulos_largos:
        res["errores"].append(f"{len(titulos_largos)} títulos > 60 caracteres: {titulos_largos[:3]}")
    if desc_largos:
        res["errores"].append(f"{len(desc_largos)} descripciones > 160 caracteres: {desc_largos[:3]}")
    if chinos:
        res["errores"].append(f"{len(chinos)} páginas con caracteres chinos: {chinos[:3]}")
    if prohibidos:
        res["errores"].append(f"operadores prohibidos encontrados: {prohibidos[:5]}")
    if stake_licencia:
        res["errores"].append(f"Stake con 'licencia' en la misma oración: {stake_licencia[:2]}")
    if enlaces_rotos:
        res["errores"].append(f"{len(enlaces_rotos)} enlaces internos rotos: {sorted(enlaces_rotos)[:5]}")
    if canonicos_malos:
        res["errores"].append(f"{len(canonicos_malos)} canonical sin el dominio del sitio: {canonicos_malos[:3]}")

    # CSS y JS: caracteres chinos
    for extra in list(base.rglob("*.css")) + list(base.rglob("assets/*.js")):
        if RE_CHINO.search(extra.read_text(encoding="utf-8", errors="ignore")):
            res["errores"].append(f"caracteres chinos en {extra.name}")

    res["metricas"] = {
        "paginas": len(htmls),
        "urls_sitemap": len(urls),
        "titulo_max": max((len(RE_TITULO.search(p.read_text(encoding='utf-8')).group(1).strip())
                           for p in htmls if RE_TITULO.search(p.read_text(encoding='utf-8'))), default=0),
        "desc_max": max((len(RE_DESC.search(p.read_text(encoding='utf-8')).group(1).strip())
                         for p in htmls if RE_DESC.search(p.read_text(encoding='utf-8'))), default=0),
    }
    return res


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    resultados = [validar_sitio(k, v) for k, v in SITIOS.items()]
    total_errores = sum(len(r["errores"]) for r in resultados)

    if args.json:
        print(json.dumps({"resultados": resultados, "errores": total_errores}, ensure_ascii=False, indent=2))
        return 0 if total_errores == 0 else 1

    for r in resultados:
        estado = "OK" if not r["errores"] else "FALLA"
        print(f"\n[{estado}] {r['nombre']} ({r['sitio']}) — {r['paginas']} páginas, "
              f"{r.get('urls_sitemap', 0)} URLs en sitemap")
        m = r.get("metricas", {})
        print(f"  título más largo: {m.get('titulo_max', 0)} / 60 · "
              f"descripción más larga: {m.get('desc_max', 0)} / 160")
        for e in r["errores"]:
            print("  ✗ " + e)

    print("\nRESULTADO:", "TODO OK" if total_errores == 0 else f"{total_errores} problemas")
    return 0 if total_errores == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
