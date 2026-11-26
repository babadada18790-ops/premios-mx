"""Descarga una Mascarilla oficial pasando por el Worker de Cloudflare.

El colector no alcanza *.gob.mx desde esta máquina (CONNECT 502). El Worker
`workers/mascarillas-proxy` hace la petición desde la red de Cloudflare y este
script guarda el PDF que devuelve.

Uso:
    python3 collectors/lottery/fetch_mascarilla_worker.py \
        --worker https://premiosmx-oficial.TU-USUARIO.workers.dev \
        --fecha 2026-11-24

Guarda el PDF en data/lottery/mascarillas/resultados-YYYY-MM-DD.pdf.
Si el PDF no llega, no escribe nada y termina con código 1 (nunca deja un
archivo vacío que luego se confunda con datos buenos).
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DESTINO = ROOT / "data" / "lottery" / "mascarillas"

HOSTS = ["www.pronosticos.gob.mx", "www.loterianacional.gob.mx"]
PLANTILLA = "Documentos/juegos/Concursosysorteos/Mascarillas/resultados {iso}.pdf"


def bajar(worker: str, host: str, ruta: str) -> tuple[int, bytes, str]:
    url = f"{worker.rstrip('/')}/pdf?" + urllib.parse.urlencode({"host": host, "path": ruta})
    try:
        with urllib.request.urlopen(url, timeout=120) as resp:
            return resp.status, resp.read(), resp.headers.get("content-type", "")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()[:400], exc.headers.get("content-type", "")
    except Exception as exc:  # noqa: BLE001
        return 0, str(exc).encode(), ""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--worker", required=True, help="URL base del Worker desplegado")
    ap.add_argument("--fecha", default=date.today().isoformat())
    args = ap.parse_args()

    fecha = date.fromisoformat(args.fecha)
    iso = fecha.isoformat()
    marca = fecha.strftime("%d%m%Y") + "000000"
    intentos = []

    for host in HOSTS:
        ruta = "/" + PLANTILLA.format(iso=iso)
        for sufijo in (f"?v={marca}", ""):
            estado, cuerpo, tipo = bajar(args.worker, host, ruta + sufijo)
            intentos.append({"host": host, "path": ruta + sufijo, "status": estado,
                             "tipo": tipo, "bytes": len(cuerpo)})
            if estado == 200 and cuerpo[:4] == b"%PDF":
                DESTINO.mkdir(parents=True, exist_ok=True)
                salida = DESTINO / f"resultados-{iso}.pdf"
                salida.write_bytes(cuerpo)
                print(json.dumps({"ok": True, "archivo": str(salida), "intentos": intentos},
                                 ensure_ascii=False, indent=2))
                return 0

    print(json.dumps({"ok": False, "intentos": intentos,
                      "nota": "Ninguna variante devolvió un PDF. Revisa el estado HTTP del Worker."},
                     ensure_ascii=False, indent=2))
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
