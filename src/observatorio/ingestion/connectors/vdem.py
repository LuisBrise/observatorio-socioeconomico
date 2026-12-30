"""Conector de V-Dem: base país-año del paquete oficial `vdemdata` del Instituto V-Dem (GitHub).

Descarga el archivo de datos y la ficha del paquete, que declara la versión (p. ej., 16.0). Cuando el
instituto publique la versión siguiente, la dirección es la misma y cambia el contenido: se guarda como
una versión cruda nueva y no se mezcla con la anterior.
"""

from __future__ import annotations

import re
from pathlib import PurePosixPath
from urllib.parse import urlparse

import httpx

from observatorio.catalog.models import Dataset
from observatorio.ingestion import http
from observatorio.ingestion.base import FetchResult, RawFile

GZIP = b"\x1f\x8b"


class VDem:
    name = "vdem"

    def __init__(self, client: httpx.Client | None = None):
        self.client = client or http.make_client(timeout=600)

    def fetch(self, dataset: Dataset) -> FetchResult:
        files, version = [], None
        for url in dataset.archivos:
            resp = http.get(self.client, url)
            nombre = PurePosixPath(urlparse(url).path).name
            if nombre == "DESCRIPTION":
                m = re.search(r"^Version:\s*(\S+)", resp.text, flags=re.MULTILINE)
                if not m:
                    raise ValueError(f"{url}: la ficha del paquete no declara su versión")
                version = m[1]
            elif not resp.content.startswith(GZIP):
                raise ValueError(f"{url}: la respuesta no es un archivo RData ({resp.content[:60]!r})")
            files.append(RawFile(nombre, resp.content, url,
                                 content_type=resp.headers.get("content-type", "")))
        return FetchResult(files=files, source_declared_version=version)
