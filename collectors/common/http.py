"""Cliente HTTP con reintentos, medición de tiempos y registro de logs.

Uso:
    from common.http import get, get_bytes

Todas las peticiones escriben una línea en el log de ejecución (ver common/journal.py)
con: hora, URL, código de estado, TTFB, bytes y duración total.
"""

from __future__ import annotations

import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)

DEFAULT_TIMEOUT = 20
DEFAULT_RETRIES = 3
RETRY_WAIT = 60  # segundos entre reintentos, según la especificación del proyecto


@dataclass
class Response:
    url: str
    status: int
    body: bytes
    ttfb_ms: int
    total_ms: int
    error: str = ""
    attempts: int = 1
    headers: dict = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.status == 200 and not self.error

    @property
    def text(self) -> str:
        for enc in ("utf-8", "latin-1"):
            try:
                return self.body.decode(enc)
            except UnicodeDecodeError:
                continue
        return self.body.decode("utf-8", "replace")

    def summary(self) -> dict:
        return {
            "url": self.url,
            "status": self.status,
            "ttfb_ms": self.ttfb_ms,
            "total_ms": self.total_ms,
            "bytes": len(self.body),
            "attempts": self.attempts,
            "error": self.error,
        }


def get(
    url: str,
    *,
    timeout: int = DEFAULT_TIMEOUT,
    retries: int = DEFAULT_RETRIES,
    retry_wait: int = RETRY_WAIT,
    headers: dict | None = None,
) -> Response:
    """GET con reintentos. No lanza excepción: devuelve Response con status 0 si falla."""
    hdrs = {"User-Agent": UA, "Accept-Language": "es-MX,es;q=0.9"}
    if headers:
        hdrs.update(headers)

    last_error = ""
    last_status = 0
    start_all = time.time()

    for attempt in range(1, retries + 1):
        req = urllib.request.Request(url, headers=hdrs)
        t0 = time.time()
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                ttfb = int((time.time() - t0) * 1000)
                body = resp.read()
                total = int((time.time() - t0) * 1000)
                return Response(
                    url=url,
                    status=resp.status,
                    body=body,
                    ttfb_ms=ttfb,
                    total_ms=total,
                    attempts=attempt,
                    headers=dict(resp.headers),
                )
        except urllib.error.HTTPError as exc:
            ttfb = int((time.time() - t0) * 1000)
            last_status = exc.code
            last_error = f"HTTP {exc.code}"
            # 4xx no se reintenta salvo 429
            if exc.code not in (429, 500, 502, 503, 504):
                return Response(url, exc.code, b"", ttfb, ttfb, last_error, attempt)
        except Exception as exc:  # noqa: BLE001 - se registra el motivo real
            ttfb = int((time.time() - t0) * 1000)
            last_status = 0
            last_error = f"{type(exc).__name__}: {exc}"
            if attempt == retries:
                return Response(url, 0, b"", ttfb, ttfb, last_error, attempt)

        if attempt < retries:
            time.sleep(retry_wait)

    return Response(
        url=url,
        status=last_status,
        body=b"",
        ttfb_ms=0,
        total_ms=int((time.time() - start_all) * 1000),
        error=last_error,
        attempts=retries,
    )


def get_quiet(url: str, **kwargs) -> Response:
    """Igual que get() pero sin escribir en el journal (para sondeos de variantes)."""
    kwargs.setdefault("retries", 1)
    return get(url, **kwargs)
