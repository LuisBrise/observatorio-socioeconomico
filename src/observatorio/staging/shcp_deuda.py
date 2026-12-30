"""Parser de los CSV de Hacienda sobre RFSP (déficit amplio) y SHRFSP (deuda amplia).

- Cada fila es un concepto y un mes, en miles de pesos. El RFSP es el flujo de cada mes (negativo =
  déficit); el SHRFSP es el saldo al cierre del mes (trimestral antes de 2014).
- Los archivos traen todos los desgloses; solo se guardan las series de `SERIES`.
- Controles: sin periodos repetidos, las partes suman el total y la unidad es la esperada.
"""

from __future__ import annotations

from pathlib import Path

import polars as pl

SERIES = {
    "rfsp.csv": "RF000000SPFC",                   # RFSP del sector público federal
    "shrfsp_deuda_amplia_actual.csv": "SHRF5000",  # saldo histórico de los RFSP
}
PARTES = {
    "RF000000SPFC": [f"RF00000{i}SPFCS" for i in range(1, 8)],  # balance público, IPAB, FONADIN…
    "SHRF5000": ["SHRF5100", "SHRF5200"],                       # interno y externo
}
TOLERANCIA = 1_000  # miles de pesos (un millón): redondeo de la fuente
MESES = {m: i for i, m in enumerate(
    ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto", "Septiembre", "Octubre",
     "Noviembre", "Diciembre"], start=1)}


def _leer(path: Path) -> pl.DataFrame:
    df = pl.read_csv(path, infer_schema=False)
    if unidades := set(df["UNIDAD_DE_MEDIDA"].unique()) - {"Miles de Pesos"}:
        raise ValueError(f"{path.name}: unidad inesperada {unidades}")
    return df.select(
        pl.col("CLAVE_DE_CONCEPTO").alias("clave"),
        (pl.col("CICLO") + "M" + pl.col("MES").replace_strict(MESES, return_dtype=pl.Int64)
         .cast(pl.String).str.zfill(2)).alias("periodo"),
        pl.col("MONTO").cast(pl.Float64).alias("valor"))


def _verificar(df: pl.DataFrame, clave: str, archivo: str) -> None:
    usadas = df.filter(pl.col("clave").is_in([clave, *PARTES[clave]]))
    if usadas.select("clave", "periodo").is_duplicated().any():
        raise ValueError(f"{archivo}: periodos repetidos")
    total = usadas.filter(pl.col("clave") == clave)
    partes = (usadas.filter(pl.col("clave") != clave).group_by("periodo")
              .agg(pl.col("valor").sum().alias("suma"), pl.len().alias("n")))
    j = total.join(partes, on="periodo", how="left")
    malos = j.filter((pl.col("n").fill_null(0) != len(PARTES[clave]))
                     | ((pl.col("valor") - pl.col("suma")).abs() > TOLERANCIA))
    if total.is_empty() or not malos.is_empty():
        raise ValueError(f"{archivo}: el total {clave} no coincide con la suma de sus partes "
                         f"({malos['periodo'].to_list()[:3]})")


def parse_shcp_deuda(raw_dir: Path, dataset_id: str, vintage: str) -> tuple[pl.DataFrame, pl.DataFrame]:
    from observatorio.staging import GEO_SCHEMA, STAGING_SCHEMA

    rows = []
    for archivo, clave in SERIES.items():
        df = _leer(raw_dir / archivo)
        _verificar(df, clave, archivo)
        for _, periodo, valor in df.filter(pl.col("clave") == clave).sort("periodo").iter_rows():
            rows.append({"dataset_id": dataset_id, "vintage_id": vintage, "source_series": clave,
                         "source_geo": "MEX", "source_geo_name": "Estados Unidos Mexicanos",
                         "source_period": periodo, "value": valor, "source_obs_status": ""})
    obs = pl.DataFrame(rows, schema=STAGING_SCHEMA)
    geos = pl.DataFrame([{"source_geo": "MEX", "name": "Estados Unidos Mexicanos", "is_aggregate": False}],
                        schema=GEO_SCHEMA)
    return obs, geos
