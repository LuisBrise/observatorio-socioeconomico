"""Parsers por dataset: archivos crudos → tabla de staging (sin cambiar significado)."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import polars as pl

from observatorio.staging.banxico_sie import parse_banxico_sie
from observatorio.staging.cepal import parse_cepal
from observatorio.staging.fmi_weo import parse_fmi_weo
from observatorio.staging.inegi_bie import parse_inegi_bie
from observatorio.staging.inegi_enr import parse_inegi_enr
from observatorio.staging.inegi_pm import parse_inegi_pm
from observatorio.staging.inegi_tabulados import parse_inegi_tabulados
from observatorio.staging.onu_wpp import parse_onu_wpp, parse_onu_wpp_indicadores
from observatorio.staging.pwt import parse_pwt
from observatorio.staging.rnpdno import parse_rnpdno
from observatorio.staging.sesnsp import parse_sesnsp
from observatorio.staging.shcp_deuda import parse_shcp_deuda
from observatorio.staging.vdem import parse_vdem
from observatorio.staging.wb_pip import parse_wb_pip
from observatorio.staging.wb_wdi import parse_wb_wdi
from observatorio.staging.wid import parse_wid

# Un parser devuelve (observaciones, entidades_geograficas_de_la_fuente).
Parser = Callable[[Path, str, str], tuple[pl.DataFrame, pl.DataFrame]]

PARSERS: dict[str, Parser] = {"wb_wdi": parse_wb_wdi, "fmi_weo": parse_fmi_weo,
                              "onu_wpp_prob": parse_onu_wpp, "wb_pip": parse_wb_pip,
                              "inegi_pm": parse_inegi_pm, "wid": parse_wid,
                              "cepal_pobreza": parse_cepal,
                              "inegi_homicidios": parse_inegi_tabulados,
                              "inegi_poblacion": parse_inegi_tabulados,
                              "inegi_bie_coyuntura": parse_inegi_bie,
                              "banxico_sie": parse_banxico_sie,
                              "banxico_remesas": parse_banxico_sie,
                              "banxico_fiscal": parse_banxico_sie,
                              "banxico_comercio": parse_banxico_sie,
                              "inegi_pib": parse_inegi_bie,
                              "inegi_vitales": parse_inegi_bie,
                              "inegi_enco": parse_inegi_bie,
                              "inegi_ensu": parse_inegi_bie,
                              "inegi_envipe": parse_inegi_bie,
                              "inegi_encig": parse_inegi_bie,
                              "inegi_enr": parse_inegi_enr,
                              "onu_wpp_ind": parse_onu_wpp_indicadores,
                              "shcp_deuda": parse_shcp_deuda,
                              "vdem": parse_vdem,
                              "pwt": parse_pwt,
                              "rnpdno": parse_rnpdno,
                              "sesnsp_victimas": parse_sesnsp}

STAGING_SCHEMA = {
    "dataset_id": pl.String,
    "vintage_id": pl.String,
    "source_series": pl.String,
    "source_geo": pl.String,
    "source_geo_name": pl.String,
    "source_period": pl.String,
    "value": pl.Float64,
    "source_obs_status": pl.String,
}

GEO_SCHEMA = {"source_geo": pl.String, "name": pl.String, "is_aggregate": pl.Boolean}
