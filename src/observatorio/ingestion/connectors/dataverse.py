"""Conector de repositorios Dataverse (p. ej., dataverse.nl, donde se publica la Penn World Table).

Guarda la ficha del conjunto, que declara la versión y sus archivos, y descarga los que pide el catálogo con
su nombre original. `acceso.endpoint` es la ficha; `archivos`, las direcciones de descarga (terminan en el
número de archivo). Un archivo que ya no esté en la ficha, o que cambie de tamaño, es un error y no se guarda.
"""

from __future__ import annotations

import json

import httpx

from observatorio.catalog.models import Dataset
from observatorio.ingestion import http
from observatorio.ingestion.base import FetchResult, RawFile


class Dataverse:
    name = "dataverse"

    def __init__(self, client: httpx.Client | None = None):
        self.client = client or http.make_client(timeout=300)

    def fetch(self, dataset: Dataset) -> FetchResult:
        ficha_url = str(dataset.acceso.endpoint)
        ficha = http.get(self.client, ficha_url)
        version = json.loads(ficha.content)["data"]["latestVersion"]
        archivos = {str(f["dataFile"]["id"]): f["dataFile"] for f in version["files"]}
        files = [RawFile("ficha.json", ficha.content, ficha_url, content_type="application/json")]
        for url in dataset.archivos:
            numero = url.rstrip("/").rsplit("/", 1)[-1]
            if numero not in archivos:
                raise ValueError(f"{url}: el archivo no está en la versión vigente del conjunto")
            meta = archivos[numero]
            resp = http.get(self.client, url)
            if len(resp.content) != meta["filesize"]:
                raise ValueError(f"{url}: {len(resp.content)} bytes y la ficha declara {meta['filesize']}")
            files.append(RawFile(meta["filename"], resp.content, url,
                                 content_type=meta.get("contentType", "")))
        return FetchResult(files=files, source_declared_version=(
            f"{version['versionNumber']}.{version['versionMinorNumber']} ({version['releaseTime'][:10]})"))
