"""Percepción en D2: comparación cerca/lejos, máximos, trimestres en las tarjetas y tasas como porcentaje."""

from __future__ import annotations

from datetime import date

import polars as pl
import pytest

from observatorio.catalog import load_catalog
from observatorio.paths import default_paths
from observatorio.transform import get_transform
from observatorio.viz_data.d2 import SECCIONES, _contexto, _mes
from observatorio.viz_data.d2_percepcion import comparar_pares, resumen_maximo


def _serie(datos: dict[str, float], ultimo: str = "A") -> pl.DataFrame:
    def inicio(p: str) -> date:
        y, _, m = p.partition("-")
        return date(int(y), (int(m[1]) - 1) * 3 + 1 if m.startswith("Q") else int(m or 1), 1)

    n = len(datos)
    return pl.DataFrame({
        "geo_id": ["MEX"] * n, "period": list(datos), "period_start": [inicio(p) for p in datos],
        "value": list(datos.values()), "obs_status": ["A"] * (n - 1) + [ultimo]})


def test_comparar_pares_cuenta_solo_periodos_comunes():
    cerca = _serie({"2020-01": 50.0, "2020-02": 48.0, "2020-03": 40.0, "2020-04": 45.0})
    lejos = _serie({"2020-02": 40.0, "2020-03": 41.0, "2020-04": 45.0})
    assert comparar_pares(cerca, lejos) == {
        "periodo": "2020-04", "desde": "2020-02", "cerca": 45.0, "lejos": 45.0,
        "periodos": 3, "cerca_mayor": 1, "lejos_mayor": 1}


def test_resumen_maximo_usa_el_mas_reciente_si_se_repite():
    r = resumen_maximo(_serie({"2016": 30.0, "2017": 20.0, "2018": 30.0, "2019": 24.0}, ultimo="P"))
    assert (r["maximo"], r["maximo_periodo"], r["ultimo"], r["preliminar"]) == (30.0, "2018", 24.0, True)
    assert r["cambio_pct"] == pytest.approx(-20)


def test_tasa_a_porcentaje():
    df = get_transform("tasa_a_porcentaje@1")(_serie({"2025": 23472.54}), por=100_000)
    assert df["value"][0] == pytest.approx(23.47254)


def test_tarjeta_trimestral_compara_con_el_mismo_trimestre_y_no_da_percentil():
    datos = {f"{y}-Q{q}": 80.0 - (y - 2013) * 2 - q for y in range(2013, 2027) for q in range(1, 5)}
    ctx = _contexto(_serie(datos), "pp", [])
    assert ctx["periodo_texto"] == "cuarto trimestre de 2026"
    assert (ctx["percentil"], ctx["cambio_12m"], ctx["cambio_tipico"]) == (None, -2.0, 2.0)  # 56 < 60 puntos
    assert ctx["linea"][0]["period"] == "2017-Q1"
    assert _mes("2026-11") == "nov 2026"


def test_la_percepcion_se_declara_como_percepcion():
    cat = load_catalog(default_paths().catalog)
    for ind in cat.indicators.values():
        if ind.id.startswith(("seg.percepcion.", "eco.expectativas.")):
            assert (ind.facetas.tipo_medicion, ind.facetas.cadena) == ("percepcion", "percepcion"), ind.id
    assert {t.cambio_en for t in SECCIONES["percepcion"][1]} == {"abs", "pp"}
    assert not next(t for t in SECCIONES["percepcion"][1] if t.id == "inseguridad").corto  # fuera del mapa
