"""Mapa de percentiles: la transformación y sus dos casos especiales (tendencia y ruptura metodológica)."""

from __future__ import annotations

from datetime import date

import polars as pl
import pytest

from observatorio.transform import get_transform
from observatorio.viz_data.d2 import Tarjeta, _contexto, _fila_mapa


def _serie(valores: list[float], anio: int = 2005) -> pl.DataFrame:
    fechas = [date(anio + i // 12, i % 12 + 1, 1) for i in range(len(valores))]
    return pl.DataFrame({"geo_id": ["MEX"] * len(valores), "period": [f"{f:%Y-%m}" for f in fechas],
                         "period_start": fechas, "value": [float(v) for v in valores]})


def _tarjeta(**k) -> Tarjeta:
    base = {"id": "x", "titulo": "X", "indicador": "x", "base": "x", "unidad": "%", "corto": "X"}
    return Tarjeta(**{**base, **k})


def test_percentil_cuenta_valores_menores_o_iguales():
    out = get_transform("percentil_historico@1")(_serie([4, 1, 3, 3]), desde="2005-01")
    assert out["value"].to_list() == [100, 25, 75, 75]


def test_percentil_ignora_lo_anterior_a_la_ventana():
    out = get_transform("percentil_historico@1")(_serie([99, 1, 2]), desde="2005-02")
    assert out["period"].to_list() == ["2005-02", "2005-03"]
    assert out["value"].to_list() == [50, 100]


def test_percentil_trimestral_compara_con_cierres_de_trimestre():
    # Referencia: marzo (3), junio (6) y el último dato, julio (7).
    out = get_transform("percentil_historico@1")(_serie([1, 2, 3, 4, 5, 6, 7]), desde="2005-01",
                                                   trimestral=True)
    assert out["value"].to_list() == pytest.approx([0, 0, 100 / 3, 100 / 3, 100 / 3, 200 / 3, 100])


@pytest.mark.parametrize("trimestral", [False, True])
def test_el_mapa_y_la_tarjeta_dan_el_mismo_percentil(trimestral):
    valores = _serie([(i * 37) % 101 for i in range(260)])
    t = _tarjeta(trimestral=trimestral)
    fila, _, _ = _fila_mapa(t, valores, [], "%")
    assert fila["hoy"] == _contexto(valores, "pp", [], True, trimestral)["percentil"]


def test_serie_con_tendencia_entra_con_su_cambio_anual():
    fila, celdas, pasos = _fila_mapa(_tarjeta(percentil=False), _serie([100 + i for i in range(120)]), [],
                                      "pesos")
    assert fila["etiqueta"] == "X (cambio anual)" and fila["unidad"] == "%"
    assert celdas[0]["period"] == "2006-01" and celdas[0]["value"] == pytest.approx(12)
    assert [p["transform"] for p in pasos] == ["var_interanual@1", "percentil_historico@1"]


def test_ruptura_deja_fuera_los_meses_posteriores():
    fila, celdas, _ = _fila_mapa(_tarjeta(), _serie(list(range(120))), ["2014-01"], "víctimas")
    assert celdas[-1]["period"] == "2013-12" and celdas[-1]["percentil"] == 100
    assert fila["hoy"] is None and fila["ruptura"] == "ene 2014"


def test_serie_demasiado_corta_no_entra():
    # 130 meses son 44 cierres de trimestre: insuficientes cuando la historia es trimestral.
    assert _fila_mapa(_tarjeta(trimestral=True), _serie(list(range(130))), [], "%") is None
    assert _fila_mapa(_tarjeta(), _serie(list(range(59))), [], "%") is None
