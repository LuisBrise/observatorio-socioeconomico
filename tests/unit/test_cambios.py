"""Detector de cambios inusuales: qué se compara, qué se señala y qué queda fuera."""

from __future__ import annotations

import numpy as np
import polars as pl
import pytest

from observatorio.analysis.cambios import (
    MINIMO,
    benjamini_hochberg,
    cambio_inusual,
    cambios_12m,
    probabilidad,
)
from observatorio.viz_data.d2_cambios import SerieCambio, evaluar


def _meses(n: int, inicio: int = 2005) -> list[str]:
    return [f"{inicio + i // 12}-{i % 12 + 1:02d}" for i in range(n)]


def _serie(valores: np.ndarray, id_: str = "x", ruptura: str | None = None) -> SerieCambio:
    df = pl.DataFrame({"period": _meses(len(valores)), "value": valores})
    return SerieCambio(id=id_, etiqueta=id_, seccion="s", unidad="pp", decimales=1, periodo_texto="",
                       indicador="i", valores=df, ruptura=ruptura)


def _ruido(n: int = 200, semilla: int = 3) -> np.ndarray:
    return np.random.default_rng(semilla).normal(size=n)


def test_cambios_a_12_meses_y_huecos():
    df = pl.DataFrame({"period": _meses(30), "value": [100.0 + i for i in range(30)]})
    c = cambios_12m(df, relativo=True, desde="2005-01")
    assert list(c)[0] == "2006-01" and list(c)[-1] == "2007-06"
    assert c["2006-01"] == pytest.approx(12.0)
    # Un mes faltante corta la racha: solo cuentan los cambios seguidos que llegan al último dato.
    hueco = cambios_12m(df.filter(pl.col("period") != "2006-12"), relativo=False, desde="2005-01")
    assert list(hueco) == _meses(30)[24:]


def test_despues_de_una_ruptura_no_se_compara_con_lo_anterior():
    df = pl.DataFrame({"period": _meses(40), "value": [1.0] * 40})
    assert list(cambios_12m(df, False, "2005-01", ruptura="2007-01")) == _meses(40)[36:]
    assert cambios_12m(df, False, "2005-01", ruptura="2008-01") == {}


def test_las_series_trimestrales_no_se_evaluan():
    df = pl.DataFrame({"period": ["2025-Q1", "2025-Q2", "2026-Q1"], "value": [1.0, 2.0, 3.0]})
    assert cambios_12m(df, False, "2005-01") == {}


def test_benjamini_hochberg():
    assert benjamini_hochberg([0.001, 0.9, 0.04, 0.03], 0.10) == [True, False, True, True]
    # El mismo valor deja de destacar cuando se miran más series.
    assert benjamini_hochberg([0.03], 0.10) == [True]
    assert benjamini_hochberg([0.03] + [0.9] * 19, 0.10) == [False] * 20


def test_senala_un_salto_y_no_una_serie_tranquila():
    calma, salto = _ruido(), _ruido(semilla=4)
    salto[-1] += 15
    filas, fuera = evaluar([_serie(calma, "calma"), _serie(salto, "salto")], "2005-01")
    assert [(f["id"], f["destaca"]) for f in filas] == [("salto", True), ("calma", False)]
    assert fuera == []


def test_el_anio_evaluado_no_entra_en_su_referencia():
    x = _ruido()
    base = cambio_inusual(cambios_12m(_serie(x).valores, False, "2005-01"), "x", 200)
    x[-5:] += 50
    otro = cambio_inusual(cambios_12m(_serie(x).valores, False, "2005-01"), "x", 200)
    assert [otro[k] for k in ("habitual", "bajo", "alto", "desviacion")] == \
        [base[k] for k in ("habitual", "bajo", "alto", "desviacion")]
    assert otro["cambio"] == pytest.approx(base["cambio"] + 50)


def test_mismo_resultado_con_los_mismos_datos():
    c = cambios_12m(_serie(_ruido()).valores, False, "2005-01")
    assert cambio_inusual(c, "a", 500) == cambio_inusual(c, "a", 500)


def test_series_cortas_o_sin_variacion():
    assert cambio_inusual({m: 1.0 for m in _meses(MINIMO - 1)}, "x") is None
    assert probabilidad([0.0] * 100, 1, 200) == 1.0
    _, fuera = evaluar([_serie(_ruido(50), "corta"), _serie(_ruido(), "rota", ruptura="2020-01")], "2005-01")
    assert [(f["id"], f["motivo"]) for f in fuera] == [
        ("corta", "su historia es corta"), ("rota", "la fuente cambió su metodología")]


def test_pocas_falsas_alarmas_en_series_persistentes():
    azar, alarmas, grupos = np.random.default_rng(11), 0, 40
    for _ in range(grupos):
        ps = []
        for _ in range(10):
            x = np.convolve(azar.normal(size=211), np.ones(12), "valid")
            ps.append(probabilidad(x, int(azar.integers(2**31)), 300))
        alarmas += any(benjamini_hochberg(ps))
    assert alarmas / grupos <= 0.25   # 10 % esperado; margen amplio porque son pocos grupos
