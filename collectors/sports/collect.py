"""Colector del sitio de deportes (Liga MX).

Fuentes:
  1. ESPN (no oficial): calendario por equipo + scoreboard + standings publicados.
  2. TheSportsDB (gratis, key="123"): solo contraste de calendario, NO se usa para
     la tabla (devuelve 5 filas de 18 y mezcla equipos de otra división).

Método de la tabla: NO se copia la tabla publicada por ESPN. Se descargan los
calendarios de los equipos y se recalcula puntos / diferencia / goles a favor desde
los resultados crudos. Después se compara contra la tabla publicada y se marcan las
diferencias. Esto es lo que exige la especificación: el cuadro de datos no se
rellena a mano, se valida.

Hallazgo registrado en docs/D1: el feed de ESPN trae 18 filas pero incluye a
Atlante (Liga de Expansión) duplicando las estadísticas de Necaxa y omite a
Mazatlán FC. El colector descarta filas no canónicas, deja alerta y reconstruye la
tabla con los resultados crudos de los 18 equipos.

Uso:
    python3 collectors/sports/collect.py
"""

from __future__ import annotations

import json
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE.parents[0]))

from common import journal  # noqa: E402

DATA = ROOT / "data" / "sports"
ESPN_TEAMS = "https://site.api.espn.com/apis/site/v2/sports/soccer/mex.1/teams"
ESPN_SCHEDULE = "https://site.api.espn.com/apis/site/v2/sports/soccer/mex.1/teams/{tid}/schedule?season=2026"
ESPN_SCOREBOARD = "https://site.api.espn.com/apis/site/v2/sports/soccer/mex.1/scoreboard?dates={d}"
ESPN_STANDINGS = "https://site.api.espn.com/apis/v2/sports/soccer/mex.1/standings"
TSDB = "https://www.thesportsdb.com/api/v1/json/123"

UA = {"User-Agent": "Mozilla/5.0 (compatible; ZakaCollector/1.0)"}

# Registro canónico de los 18 clubes de Liga MX (Apertura 2026).
# slug ASCII sin acentos (requisito §6.1) y color de bloque (no se usan escudos).
CANONICO = {
    "América":            {"slug": "america",        "abbr": "AME",  "color": "#FFD200", "color2": "#0B1F4B"},
    "Atlas":              {"slug": "atlas",          "abbr": "ATS",  "color": "#C8102E", "color2": "#1A1A1A"},
    "Atlético de San Luis": {"slug": "atletico-san-luis", "abbr": "ASL", "color": "#0F4C9C", "color2": "#E4002B"},
    "Cruz Azul":          {"slug": "cruz-azul",      "abbr": "CAZ",  "color": "#0033A0", "color2": "#C8102E"},
    "FC Juárez":          {"slug": "juarez",         "abbr": "JUA",  "color": "#006341", "color2": "#1A1A1A"},
    "Guadalajara":        {"slug": "chivas",         "abbr": "GDL",  "color": "#C8102E", "color2": "#FFFFFF"},
    "León":               {"slug": "leon",           "abbr": "LEO",  "color": "#00A650", "color2": "#1A1A1A"},
    "Mazatlán":           {"slug": "mazatlan",       "abbr": "MAZ",  "color": "#3A1D6E", "color2": "#00B5E2"},
    "Monterrey":          {"slug": "monterrey",      "abbr": "MTY",  "color": "#0B1F4B", "color2": "#FFFFFF"},
    "Necaxa":             {"slug": "necaxa",         "abbr": "NCX",  "color": "#E4002B", "color2": "#FFFFFF"},
    "Pachuca":            {"slug": "pachuca",        "abbr": "PAC",  "color": "#0055A5", "color2": "#FFFFFF"},
    "Puebla":             {"slug": "puebla",         "abbr": "PUE",  "color": "#003DA5", "color2": "#FFFFFF"},
    "Pumas UNAM":         {"slug": "pumas",          "abbr": "UNAM", "color": "#0B1F4B", "color2": "#C9A227"},
    "Querétaro":          {"slug": "queretaro",      "abbr": "QRO",  "color": "#0B1F4B", "color2": "#C8102E"},
    "Santos":             {"slug": "santos",         "abbr": "SAN",  "color": "#00693E", "color2": "#FFFFFF"},
    "Tigres UANL":        {"slug": "tigres",         "abbr": "UANL", "color": "#F5A800", "color2": "#0B1F4B"},
    "Tijuana":            {"slug": "tijuana",        "abbr": "TIJ",  "color": "#C8102E", "color2": "#1A1A1A"},
    "Toluca":             {"slug": "toluca",         "abbr": "TOL",  "color": "#C8102E", "color2": "#FFFFFF"},
}

