"""Conector de los datos abiertos de Estadísticas Oportunas de Finanzas Públicas (Hacienda).

El servidor de Hacienda envía un certificado intermedio que no corresponde al suyo, así que un cliente
estándar no puede validarlo (los navegadores descargan solos el correcto). Aquí se agregan los
intermedios oficiales de Let's Encrypt: la verificación sigue completa, hasta una raíz del sistema.
"""

from __future__ import annotations

import ssl
from email.utils import parsedate_to_datetime
from pathlib import Path, PurePosixPath
from urllib.parse import urlparse

import httpx

from observatorio.catalog.models import Dataset
from observatorio.ingestion import http
from observatorio.ingestion.base import FetchResult, RawFile

INTERMEDIOS = Path(__file__).parent.parent / "certs" / "letsencrypt-gen-y.pem"


def contexto_tls() -> ssl.SSLContext:
    ctx = httpx.create_ssl_context()
    ctx.load_verify_locations(cafile=str(INTERMEDIOS))
    # Los intermedios solo ayudan a armar la cadena; la confianza sigue exigiendo una raíz conocida.
    ctx.verify_flags &= ~ssl.VERIFY_X509_PARTIAL_CHAIN
    return ctx


class SHCP:
    name = "shcp_eopf"

    def __init__(self, client: httpx.Client | None = None):
        self.client = client or http.make_client(timeout=300, verify=contexto_tls())

    def fetch(self, dataset: Dataset) -> FetchResult:
        files, fechas = [], []
        for url in dataset.archivos:
            resp = http.get(self.client, url)
            if not resp.content.startswith((b"CICLO,MES,", b"\xef\xbb\xbfCICLO,MES,")):
                raise ValueError(f"{url}: la respuesta no es el CSV esperado ({resp.content[:80]!r})")
            if modificado := resp.headers.get("last-modified"):
                fechas.append(parsedate_to_datetime(modificado).date().isoformat())
            files.append(RawFile(PurePosixPath(urlparse(url).path).name, resp.content, url,
                                 content_type=resp.headers.get("content-type", "")))
        return FetchResult(files=files, source_declared_version=max(fechas, default=None))
