"""Parser de la API del SIE de Banxico (`sie_{id}.json`).

- Series mensuales: código del SIE tal cual, periodo `AAAAMmm`.
- Series diarias declaradas en `FIN_DE_MES`: se toma el último valor de cada mes, con el código
  `{id}.fin_de_mes`. Sirve para tasas de política, que son constantes entre decisiones. El mes en
  curso se marca "P" porque aún puede cambiar; el dato diario completo queda en el archivo crudo.
- Se omiten las fechas sin dato ("N/E") y los ceros de las series de tipo de cambio: Banxico rellena
  con 0.0000 los meses anteriores al inicio del FIX (enero a octubre de 1991).
"""

from __future__ import annotations

import json
from calendar import monthrange
from pathlib import Path

import polars as pl

FIN_DE_MES = {"SF61745"}
CERO_ES_VACIO = {"SF17908"}


def parse_banxico_sie(raw_dir: Path, dataset_id: str, vintage: str) -> tuple[pl.DataFrame, pl.DataFrame]:
    from observatorio.staging import GEO_SCHEMA, STAGING_SCHEMA

    rows = []
    for path in sorted(raw_dir.glob("sie_*.json")):
        serie = json.loads(path.read_text(encoding="utf-8"))["bmx"]["series"][0]
        codigo, fin_de_mes = serie["idSerie"], serie["idSerie"] in FIN_DE_MES
        meses: dict[str, tuple[int, float]] = {}
        for obs in serie["datos"]:
            if obs["dato"] in ("N/E", ""):
                continue
            valor = float(obs["dato"].replace(",", ""))
            if valor == 0 and codigo in CERO_ES_VACIO:
                continue
            dia, mes, anio = (int(x) for x in obs["fecha"].split("/"))
            periodo = f"{anio}M{mes:02d}"
            if not fin_de_mes and periodo in meses:
                raise ValueError(f"{path.name}: más de un dato en {periodo}; la serie no es mensual")
            if periodo not in meses or dia > meses[periodo][0]:
                meses[periodo] = (dia, valor)
        for periodo, (dia, valor) in meses.items():
            abierto = fin_de_mes and dia < monthrange(int(periodo[:4]), int(periodo[5:]))[1]
            rows.append({"dataset_id": dataset_id, "vintage_id": vintage,
                         "source_series": f"{codigo}.fin_de_mes" if fin_de_mes else codigo,
                         "source_geo": "MEX", "source_geo_name": "México", "source_period": periodo,
                         "value": valor, "source_obs_status": "P" if abierto else ""})
    obs = pl.DataFrame(rows, schema=STAGING_SCHEMA)
    geos = pl.DataFrame([{"source_geo": "MEX", "name": "México", "is_aggregate": False}], schema=GEO_SCHEMA)
    return obs, geos
