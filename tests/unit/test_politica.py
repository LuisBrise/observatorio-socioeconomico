"""Política e instituciones en D2: márgenes, año inicial, participación, series bienales y citas."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import polars as pl
import pytest
import yaml

from observatorio.catalog import load_catalog
from observatorio.paths import Paths, default_paths
from observatorio.staging.inegi_bie import parse_inegi_bie
from observatorio.viz_data.common import ChartSpec, write_chart
from observatorio.viz_data.d2_demografia import TarjetaAnual, _fila
from observatorio.viz_data.d2_politica import AUTORIDADES, _id, comparar_margen, extremos, participacion

CITA = {"fuente": "F", "url": "https://example.org", "referencia": "R", "consultado": "31/12/2026",
        "archivo": "catalog/citas/x.yaml"}


def _indice(filas: list[tuple[str, float, float, float]]) -> pl.DataFrame:
    return pl.DataFrame(filas, schema=["period", "value", "bajo", "alto"], orient="row")


def test_la_conclusion_puede_depender_del_anio_inicial():
    s = _indice([("2011", 0.63, 0.60, 0.67), ("2013", 0.76, 0.73, 0.80), ("2025", 0.57, 0.52, 0.63)])
    desde_2013, desde_2011 = comparar_margen(s, "2013"), comparar_margen(s, "2011")
    assert (desde_2013["supera_margen"], desde_2013["sube"]) == (True, False)
    assert desde_2011["supera_margen"] is False


def test_extremos():
    s = pl.DataFrame({"period": ["2026", "2011"], "period_start": [date(2026, 1, 1), date(2011, 1, 1)],
                      "value": [58.9, 42.9]})
    r = extremos(s)
    assert (r["desde"], r["periodo"]) == ("2011", "2026")
    assert r["cambio"] == pytest.approx(16.0)


def test_participacion_reproduce_los_porcentajes_publicados():
    cita = yaml.safe_load((default_paths().catalog / "citas" / "participacion_mex.yaml").read_text("utf-8"))
    r = participacion(cita)
    valores = {f["anio"]: f["valor"] for f in r["filas"]}
    # Publicados por International IDEA; 2003, 2018, 2021 y 2024 también por el INE.
    publicados = {"1997": 57.69, "2003": 41.68, "2018": 63.43, "2021": 52.66, "2024": 61.04}
    for anio, publicado in publicados.items():
        assert valores[anio] == pytest.approx(publicado, abs=0.015), anio
    assert [f["tipo"] for f in r["filas"]] == ["intermedia", "presidencial"] * 5
    assert r["promedios"]["presidencial"]["n"] == r["promedios"]["intermedia"]["n"] == 5


def test_tarjeta_bienal_compara_con_la_edicion_anterior():
    t = TarjetaAnual("x", "X", {"2021": (14701.0, "A"), "2023": (13966.0, "A"), "2025": (15642.0, "A")},
                     "d:x", "por cada 100", "", cambio_en="abs", escala=1e-3, paso=2)
    fila, linea = _fila(t, "2026-12-31")
    assert fila["cambio_12m"] == pytest.approx(1.676)
    assert fila["cambio_tipico"] == pytest.approx((1.676 + 0.735) / 2)
    assert (fila["paso"], fila["percentil"], len(linea)) == (2, None, 3)


def test_inegi_acepta_series_de_cada_dos_anios(tmp_path: Path):
    serie = {"INDICADOR": "6200028376", "FREQ": "9", "LASTUPDATE": "21/05/2026 12:00:00 a. m.",
             "OBSERVATIONS": [{"TIME_PERIOD": "2025", "OBS_VALUE": "15641.9"},
                              {"TIME_PERIOD": "2023", "OBS_VALUE": "13965.8"}]}
    (tmp_path / "bie_6200028376.json").write_text(json.dumps({"Series": [serie]}), encoding="utf-8")
    obs, _ = parse_inegi_bie(tmp_path, "inegi_encig", "v")
    assert sorted(obs["source_period"]) == ["2023", "2025"]


def test_una_grafica_de_citas_exige_la_cita_completa(tmp_path: Path):
    cat = load_catalog(default_paths().catalog)
    paths = Paths(root=tmp_path, data=tmp_path / "data")
    tabla = {"filas": pl.DataFrame({"anio": ["2024"], "valor": [61.0]})}

    def spec(citas: list[dict]) -> ChartSpec:
        return ChartSpec("d2/x", "¿?", [], ["advertencia"], advertir_fuentes=False, citas=citas)

    for incompleta in ([], [{**CITA, "url": ""}]):
        with pytest.raises(ValueError, match="procedencia incompleta"):
            write_chart(paths, cat, spec(incompleta), tabla)
    salida = write_chart(paths, cat, spec([CITA]), tabla)
    assert json.loads((salida / "provenance.json").read_text("utf-8"))["citas"] == [CITA]


def test_opinion_y_corrupcion_se_declaran_como_lo_que_son():
    cat = load_catalog(default_paths().catalog)
    for a in AUTORIDADES:
        for m in ("efectividad", "corrupcion"):
            assert cat.indicators[_id(m, a)].facetas.tipo_medicion == "percepcion"
    corrupcion = "pol.estado_derecho.corrupcion"
    assert cat.indicators[f"{corrupcion}.indice_expertos"].facetas.tipo_medicion == "indice_expertos"
    assert cat.indicators[f"{corrupcion}.tramites"].facetas.tipo_medicion == "encuesta"