# alias que usan las fuentes
ALIAS = {
    "Atletico de San Luis": "Atlético de San Luis",
    "Atlético San Luis": "Atlético de San Luis",
    "Club América": "América",
    "Chivas": "Guadalajara",
    "Guadalajara Chivas": "Guadalajara",
    "Tigres": "Tigres UANL",
    "UANL": "Tigres UANL",
    "Pumas": "Pumas UNAM",
    "Juárez": "FC Juárez",
    "Mazatlán FC": "Mazatlán",
    "Santos Laguna": "Santos",
    "León FC": "León",
    # Corrección de etiqueta documentada: el feed mex.1 de ESPN publica los partidos de
    # Mazatlán FC bajo el nombre "Atlante" (club de Liga de Expansión, que no participa
    # en este torneo). Evidencia: el calendario de Toluca trae 17 partidos y solo cuadra
    # con los 17 rivales de Liga MX si "Atlante" = Mazatlán; además, la fila "Atlante" de
    # la tabla publicada duplica exactamente las estadísticas de Necaxa.
    "Atlante": "Mazatlán",
}

ZONAS = {  # horas de apertura que se muestran en la ficha del partido (§4.3 módulo 3)
    "America/Mexico_City": 0,
    "America/Bogota": 1,
    "America/Lima": 1,
    "America/Argentina/Buenos_Aires": 3,
    "America/New_York": 2,
    "Europe/Madrid": 7,
}


def _get_json(url: str, retries: int = 3) -> dict:
    last = None
    for _ in range(retries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=25) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as exc:  # noqa: BLE001
            last = exc
    raise RuntimeError(f"{url} -> {last}")


def _nombre(nombre: str) -> str:
    return ALIAS.get(nombre, nombre)


def _iso_a_local(iso: str) -> str:
    dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    cdmx = dt.astimezone(timezone(timedelta(hours=-6)))
    return cdmx.strftime("%Y-%m-%d %H:%M")


def _horas_mundo(iso: str) -> dict:
    dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    out = {}
    for zona, offset in ZONAS.items():
        tz = timezone(timedelta(hours=offset))
        out[zona] = dt.astimezone(tz).strftime("%d/%m %H:%M")
    return out


# ---------------------------------------------------------------------------
# Descarga
# ---------------------------------------------------------------------------

def equipos() -> dict[str, str]:
    d = _get_json(ESPN_TEAMS)
    salida = {}
    for t in d["sports"][0]["leagues"][0]["teams"]:
        nombre = _nombre(t["team"]["displayName"])
        if nombre in CANONICO:
            salida[nombre] = t["team"]["id"]

    # El listado de equipos de ESPN omite a Mazatlán FC (ver D1). Se resuelve su id
    # por el buscador del mismo proveedor en lugar de descartar sus partidos: sin sus
    # resultados, la tabla de los otros 17 equipos queda a 3 puntos de la publicada.
    faltan = [n for n in CANONICO if n not in salida]
    for nombre in faltan:
        try:
            busqueda = _get_json(
                "https://site.api.espn.com/apis/common/v3/search"
                f"?query={urllib.parse.quote(nombre.split()[0])}&limit=20&type=team"
            )
            for item in busqueda.get("items", []):
                if item.get("league") == "mex.1" and _nombre(item.get("displayName", "")) == nombre:
                    salida[nombre] = item["id"]
                    journal.log("equipo_resuelto", equipo=nombre, id=item["id"], via="search")
                    break
        except Exception as exc:  # noqa: BLE001
            journal.log("fetch", fuente="espn", recurso=f"search/{nombre}", ok=False, error=str(exc))
    return salida


