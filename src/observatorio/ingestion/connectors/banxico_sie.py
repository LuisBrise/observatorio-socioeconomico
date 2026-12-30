"""Conector de la API del Sistema de Información Económica (SIE) de Banxico, con token.

Cada entrada de `dataset.archivos` es el identificador de una serie del SIE. Se guarda la respuesta
completa de la API con toda la historia (`sie_{id}.json`).

El token va en el encabezado `Bmx-Token`, no en la URL. No se siguen redirecciones: el encabezado se
reenviaría al servidor de destino.
"""

from __future__ import annotations

import os
from datetime import datetime

import httpx

from observatorio.catalog.models import Dataset
from observatorio.ingestion import http
from observatorio.ingestion.base import FetchResult, RawFile

BASE = "https://www.banxico.org.mx/SieAPIRest/service/v1/series"


class BanxicoSIE:
    name = "banxico_sie"

    def __init__(self, client: httpx.Client | None = None, token: str | None = None):
        self.client = client or http.make_client(timeout=120)
        self.client.follow_redirects = False
        self.token = token or os.environ.get("BANXICO_TOKEN", "")

    def fetch(self, dataset: Dataset) -> FetchResult:
        if not self.token:
            raise RuntimeError("Falta BANXICO_TOKEN (ver docs/guias/tokens-api.md)")
        files, ultimas = [], []
        for serie in dataset.archivos:
            url = f"{BASE}/{serie}/datos"
            resp = http.get(self.client, url, headers={"Bmx-Token": self.token})
            series = resp.json().get("bmx", {}).get("series") or []
            if len(series) != 1 or not series[0].get("datos"):
                raise ValueError(f"Banxico SIE {serie}: respuesta sin datos")
            ultimas.append(datetime.strptime(series[0]["datos"][-1]["fecha"], "%d/%m/%Y").date())
            files.append(RawFile(f"sie_{serie}.json", resp.content, url,
                                 content_type=resp.headers.get("content-type", "")))
        return FetchResult(files=files, source_declared_version=max(ultimas).isoformat())
