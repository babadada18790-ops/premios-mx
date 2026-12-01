"""Colector de la lotería: fuente oficial + fuente de contraste.

Reglas implementadas (especificación §5.3):
  1. Se consulta la fuente oficial primero; si no responde, se registra el fallo y
     se sigue con la de contraste marcando el registro como `verificado: false`.
  2. Si ambas responden y no coinciden (números o concurso), el lote completo NO se
     publica: entra en la cola de revisión manual (logs/alerts.json).
  3. Idempotencia por juego + concurso: repetir la ejecución no republica.
  4. Cada corrida escribe logs/collect.log con hora, fuente, sorteo, resultado y ms.
  5. Se guardan dos marcas de tiempo por sorteo: `hora_sorteo` y `generado_en`, para
     poder medir la promesa de "página publicada en menos de 5 minutos".

Uso:
    python3 collectors/lottery/collect.py            # corrida normal
    python3 collectors/lottery/collect.py --offline  # solo contraste (sin oficial)
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[0]))

from common import journal  # noqa: E402
from pinned import aplicar_pins  # noqa: E402
from sources import crosscheck, official  # noqa: E402

DATA = ROOT / "data" / "lottery"
JUEGOS = ["melate", "revancha", "revanchita", "melate_retro", "chispazo", "tris", "gana_gato"]

# Hora oficial de cada sorteo en America/Mexico_City (documentada, se revalida en vivo)
HORARIOS = {
    "melate": ["21:00"],
    "revancha": ["21:00"],
    "revanchita": ["21:00"],
    "melate_retro": ["21:00"],
    "chispazo": ["15:00", "21:00"],
    "tris": ["13:00", "15:00", "17:00", "19:00", "21:00"],
    "gana_gato": ["21:00"],
}

# Hora oficial según la edición (Chispazo y Tris tienen varias por día). La
# página de contraste trae la edición en el título de cada fila pero no la
# hora por sorteo. MX1: el código anterior asignaba siempre HORARIOS[0] a
# todos los sorteos del día, así que los Clásico de las 21:00 quedaban con
# hora 15:00; y como la fusión nunca sobrescribe una edición ya guardada, la
# etiqueta errónea ("Clásico" en un De las Tres) quedaba fijada para siempre.
HORA_POR_EDICION = (
    ("mediodía", "13:00"),
    ("de las tres", "15:00"),
    ("extra", "17:00"),
    ("de las siete", "19:00"),
    ("clásico", "21:00"),
)


def hora_por_edicion(edicion: str) -> str:
    """'Tris Clásico' -> '21:00'; '' si la edición no dice la hora."""
    texto = (edicion or "").strip().lower()
    for clave, hora in HORA_POR_EDICION:
        if clave in texto:
            return hora
    return ""


def hora_del_dia(juego: str, lista: list[dict], concurso) -> str:
    """Hora oficial de un sorteo del día.

    Posición ante todo: el k-ésimo sorteo del día (por concurso ascendente) es
    el k-ésimo horario oficial — no depende del título de la fila, que ya se
    demostró frágil (MX1: 5 De las Tres etiquetados "Clásico", 26–30/11).
    La edición solo decide cuando el día viene incompleto (menos sorteos
    listados que horarios: falta un sorteo anterior y la posición mentiría).
    """
    horarios = HORARIOS.get(juego, ["21:00"])
    ordenados = sorted(lista, key=lambda x: int(x.get("concurso") or 0))
    hora_pos = horarios[0]
    for k, d in enumerate(ordenados):
        if str(d.get("concurso")) == str(concurso):
            hora_pos = horarios[min(k, len(horarios) - 1)]
            break
    hora_ed = ""
    for d in lista:
        if str(d.get("concurso")) == str(concurso):
            hora_ed = hora_por_edicion(d.get("edicion") or "")
            break
    if hora_ed and hora_ed != hora_pos:
        if len(lista) < len(horarios):
            journal.log("hora", juego=juego, concurso=str(concurso),
                        nota="día incompleto: la edición manda sobre la posición",
                        por_edicion=hora_ed, por_posicion=hora_pos)
            return hora_ed
        journal.log("hora", juego=juego, concurso=str(concurso),
                    nota="edición y posición discrepan: manda la posición",
                    por_edicion=hora_ed, por_posicion=hora_pos)
    return hora_pos


def comparar_dos_fuentes(oficial: dict, contraste: dict) -> tuple[bool, str]:
    """Regla de publicación: las dos fuentes deben coincidir en concurso y números.

    Devuelve (publicar, motivo). Si no coinciden, el lote completo se bloquea y entra
    a la cola de revisión manual: nunca se sobrescribe una fuente con la otra.
    """
    if not oficial or not oficial.get("parsed"):
        return True, "sin fuente oficial disponible en este host (ver D1): se publica marcado como no verificado"
    if str(oficial.get("concurso")) != str(contraste.get("concurso")):
        return False, "concurso distinto entre fuentes"
    a = list(oficial.get("numeros") or [])
    b = list(contraste.get("numeros") or [])
    if a[:len(b)] != b[:len(a)]:
        return False, "números distintos entre fuentes"
    return True, "coinciden"


def _write(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _cargar_historial(juego: str) -> list[dict]:
    path = DATA / "historial" / f"{juego}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return []


def _fusionar(historial: list[dict], nuevos: list[dict], juego: str) -> list[dict]:
    por_concurso = {str(d["concurso"]): d for d in historial}
    for d in nuevos:
        clave = str(d["concurso"])
        if clave not in por_concurso:
            por_concurso[clave] = d
        else:
            # conserva el registro existente pero refresca fecha/números si venían vacíos
            actual = por_concurso[clave]
            for campo in ("fecha", "numeros", "adicional", "bolsa", "edicion", "premios_detalle"):
                if not actual.get(campo) and d.get(campo):
                    actual[campo] = d[campo]
    def orden(d):
        try:
            return int(d["concurso"])
        except (KeyError, ValueError):
            return 0
    # Fechas corregidas a mano (data/lottery/fechas_corregidas.json): la fuente
    # trae fechas erroneas y la fusion nunca debe reponerlas (ver pinned.py).
    return aplicar_pins(sorted(por_concurso.values(), key=orden, reverse=True), juego)


def recolectar(offline: bool = False) -> dict:
    t_inicio = time.time()
    resumen = {"iniciado": datetime.now().astimezone().isoformat(timespec="seconds"),
               "fuentes": {}, "juegos": {}, "publicados": 0, "bloqueados": 0}

    # --- fuente de contraste (siempre disponible en este entorno) ---
    try:
        t0 = time.time()
        hoy = crosscheck.fetch_hoy()
        resumen["fuentes"]["contraste_hoy"] = {
            "ok": True, "juegos": {k: len(v) for k, v in hoy.items()},
            "ms": int((time.time() - t0) * 1000),
        }
        journal.log("fetch", fuente="contraste", recurso="/hoy", ok=True,
                    juegos=len(hoy), ms=resumen["fuentes"]["contraste_hoy"]["ms"])
    except Exception as exc:  # noqa: BLE001
        hoy = {}
        resumen["fuentes"]["contraste_hoy"] = {"ok": False, "error": str(exc)}
        journal.log("fetch", fuente="contraste", recurso="/hoy", ok=False, error=str(exc))

    # --- fuente oficial ---
    oficial = {}
    if not offline:
        for juego in JUEGOS:
            url, html, error = official.fetch_resultados(juego)
            if url:
                parseado = official.parse_resultados(html, juego)
                oficial[juego] = parseado
                journal.log("fetch", fuente="oficial", juego=juego, url=url, ok=parseado["parsed"])
            else:
                journal.log("fetch", fuente="oficial", juego=juego, ok=False, error=error)
        resumen["fuentes"]["oficial"] = {
            "ok": bool(oficial),
            "juegos_ok": sorted(oficial),
            "nota": "si está vacío, el host actual no alcanza *.gob.mx (ver D1 §2)",
        }
        if not oficial:
            journal.alert("fuente_caida", "oficial", {
                "detalle": "el sitio oficial no respondió desde este host",
                "accion": "ejecutar el colector desde Cloudflare Worker / GitHub Actions / VPS",
            })

    # --- comparación y publicación ---
    for juego in JUEGOS:
        lista = hoy.get(juego, [])
        if not lista:
            continue
        if juego in oficial:
            a, b = oficial[juego], lista[0]
            publicar, motivo = comparar_dos_fuentes(a, b)
            if not publicar:
                resumen["bloqueados"] += 1
                journal.alert("discrepancia", f"{juego}:{b['concurso']}", {
                    "motivo": motivo,
                    "oficial": {k: a.get(k) for k in ("concurso", "numeros", "adicional")},
                    "contraste": {k: b.get(k) for k in ("concurso", "numeros", "adicional")},
                    "accion": "lote no publicado; revisar a mano antes de publicar",
                })
                continue

        historial = _cargar_historial(juego)
        for d in lista:
            if not d.get("hora_sorteo"):
                d["hora_sorteo"] = hora_del_dia(juego, lista, d.get("concurso"))
                d["zona"] = "America/Mexico_City"
            d["generado_en"] = datetime.now().astimezone().isoformat(timespec="seconds")
            d["verificado"] = juego in oficial and oficial.get(juego, {}).get("parsed", False)
            d["fuentes"] = ["oficial", "contraste"] if d["verificado"] else ["contraste"]
            # Gana Gato (P1-9): la pagina de hoy no trae la tabla de premios por
            # sorteo; se lee de la pagina individual del sorteo. Si falla, el
            # sorteo se publica igual con sus 8 numeros y la tabla se rellena
            # despues con backfill_gana_gato.py (nunca bloquea la publicacion).
            if juego == "gana_gato" and not d.get("premios_detalle"):
                try:
                    detalle = crosscheck.fetch_sorteo("gana_gato", d["concurso"])
                    if list(detalle.get("numeros") or []) == list(d.get("numeros") or []):
                        d["premios_detalle"] = detalle["premios_detalle"]
                    else:
                        journal.log("fetch", fuente="contraste",
                                    recurso=f"/gana_gato/sorteo/{d['concurso']}", ok=False,
                                    error="numeros distintos entre /hoy y la pagina del sorteo")
                except Exception as exc:  # noqa: BLE001
                    journal.log("fetch", fuente="contraste",
                                recurso=f"/gana_gato/sorteo/{d['concurso']}", ok=False,
                                error=str(exc))

        # La cifra que trae la tarjeta de /hoy es la bolsa que pasa al sorteo
        # SIGUIENTE (la que se ofrece en el próximo sorteo), no la que se jugaba en
        # el que acaba de salir. Se guarda como bolsa_siguiente con su destino para
        # que la serie no quede corrida un sorteo entero (ver backfill_bolsas.py).
        for d in lista:
            valor = (d.pop("bolsa", "") or "").strip()
            if not valor:
                continue
            d["bolsa_siguiente"] = valor
            try:
                d["bolsa_siguiente_concurso"] = str(int(d["concurso"]) + 1)
            except (KeyError, ValueError):
                pass

        actualizado = _fusionar(historial, lista, juego)
        # La bolsa que se jugaba en el sorteo N es la que la fuente publicó junto al
        # N-1. Se deriva del propio archivo, sin estimar: si el sorteo anterior no
        # dejó cifra, el campo se queda vacío y la página no muestra monto.
        por_numero = {}
        for registro in actualizado:
            try:
                por_numero[int(registro["concurso"])] = registro
            except (KeyError, ValueError):
                continue
        for registro in actualizado:
            try:
                numero = int(registro["concurso"])
            except (KeyError, ValueError):
                continue
            if registro.get("bolsa"):
                continue
            anterior = por_numero.get(numero - 1)
            if anterior and (anterior.get("bolsa_siguiente") or "").strip():
                registro["bolsa"] = anterior["bolsa_siguiente"]
        # los sellos de tiempo del sorteo recién recolectado deben quedar en el registro
        # que se publica, aunque ese concurso ya existiera en el histórico
        for nuevo in lista:
            for registro in actualizado:
                if str(registro["concurso"]) == str(nuevo["concurso"]):
                    for campo in ("hora_sorteo", "zona", "generado_en", "verificado", "fuentes"):
                        registro[campo] = nuevo.get(campo, registro.get(campo))
        _write(DATA / "historial" / f"{juego}.json", actualizado)
        _write(DATA / "actual" / f"{juego}.json", actualizado[0] if actualizado else {})

        nuevo = actualizado[0]
        if journal.is_new(juego, nuevo["concurso"]):
            journal.mark_published(juego, nuevo["concurso"])
            resumen["publicados"] += 1
            resumen["juegos"][juego] = nuevo["concurso"]

    # --- tabla de premios (por juego, si el agregador la publica) ---
    for juego in ("melate", "melate_retro", "revancha", "revanchita", "chispazo", "tris", "gana_gato"):
        try:
            filas = crosscheck.fetch_premios(juego)
            if filas:
                _write(DATA / "premios" / f"{juego}.json", filas)
                journal.log("fetch", fuente="contraste", recurso=f"/{juego}/premios", ok=True,
                            filas=len(filas))
        except Exception as exc:  # noqa: BLE001
            journal.log("fetch", fuente="contraste", recurso=f"/{juego}/premios", ok=False,
                        error=str(exc))

    resumen["terminado"] = datetime.now().astimezone().isoformat(timespec="seconds")
    resumen["duracion_segundos"] = round(time.time() - t_inicio, 2)
    _write(ROOT / "logs" / "last_run.json", resumen)
    return resumen


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true", help="omite la fuente oficial")
    args = ap.parse_args()
    print(json.dumps(recolectar(offline=args.offline), ensure_ascii=False, indent=2))