def calendario_equipo(tid: str) -> list[dict]:
    d = _get_json(ESPN_SCHEDULE.format(tid=tid))
    partidos = []
    for e in d.get("events", []):
        c = e["competitions"][0]
        local, visita = None, None
        for comp in c["competitors"]:
            score = comp.get("score")
            if isinstance(score, dict):
                score = score.get("displayValue")
            entrada = {"equipo": _nombre(comp["team"]["displayName"]),
                       "marcador": int(score) if score not in (None, "") else None,
                       "local": comp.get("homeAway") == "home"}
            if entrada["local"]:
                local = entrada
            else:
                visita = entrada
        if not local or not visita:
            continue
        partidos.append({
            "id": e["id"],
            "fecha_utc": e["date"],
            "fecha_local": _iso_a_local(e["date"]),
            "horas": _horas_mundo(e["date"]),
            "local": local["equipo"], "visita": visita["equipo"],
            "goles_local": local["marcador"], "goles_visita": visita["marcador"],
            "estado": c["status"]["type"]["description"],
            "completado": bool(c["status"]["type"].get("completed")),
            "sede": (c.get("venue") or {}).get("fullName", ""),
            "ciudad": (c.get("venue") or {}).get("address", {}).get("city", ""),
            "jornada": (c.get("notes") or [{}])[0].get("headline", "") if c.get("notes") else "",
            "fuente": "espn",
        })
    return partidos


# ---------------------------------------------------------------------------
# Cálculo de la tabla desde resultados crudos
# ---------------------------------------------------------------------------

def tabla_desde_resultados(partidos: dict[str, dict]) -> list[dict]:
    tabla = {equipo: {"equipo": equipo, "jj": 0, "jg": 0, "je": 0, "jp": 0,
                      "gf": 0, "gc": 0, "pts": 0, "forma": []}
             for equipo in CANONICO}
    for p in partidos.values():
        if not p["completado"] or p["goles_local"] is None or p["goles_visita"] is None:
            continue
        if p["local"] not in tabla or p["visita"] not in tabla:
            continue
        gl, gv = p["goles_local"], p["goles_visita"]
        for equipo, gf, gc in ((p["local"], gl, gv), (p["visita"], gv, gl)):
            f = tabla[equipo]
            f["jj"] += 1
            f["gf"] += gf
            f["gc"] += gc
            if gf > gc:
                f["jg"] += 1
                f["pts"] += 3
                f["forma"].append(("G", p["fecha_local"]))
            elif gf == gc:
                f["je"] += 1
                f["pts"] += 1
                f["forma"].append(("E", p["fecha_local"]))
            else:
                f["jp"] += 1
                f["forma"].append(("P", p["fecha_local"]))

    orden = sorted(tabla.values(), key=lambda f: (-f["pts"], -(f["gf"] - f["gc"]), -f["gf"], f["equipo"]))
    for i, f in enumerate(orden, 1):
        f["pos"] = i
        f["dg"] = f["gf"] - f["gc"]
        f["forma"] = "".join(x[0] for x in sorted(f["forma"], key=lambda x: x[1])[-5:])
        f["slug"] = CANONICO[f["equipo"]]["slug"]
        f["abbr"] = CANONICO[f["equipo"]]["abbr"]
        f["color"] = CANONICO[f["equipo"]]["color"]
        f["color2"] = CANONICO[f["equipo"]]["color2"]
    return orden


