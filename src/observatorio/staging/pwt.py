"""Parser de la Penn World Table (Excel, hoja `Data`): una fila por país y año.

Solo se extraen las variables de `VARIABLES`; el archivo crudo conserva todas.
"""

from __future__ import annotations

from pathlib import Path

import fastexcel
import polars as pl

VARIABLES = ("rgdpna", "emp")


def parse_pwt(raw_dir: Path, dataset_id: str, vintage: str) -> tuple[pl.DataFrame, pl.DataFrame]:
    from observatorio.staging import GEO_SCHEMA, STAGING_SCHEMA

    libros = sorted(raw_dir.glob("pwt*.xlsx"))
    if len(libros) != 1:
        raise ValueError(f"PWT: se esperaba un libro de Excel y hay {len(libros)}")
    df = fastexcel.read_excel(libros[0]).load_sheet("Data", schema_sample_rows=None).to_polars()
    requeridas = ["countrycode", "country", "year", *VARIABLES]
    if faltan := [c for c in requeridas if c not in df.columns]:
        raise ValueError(f"PWT: faltan columnas {faltan}")
    df = df.select("countrycode", "country", pl.col("year").cast(pl.Int32),
                   *(pl.col(v).cast(pl.Float64) for v in VARIABLES))
    if df.select("countrycode", "year").is_duplicated().any():
        raise ValueError("PWT: hay países con más de una fila en el mismo año")
    obs = (df.unpivot(VARIABLES, index=["countrycode", "country", "year"], variable_name="source_series",
                      value_name="value")
           .select(pl.lit(dataset_id).alias("dataset_id"), pl.lit(vintage).alias("vintage_id"),
                   "source_series", pl.col("countrycode").alias("source_geo"),
                   pl.col("country").alias("source_geo_name"),
                   pl.col("year").cast(pl.String).alias("source_period"), "value",
                   pl.lit("").alias("source_obs_status")).cast(STAGING_SCHEMA))
    geos = (df.unique("countrycode").sort("countrycode")
            .select(pl.col("countrycode").alias("source_geo"), pl.col("country").alias("name"),
                    pl.lit(False).alias("is_aggregate")).cast(GEO_SCHEMA))
    return obs, geos
