#!/usr/bin/env python3
"""Verificación del JSON-LD de todas las páginas construidas.

Comprueba, página por página:
  1. que el bloque JSON-LD exista, sea JSON válido y el último bloque sea el del
     grafo (no un fragmento roto por comillas sin escapar);
  2. que cada nodo del @graph tenga @type y los campos mínimos de su tipo;
  3. que las URL del grafo (WebPage.url, BreadcrumbList.item) sean absolutas,
     con el dominio del sitio y coincidan con el canonical;
  4. que FAQPage no repita preguntas y que cada respuesta tenga texto;
  5. que el número de preguntas del JSON-LD coincida con las <details> visibles.

Uso:
    python3 tools/validate_jsonld.py
    python3 tools/validate_jsonld.py --json
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist" / "lottery"
DOMINIO = "https://premiosmx.com"

RE_JSONLD = re.compile(r'<script type="application/ld\+json">(.*?)</script>', re.S)
RE_CANONICAL = re.compile(r'<link rel="canonical" href="(.*?)">')
RE_DETAILS = re.compile(r"<details>")


def validar_pagina(ruta: Path) -> list[str]:
    errores: list[str] = []
    html = ruta.read_text(encoding="utf-8")
    rel = str(ruta.relative_to(DIST).parent)
    bloques = RE_JSONLD.findall(html)
    if not bloques:
        return [f"{rel}: sin JSON-LD"]
    for i, bloque in enumerate(bloques):
        try:
            datos = json.loads(bloque)
        except json.JSONDecodeError as exc:
            errores.append(f"{rel}: JSON-LD inválido ({exc.msg}, col {exc.colno})")
            continue

        if datos.get("@context") != "https://schema.org":
            errores.append(f"{rel}: @context distinto de https://schema.org")
        nodos = datos.get("@graph")
        if not isinstance(nodos, list) or not nodos:
            errores.append(f"{rel}: JSON-LD sin @graph")
            continue

        tipos = Counter()
        for nodo in nodos:
            tipo = nodo.get("@type")
            if not tipo:
                errores.append(f"{rel}: nodo sin @type")
                continue
            tipos[tipo] += 1
            if tipo == "WebPage":
                for campo in ("url", "name", "description", "inLanguage", "dateModified"):
                    if not nodo.get(campo):
                        errores.append(f"{rel}: WebPage sin {campo}")
                url = nodo.get("url", "")
                if not url.startswith(DOMINIO):
                    errores.append(f"{rel}: WebPage.url fuera del dominio ({url[:60]})")
                canon = RE_CANONICAL.search(html)
                if canon and url != canon.group(1):
                    errores.append(f"{rel}: WebPage.url no coincide con canonical")
                if nodo.get("inLanguage") != "es-MX":
                    errores.append(f"{rel}: inLanguage distinto de es-MX")
            elif tipo == "BreadcrumbList":
                items = nodo.get("itemListElement") or []
                if not items:
                    errores.append(f"{rel}: BreadcrumbList vacío")
                posiciones = [it.get("position") for it in items]
                if posiciones != list(range(1, len(items) + 1)):
                    errores.append(f"{rel}: BreadcrumbList con posiciones no consecutivas")
                for it in items:
                    if not str(it.get("item", "")).startswith(DOMINIO):
                        errores.append(f"{rel}: BreadcrumbList con item relativo")
                    if not it.get("name"):
                        errores.append(f"{rel}: BreadcrumbList con nombre vacío")
            elif tipo == "FAQPage":
                preguntas = nodo.get("mainEntity") or []
                if not preguntas:
                    errores.append(f"{rel}: FAQPage sin preguntas")
                vistas = Counter()
                for q in preguntas:
                    nombre = (q.get("name") or "").strip()
                    respuesta = ((q.get("acceptedAnswer") or {}).get("text") or "").strip()
                    if not nombre:
                        errores.append(f"{rel}: pregunta sin nombre")
                    if not respuesta:
                        errores.append(f"{rel}: pregunta sin respuesta")
                    vistas[nombre] += 1
                repetidas = [p for p, n in vistas.items() if n > 1]
                if repetidas:
                    errores.append(f"{rel}: preguntas repetidas: {repetidas[:2]}")
                en_html = len(RE_DETAILS.findall(html))
                if en_html != len(preguntas):
                    errores.append(f"{rel}: {len(preguntas)} preguntas en JSON-LD y {en_html} en HTML")
            elif tipo == "Person":
                # Ficha del autor (solo /autor/): nombre, URL absoluta del
                # dominio y cargo. No se exige nada más: es presentación por rol.
                for campo in ("name", "url", "jobTitle"):
                    if not nodo.get(campo):
                        errores.append(f"{rel}: Person sin {campo}")
                if not str(nodo.get("url", "")).startswith(DOMINIO):
                    errores.append(f"{rel}: Person.url fuera del dominio")
            else:
                errores.append(f"{rel}: tipo inesperado en @graph: {tipo}")
        if tipos.get("WebPage", 0) != 1:
            errores.append(f"{rel}: se esperaba exactamente un WebPage")
    return errores


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    paginas = sorted(DIST.rglob("index.html"))
    todos: list[str] = []
    for pagina in paginas:
        todos.extend(validar_pagina(pagina))

    # Conteo de tipos para el reporte
    tipos: Counter = Counter()
    for pagina in paginas:
        for bloque in RE_JSONLD.findall(pagina.read_text(encoding="utf-8")):
            try:
                datos = json.loads(bloque)
            except json.JSONDecodeError:
                continue
            for nodo in datos.get("@graph", []):
                tipos[nodo.get("@type")] += 1

    resumen = {
        "paginas": len(paginas),
        "errores": len(todos),
        "tipos": dict(tipos),
        "detalle": todos[:20],
    }
    if args.json:
        print(json.dumps(resumen, ensure_ascii=False, indent=2))
    else:
        print(f"Páginas revisadas: {resumen['paginas']}")
        print(f"Tipos de nodo: {resumen['tipos']}")
        if todos:
            print(f"ERRORES: {len(todos)}")
            for e in todos[:20]:
                print("  -", e)
        else:
            print("JSON-LD: 0 errores")
    return 1 if todos else 0


if __name__ == "__main__":
    raise SystemExit(main())