def tabla_publicada() -> tuple[list[dict], list[str]]:
    """Lee la tabla que publica ESPN (para contraste) y devuelve (filas, anomalías)."""
    d = _get_json(ESPN_STANDINGS)
    filas, anomalias = [], []
    vistos = {}
    for e in d["children"][0]["standings"]["entries"]:
        nombre = _nombre(e["team"]["displayName"])
        stats = {s["name"]: s.get("value") for s in e.get("stats", [])}
        fila = {
            "equipo": nombre,
            "pts": stats.get("points"), "jj": stats.get("gamesPlayed"),
            "jg": stats.get("wins"), "je": stats.get("ties"), "jp": stats.get("losses"),
            "gf": stats.get("pointsFor"), "gc": stats.get("pointsAgainst"),
        }
        if nombre not in CANONICO:
            anomalias.append(f"fila no canónica descartada: {nombre}")
            continue
        if e["team"]["displayName"] == "Atlante":
            anomalias.append(
                "fila 'Atlante' descartada: duplica las estadísticas de Necaxa y su "
                "etiqueta corresponde a Mazatlán FC en este feed"
            )
            continue
        firma = (fila["pts"], fila["jj"], fila["jg"], fila["je"], fila["jp"], fila["gf"], fila["gc"])
        if firma in vistos:
            anomalias.append(f"fila duplicada descartada: {nombre} == {vistos[firma]}")
            continue
        vistos[firma] = nombre
        filas.append(fila)
    faltan = sorted(set(CANONICO) - {f["equipo"] for f in filas})
    if faltan:
        anomalias.append("equipos ausentes en la fuente: " + ", ".join(faltan))
    return filas, anomalias


def contraste_sportsdb() -> dict:
    try:
        d = _get_json(f"{TSDB}/eventsnextleague.php?id=4350")
        eventos = d.get("events") or []
        nombres = {_nombre(e["strHomeTeam"]) for e in eventos} | {_nombre(e["strAwayTeam"]) for e in eventos}
        raros = sorted(n for n in nombres if n not in CANONICO)
        return {"ok": True, "eventos": len(eventos), "equipos_no_canonicos": raros}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}


def asignar_jornadas(partidos: list[dict]) -> int:
    """Deriva el número de jornada desde los resultados, sin confiar en el campo `notes`.

    Cada equipo juega una vez por jornada, así que el índice de cada partido dentro
    del calendario de un equipo (ordenado por fecha) es su jornada. Los partidos cuyo
    índice supera la última jornada regular se marcan como Liguilla.
    """
    REGULAR = 17
    por_equipo: dict[str, list[dict]] = {}
    for p in partidos:
        if p["goles_local"] is None:
            continue
        por_equipo.setdefault(p["local"], []).append(p)
        por_equipo.setdefault(p["visita"], []).append(p)

    for equipo, lista in por_equipo.items():
        for i, p in enumerate(sorted(lista, key=lambda x: x["fecha_utc"]), 1):
            p.setdefault("_idx", {})[equipo] = i

    for p in partidos:
        idx = p.get("_idx", {})
        valores = [idx.get(p["local"]), idx.get(p["visita"])]
        valores = [v for v in valores if v]
        if valores:
            jornada = min(valores)
            p["jornada_num"] = jornada
            p["jornada"] = f"Jornada {jornada}"
            if jornada > REGULAR:
                p["fase"] = "liguilla"
                p["jornada"] = "Liguilla · Cuartos de final"
                p["jornada_num"] = REGULAR + 1
            else:
                p["fase"] = "regular"
        else:
            p["jornada_num"] = 0
            p["fase"] = "proximo"
        p.pop("_idx", None)
    return REGULAR


# ---------------------------------------------------------------------------
# Ejecución
# ---------------------------------------------------------------------------

