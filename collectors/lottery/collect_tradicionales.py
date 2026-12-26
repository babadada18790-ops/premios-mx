#!/usr/bin/env python3
"""Progol / Sorteo Mayor / Sorteo Superior: doble fuente (2026-12-27).

Oficial loterianacional.gob.mx (Home/Resultados + Progol/Resultados, últimos 15)
cruzado contra El Universal resultados-loterias. Solo se escribe el JSON si el
último sorteo coincide número por número en ambas fuentes; si no, se conserva
el JSON anterior y se sale con código 1. Zodiaco queda fuera: la fuente
secundaria iba atrasada (22/11) frente al panel oficial, sin cotejo fresco.
"""
import html, json, re, sys, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data/lottery/tradicionales.json"
UA = {"User-Agent": "Mozilla/5.0"}

def get(u):
    return urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=30).read().decode("utf-8", "ignore")

def text(h):
    h = re.sub(r"<script.*?</script>|<style.*?</style>", " ", h, flags=re.S)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", h)))

def iso(dmy):
    d, m, y = dmy.split("/"); return f"{y}-{m}-{d}"

def main():
    home = text(get("https://loterianacional.gob.mx/Home/Resultados"))
    prog = text(get("https://loterianacional.gob.mx/Progol/Resultados"))
    # Progol: histórico oficial últimos 15 (concurso fecha 14 signos L/E/V)
    hist = []
    seg = prog.split("Histórico Progol Revancha")[0]
    if "Histórico Progol" in seg:
        for c, f, combo in re.findall(r"(\d{4}) (\d{2}/\d{2}/\d{4}) ((?:[LEV] ){13}[LEV])", seg):
            hist.append({"concurso": c, "fecha": iso(f), "combinacion": combo.split()})
    rev = []
    seg2 = prog.split("Histórico Progol Revancha", 1)[-1]
    if seg2:
        for c, f, combo in re.findall(r"(\d{4}) (\d{2}/\d{2}/\d{4}) ((?:[LEV] ){6}[LEV])", seg2):
            rev.append({"concurso": c, "fecha": iso(f), "combinacion": combo.split()})
    # Mayor / Superior: panel oficial "Billete 1° Lugar N Sorteo N Fecha ... Terminacion T"
    billetes = re.findall(r"Billete 1° Lugar (\d+) Sorteo (\d+) Fecha (\d{2}/\d{2}/\d{4}) Num\. Terminacion (\d)", home)
    if len(hist) < 5 or len(billetes) < 2:
        print("tradicionales: parse oficial insuficiente", len(hist), len(billetes)); return 1
    mayor_b, superior_b = billetes[0], billetes[1]
    # Cruce El Universal
    eu_p = text(get("https://resultados-loterias.eluniversal.com.mx/progol"))
    eu_combo = re.findall(r"\b\d{1,2} ([LEV])\b", eu_p[eu_p.find("Resultado más reciente"):])[:14]
    if eu_combo != hist[0]["combinacion"]:
        print("tradicionales: Progol no coincide", eu_combo, hist[0]); return 1
    out = {"progol": {"sorteos": hist, "revancha": rev}}
    for clave, b in [("sorteo_mayor", mayor_b), ("sorteo_superior", superior_b)]:
        slug = clave.replace("_", "-")
        eu = text(get(f"https://resultados-loterias.eluniversal.com.mx/loteria-nacional/{slug}"))
        seg = eu[eu.find("Resultado más reciente"):]
        digitos = re.findall(r"(?:^| )(\d)(?= \d| Terminación)", seg[:300])
        billete = b[0].zfill(5)
        if "".join(digitos[:5]) != billete:
            print(f"tradicionales: {clave} no coincide", digitos[:5], billete); return 1
        out[clave] = {"sorteos": [{"concurso": b[1], "fecha": iso(b[2]),
                                   "billete": billete, "terminacion": b[3]}]}
    out["fuentes"] = ["loterianacional.gob.mx", "resultados-loterias.eluniversal.com.mx"]
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("tradicionales OK progol", hist[0]["concurso"], "mayor", mayor_b[1], "superior", superior_b[1])
    return 0

if __name__ == "__main__":
    sys.exit(main())
