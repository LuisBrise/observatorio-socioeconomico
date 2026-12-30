"""Finanzas públicas: acumulados → flujos, identidad contable, trimestres del PIB y porcentajes."""

import json
from datetime import date

import polars as pl
import pytest

from observatorio.staging.banxico_sie import codigo_fuente, parse_banxico_sie
from observatorio.staging.inegi_bie import parse_inegi_bie
from observatorio.transform import get_transform
from observatorio.viz_data.common import _es_archivo_de


def escribir(carpeta, serie, datos):
    cuerpo = {"bmx": {"series": [{"idSerie": serie, "titulo": "x",
                                  "datos": [{"fecha": f, "dato": d} for f, d in datos]}]}}
    (carpeta / f"sie_{serie}.json").write_text(json.dumps(cuerpo))


def valores(obs, serie):
    return dict(obs.filter(pl.col("source_series") == serie).select("source_period", "value").iter_rows())


def test_acumulado_a_flujo_mensual(tmp_path):
    escribir(tmp_path, "SG5", [("01/11/2025", "110"), ("01/12/2025", "150"), ("01/01/2026", "7"),
                               ("01/02/2026", "20"), ("01/04/2026", "50")])
    obs, _ = parse_banxico_sie(tmp_path, "banxico_fiscal", "v1")
    # noviembre no tiene octubre y abril no tiene marzo: sin flujo; enero reinicia el acumulado
    assert valores(obs, "SG5.flujo_mensual") == {"2025M12": 40.0, "2026M01": 7.0, "2026M02": 13.0}
    assert codigo_fuente("SG5.flujo_mensual") == "SG5" and codigo_fuente("SF17908") == "SF17908"


def test_identidad_fiscal(tmp_path):
    # Hacienda, enero-octubre de 2026 (millones de pesos): 6,992,961 − 7,936,083 = −943,122
    escribir(tmp_path, "SG8", [("01/01/2026", "6,992,961")])
    escribir(tmp_path, "SG1", [("01/01/2026", "7,936,083")])
    escribir(tmp_path, "SG41", [("01/01/2026", "-943,122")])
    obs, _ = parse_banxico_sie(tmp_path, "banxico_fiscal", "v1")
    assert valores(obs, "SG41.flujo_mensual") == {"2026M01": -943122.0}
    escribir(tmp_path, "SG41", [("01/01/2026", "943,122")])  # signo invertido
    with pytest.raises(ValueError, match="SG41: el total no es la suma"):
        parse_banxico_sie(tmp_path, "banxico_fiscal", "v1")


def test_bie_trimestral(tmp_path):
    def serie(periodo, freq="4"):
        return {"Series": [{"INDICADOR": "735979", "FREQ": freq,
                            "OBSERVATIONS": [{"TIME_PERIOD": periodo, "OBS_VALUE": "38408632.785"}]}]}

    (tmp_path / "bie_735979.json").write_text(json.dumps(serie("2026/03")))
    obs, _ = parse_inegi_bie(tmp_path, "inegi_pib", "v1")
    assert obs["source_period"].to_list() == ["2026Q3"]
    for malo in (serie("2026/05"), serie("2026/03", freq="9")):
        (tmp_path / "bie_735979.json").write_text(json.dumps(malo))
        with pytest.raises(ValueError):
            parse_inegi_bie(tmp_path, "inegi_pib", "v1")


def tabla(filas):
    return pl.DataFrame([{"geo_id": "MEX", "period": p, "period_start": i, "value": float(v)}
                         for p, i, v in filas])


def test_porcentaje_pib_usa_trimestres_terminados():
    pib = tabla([(f"{2025 + k // 4}-Q{k % 4 + 1}", date(2025 + k // 4, 3 * (k % 4) + 1, 1), v)
                 for k, v in enumerate([100, 100, 100, 100, 200, 200])])  # T1 2025 a T2 2026
    meses = tabla([("2025-11", date(2025, 11, 1), 10), ("2025-12", date(2025, 12, 1), 10),
                   ("2026-05", date(2026, 5, 1), 10), ("2026-06", date(2026, 6, 1), 10),
                   ("2026-12", date(2026, 12, 1), 10), ("2027-03", date(2027, 3, 1), 10)])
    r = dict(get_transform("porcentaje_pib@1")(meses, pib).select("period", "value").iter_rows())
    assert "2025-11" not in r                    # aún no hay cuatro trimestres terminados
    assert r["2025-12"] == pytest.approx(10.0)
    assert r["2026-05"] == pytest.approx(8.0)    # el segundo trimestre no ha terminado: hasta T1 2026
    assert r["2026-06"] == pytest.approx(100 / 15)
    assert r["2026-12"] == pytest.approx(100 / 15)  # dos trimestres sin publicar: se tolera
    assert "2027-03" not in r                    # tres: ya no


def test_razon():
    a, b = tabla([("2026-01", date(2026, 1, 1), 15)]), tabla([("2026-01", date(2026, 1, 1), 60)])
    assert get_transform("razon@1")(a, b)["value"].to_list() == [25.0]
    assert get_transform("razon@1")(a, b.with_columns(pl.lit(0.0).alias("value"))).is_empty()


def test_procedencia_no_confunde_codigos():
    assert _es_archivo_de("SG1", "sie_SG1.json") and not _es_archivo_de("SG1", "sie_SG10.json")
    assert _es_archivo_de("NY.GDP.PCAP.PP.KD", "NY.GDP.PCAP.PP.KD.p1.json")


def test_ninguna_serie_publicada_queda_sin_archivo_crudo():
    from observatorio.paths import PROJECT_ROOT

    archivos = sorted((PROJECT_ROOT / "site" / "data").glob("*/*/provenance.json"))
    if not archivos:
        pytest.skip("sin datos de visualización generados")
    vacias = [(str(a), s["series_id"]) for a in archivos
              for s in json.loads(a.read_text(encoding="utf-8"))["series"] if not s["raw_files"]]
    assert not vacias
