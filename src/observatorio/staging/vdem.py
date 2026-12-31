"""Parser de V-Dem (país-año): índices con sus límites, componentes y clasificación de régimen.

- Solo se extraen las variables de `INDICES` y `OTRAS`, desde `DESDE`; el archivo crudo conserva todo.
- Cada índice trae `_codelow` y `_codehigh` (intervalo de credibilidad de 68 %). Se exige que contengan a la
  estimación: si no, la versión cambió de formato o está dañada.
- V-Dem codifica territorios y Estados que no equivalen a un país actual (`PROPIAS`): se marcan como
  agregados de la fuente para que nunca entren en grupos de países.
"""

from __future__ import annotations

from pathlib import Path

import polars as pl
import pyreadr

DESDE = 1970
INDICES = ("v2x_polyarchy", "v2x_libdem", "v2xel_frefair", "v2x_frassoc_thick", "v2x_freexp_altinf",
           "v2xcl_rol", "v2x_jucon", "v2xlg_legcon", "v2x_corr")
OTRAS = ("v2x_suffr", "v2x_elecoff", "v2x_regime", "v2x_regime_amb")
# PSE = Cisjordania y PSG = Gaza en V-Dem; Somalilandia, Zanzíbar; Alemania Oriental, Vietnam y Yemen del Sur.
PROPIAS = {"PSE", "PSG", "SML", "ZZB", "DDR", "VDR", "YMD"}
TOLERANCIA = 0.0015  # los valores vienen redondeados a tres decimales


def _verificar(df: pl.DataFrame) -> None:
    if df.select("country_text_id", "year").is_duplicated().any():
        raise ValueError("V-Dem: hay países con más de una fila en el mismo año")
    for v in INDICES:
        malos = df.filter((pl.col(v) < pl.col(f"{v}_codelow") - TOLERANCIA)
                          | (pl.col(v) > pl.col(f"{v}_codehigh") + TOLERANCIA)
                          | (pl.col(v).is_null() != pl.col(f"{v}_codelow").is_null())
                          | (pl.col(v).is_null() != pl.col(f"{v}_codehigh").is_null()))
        if malos.height:
            f = malos.row(0, named=True)
            raise ValueError(f"V-Dem: {v} queda fuera de su intervalo en {malos.height} casos "
                             f"(p. ej., {f['country_text_id']} {f['year']})")


def parse_vdem(raw_dir: Path, dataset_id: str, vintage: str) -> tuple[pl.DataFrame, pl.DataFrame]:
    from observatorio.staging import GEO_SCHEMA, STAGING_SCHEMA

    crudo = pyreadr.read_r(str(raw_dir / "vdem.RData"), use_objects=["vdem"],
                           output_format="polars")["vdem"]
    columnas = [c for v in INDICES for c in (v, f"{v}_codelow", f"{v}_codehigh")] + list(OTRAS)
    requeridas = ["country_text_id", "country_name", "year", *columnas]
    if faltan := [c for c in requeridas if c not in crudo.columns]:
        raise ValueError(f"V-Dem: faltan columnas {faltan}")
    df = (crudo.select("country_text_id", "country_name", pl.col("year").cast(pl.Int32), *columnas)
          .filter(pl.col("year") >= DESDE))
    _verificar(df)
    obs = (df.unpivot(columnas, index=["country_text_id", "country_name", "year"],
                      variable_name="source_series", value_name="value")
           .select(pl.lit(dataset_id).alias("dataset_id"),
                   pl.lit(vintage).alias("vintage_id"),
                   "source_series", pl.col("country_text_id").alias("source_geo"),
                   pl.col("country_name").alias("source_geo_name"),
                   pl.col("year").cast(pl.String).alias("source_period"), "value",
                   pl.lit("").alias("source_obs_status")).cast(STAGING_SCHEMA))
    geos = (df.sort("year").unique("country_text_id", keep="last")
            .select(pl.col("country_text_id").alias("source_geo"), pl.col("country_name").alias("name"),
                    pl.col("country_text_id").is_in(list(PROPIAS)).alias("is_aggregate")).cast(GEO_SCHEMA))
    return obs, geos
