"""Comercio exterior: totales y partes, series de control, conversión a pesos y tarjetas en dólares."""

import json
from datetime import date

import polars as pl
import pytest

from observatorio.staging.banxico_sie import parse_banxico_sie
from observatorio.transform import get_transform
from observatorio.viz_data.d2 import FIX, PIB, Tarjeta, _derivar, _monto

# Boletín 808/26 de INEGI, noviembre de 2026 (miles de dólares)
NOV = {"SE36593": 81321300, "SE36595": 80063400, "SE28294": 1257900, "SE32150": 1746900,
       "SE35397": 79574400, "SE32189": 5158200, "SE35399": 74905200, "SE36600": -3411300}


def escribir(carpeta, serie, datos):
    cuerpo = {"bmx": {"series": [{"idSerie": serie, "titulo": "x",
                                  "datos": [{"fecha": f, "dato": f"{d:,}"} for f, d in datos]}]}}
    (carpeta / f"sie_{serie}.json").write_text(json.dumps(cuerpo))


def test_totales_y_series_de_control(tmp_path):
    for s, v in NOV.items():
        escribir(tmp_path, s, [("01/11/2026", v)])
    escribir(tmp_path, "SE28294", [("01/10/1980", -5), ("01/11/2026", NOV["SE28294"])])  # empieza antes
    obs, _ = parse_banxico_sie(tmp_path, "banxico_comercio", "v1")
    assert set(obs["source_series"]) == {"SE36593", "SE36595", "SE28294", "SE36600"}  # sin las de control
    escribir(tmp_path, "SE36600", [("01/11/2026", 3411300)])  # signo invertido
    with pytest.raises(ValueError, match="SE36600: el total no es la suma"):
        parse_banxico_sie(tmp_path, "banxico_comercio", "v1")


def test_rechaza_meses_faltantes(tmp_path):
    for s, v in NOV.items():
        escribir(tmp_path, s, [("01/10/2026", v), ("01/11/2026", v)])
    escribir(tmp_path, "SE32150", [("01/10/2026", NOV["SE32150"])])
    with pytest.raises(ValueError, match="no cubren los mismos meses"):
        parse_banxico_sie(tmp_path, "banxico_comercio", "v1")


def serie(valor, anios=(2025, 2026)):
    return pl.DataFrame([{"geo_id": "MEX", "period": f"{y}-{m:02d}", "period_start": date(y, m, 1),
                          "value": float(valor)} for y in anios for m in range(1, 13)])


def test_saldo_en_dolares_como_porcentaje_del_pib():
    pib = pl.DataFrame([{"geo_id": "MEX", "period": f"{y}-Q{q}", "period_start": date(y, 3 * q - 2, 1),
                         "value": 24000.0} for y in (2025, 2026) for q in range(1, 5)])
    datos = {"saldo": serie(-10), FIX: serie(20), PIB: pib}
    t = Tarjeta("x", "x", "x", "saldo", "% del PIB", derivar="suma12_usd_pib", insumos=(FIX, PIB),
                dolares=True)
    valores, mensual, unidad, pasos = _derivar(t, datos.__getitem__)
    assert valores["value"].to_list()[-1] == pytest.approx(-10.0)  # 12 × −10 × 20 / 24,000
    assert unidad == "% del PIB"
    assert [p["transform"] for p in pasos] == ["dolares_a_pesos@1", "suma_movil@1", "porcentaje_pib@1"]
    assert _monto(mensual, dolares=True) == "En dólares: −0.1 mil millones."  # el monto sigue en dólares


def test_dolares_a_pesos_exige_ambos():
    assert get_transform("dolares_a_pesos@1")(serie(2), serie(3, (2026,)))["value"].to_list() == [6.0] * 12
