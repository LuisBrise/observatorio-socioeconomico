"""Remesas: suma de 12 meses, conversión a pesos constantes y texto del último mes."""

from datetime import date

import polars as pl
import pytest

from observatorio.transform import get_transform
from observatorio.viz_data.d2 import SECCIONES, _derivar, _solo_ultimo_mes

# Banxico, SE27803: noviembre de 2025 a octubre de 2026 (millones de dólares). El Reporte Analítico
# del 1 de diciembre de 2026 publica 63,833 como suma de esos doce meses.
MESES = [5193.6387, 5384.2223, 4656.5268, 4542.0781, 5499.8237, 4983.1494, 5624.9726, 5472.3477,
         5579.3660, 5454.9599, 5373.4019, 6068.6605]


def mensual(valores, anio=2025, mes=11):
    filas = []
    for i, v in enumerate(valores):
        a, m = anio + (mes - 1 + i) // 12, (mes - 1 + i) % 12 + 1
        filas.append({"geo_id": "MEX", "period": f"{a}-{m:02d}", "period_start": date(a, m, 1), "value": v})
    return pl.DataFrame(filas)


def test_suma_12_meses_coincide_con_banxico():
    r = get_transform("suma_movil@1")(mensual(MESES), meses=12)
    assert r["period"].to_list() == ["2026-10"]
    assert round(r["value"][0]) == 63833


def test_suma_con_hueco_no_se_calcula():
    m = mensual([1.0] * 14).filter(pl.col("period") != "2026-03")
    assert get_transform("suma_movil@1")(m, meses=12).is_empty()


def test_pesos_constantes():
    dolares, tc, precios = mensual([100.0, 100.0]), mensual([20.0, 18.0]), mensual([50.0, 55.0])
    r = get_transform("pesos_constantes@1")(dolares, tc, precios, periodo_base="2025-12")
    # nov: 100 × 20 × 55/50; dic: 100 × 18
    assert r["value"].to_list() == pytest.approx([2200.0, 1800.0])
    with pytest.raises(ValueError, match="2026-01"):
        get_transform("pesos_constantes@1")(dolares, tc, precios, periodo_base="2026-01")


def test_poder_de_compra_baja_con_mas_dolares():
    t = next(t for t in SECCIONES["externo"][1] if t.id == "remesas_reales")
    datos = {t.base: mensual([100.0] * 12 + [105.0] * 12, 2024),
             t.insumos[0]: mensual([20.0] * 12 + [18.0] * 12, 2024),
             t.insumos[1]: mensual([100.0] * 12 + [104.0] * 13, 2024)}  # los precios llegan un mes después
    valores, serie, unidad, pasos = _derivar(t, datos.__getitem__)
    v = dict(valores.select("period", "value").iter_rows())
    assert v["2026-10"] / v["2025-10"] == pytest.approx(1.05 * 18 / 20 / 1.04)
    assert unidad == "miles de millones de pesos de oct 2026"
    assert [p["transform"] for p in pasos] == ["pesos_constantes@1", "suma_movil@1"]
    assert pasos[1]["inputs"] == ["pesos_constantes@1 (paso anterior)"]


def test_texto_ultimo_mes():
    m = mensual([5710.2360] + MESES, 2025, 10)
    assert _solo_ultimo_mes(m, 0) == "Solo oct 2026: 6,069 (+6.3 % frente a oct 2025)."
    assert _solo_ultimo_mes(mensual([1234.56]), 1) == "Solo nov 2025: 1,234.6."
