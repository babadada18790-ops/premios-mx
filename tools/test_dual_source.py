#!/usr/bin/env python3
"""Prueba de la regla de doble fuente (§7.2 punto 6).

Construye tres escenarios y comprueba el resultado de `comparar_dos_fuentes`:

  1. las dos fuentes coinciden            -> publica
  2. el número adicional no coincide      -> bloquea y deja alerta
  3. el concurso no coincide              -> bloquea y deja alerta

Uso: python3 tools/test_dual_source.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "collectors"))          # para `common`
sys.path.insert(0, str(ROOT / "collectors" / "lottery"))  # para `collect` y `sources`

from collect import comparar_dos_fuentes  # noqa: E402
from common import journal  # noqa: E402

CASOS = [
    ("coinciden", {"parsed": True, "concurso": "4295", "numeros": [7, 38, 51, 52, 55, 56], "adicional": 16},
     {"concurso": "4295", "numeros": [7, 38, 51, 52, 55, 56], "adicional": 16}, True),
    ("número distinto", {"parsed": True, "concurso": "4295", "numeros": [7, 38, 51, 52, 55, 57], "adicional": 16},
     {"concurso": "4295", "numeros": [7, 38, 51, 52, 55, 56], "adicional": 16}, False),
    ("concurso distinto", {"parsed": True, "concurso": "4296", "numeros": [7, 38, 51, 52, 55, 56], "adicional": 16},
     {"concurso": "4295", "numeros": [7, 38, 51, 52, 55, 56], "adicional": 16}, False),
]


def main() -> int:
    fallos = 0
    for nombre, oficial, contraste, esperado in CASOS:
        publicar, motivo = comparar_dos_fuentes(oficial, contraste)
        estado = "OK" if publicar == esperado else "FALLA"
        if publicar != esperado:
            fallos += 1
            journal.alert("prueba_doble_fuente", nombre, {"oficial": oficial, "contraste": contraste})
        print(f"[{estado}] {nombre}: publicar={publicar} ({motivo})")
    print("\nRESULTADO:", "regla de doble fuente correcta" if fallos == 0 else f"{fallos} fallos")
    return 0 if fallos == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