def recolectar() -> dict:
    DATA.mkdir(parents=True, exist_ok=True)
    resumen = {"iniciado": datetime.now().astimezone().isoformat(timespec="seconds")}

    mapa = equipos()
    resumen["equipos_con_id"] = len(mapa)
    if len(mapa) != 18:
        journal.alert("equipos_incompletos", "espn", {"encontrados": sorted(mapa)})

    todos: dict[str, dict] = {}
    for nombre, tid in mapa.items():
        try:
            for p in calendario_equipo(tid):
                if p["local"] in CANONICO and p["visita"] in CANONICO:
                    todos.setdefault(p["id"], p)
                else:
                    journal.alert("partido_no_canonico", p["id"],
                                  {"local": p["local"], "visita": p["visita"]})
        except Exception as exc:  # noqa: BLE001
            journal.log("fetch", fuente="espn", recurso=f"schedule/{nombre}", ok=False, error=str(exc))

    # El endpoint de calendario por equipo no siempre incluye la última jornada ni las
    # fechas futuras, así que se recorre la temporada completa día por día y se deduplica
    # por id de evento. Rango: inicio de temporada hasta 20 días adelante.
    hoy = datetime.now(timezone.utc)
    inicio = datetime(2026, 7, 1, tzinfo=timezone.utc)
    fin = hoy + timedelta(days=20)
    cursor = inicio
    while cursor <= fin:
        dia = cursor.strftime("%Y%m%d")
        cursor += timedelta(days=1)
        try:
            d = _get_json(ESPN_SCOREBOARD.format(d=dia))
            for e in d.get("events", []):
                c = e["competitions"][0]
                local = visita = None
                for comp in c["competitors"]:
                    score = comp.get("score")
                    if isinstance(score, dict):
                        score = score.get("displayValue")
                    entrada = {"equipo": _nombre(comp["team"]["displayName"]),
                               "marcador": int(score) if score not in (None, "") else None,
                               "local": comp.get("homeAway") == "home"}
                    if entrada["local"]:
                        local = entrada
                    else:
                        visita = entrada
                if not local or not visita or local["equipo"] not in CANONICO or visita["equipo"] not in CANONICO:
                    continue
                todos[e["id"]] = {
                    "id": e["id"], "fecha_utc": e["date"], "fecha_local": _iso_a_local(e["date"]),
                    "horas": _horas_mundo(e["date"]),
                    "local": local["equipo"], "visita": visita["equipo"],
                    "goles_local": local["marcador"], "goles_visita": visita["marcador"],
                    "estado": c["status"]["type"]["description"],
                    "completado": bool(c["status"]["type"].get("completed")),
                    "sede": (c.get("venue") or {}).get("fullName", ""),
                    "ciudad": (c.get("venue") or {}).get("address", {}).get("city", ""),
                    "jornada": "", "fuente": "espn",
                }
        except Exception as exc:  # noqa: BLE001
            journal.log("fetch", fuente="espn", recurso=f"scoreboard/{dia}", ok=False, error=str(exc))

    partidos = sorted(todos.values(), key=lambda p: p["fecha_utc"])
    asignar_jornadas(partidos)
    tabla = tabla_desde_resultados(todos)
    publicada, anomalias = tabla_publicada()
    contraste = contraste_sportsdb()

    # comparación tabla calculada vs publicada
    dif = []
    por_equipo = {f["equipo"]: f for f in publicada}
    for f in tabla:
        p = por_equipo.get(f["equipo"])
        if not p:
            continue
        if p["pts"] != f["pts"]:
            dif.append({"equipo": f["equipo"], "calculado": f["pts"], "publicado": p["pts"]})
    if dif:
        journal.alert("tabla_discrepancia", "espn-vs-calculo", {"diferencias": dif})

    (DATA / "standings.json").write_text(json.dumps({
        "tabla": tabla,
        "calculada_desde": "resultados crudos de los calendarios de equipo (ESPN)",
        "publicada_fuente": publicada,
        "anomalias": anomalias,
        "diferencias_pts": dif,
        "actualizado": datetime.now().astimezone().isoformat(timespec="seconds"),
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    (DATA / "fixtures.json").write_text(json.dumps({
        "partidos": partidos,
        "actualizado": datetime.now().astimezone().isoformat(timespec="seconds"),
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    (DATA / "teams.json").write_text(json.dumps({
        nombre: {**meta, "nombre": nombre, "id": mapa.get(nombre, "")}
        for nombre, meta in CANONICO.items()
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    resumen.update({
        "partidos": len(partidos),
        "completados": sum(1 for p in partidos if p["completado"]),
        "tabla": len(tabla),
        "anomalias": anomalias,
        "diferencias_pts": dif,
        "contraste_sportsdb": contraste,
        "terminado": datetime.now().astimezone().isoformat(timespec="seconds"),
    })
    (ROOT / "logs" / "last_run_sports.json").write_text(
        json.dumps(resumen, ensure_ascii=False, indent=2), encoding="utf-8")
    journal.log("sports_done", **{k: resumen[k] for k in ("partidos", "completados", "tabla")})
    return resumen


if __name__ == "__main__":
    print(json.dumps(recolectar(), ensure_ascii=False, indent=2))
