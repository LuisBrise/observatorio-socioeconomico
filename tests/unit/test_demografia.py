"""Demografía: tabla de nacimientos por ocurrencia y registro, WPP, series anuales de INEGI y comparación."""

from __future__ import annotations

import gzip
import json

import httpx
import polars as pl
import pytest

from observatorio.catalog import load_catalog
from observatorio.ingestion.connectors.inegi_bie import INEGIBIE
from observatorio.paths import default_paths
from observatorio.staging.inegi_bie import parse_inegi_bie
from observatorio.staging.inegi_enr import TITULO, leer_tabla
from observatorio.staging.onu_wpp import parse_onu_wpp_indicadores
from observatorio.viz_data.d2_demografia import TarjetaAnual, _fila, comparar

FINO = "\u2009"  # INEGI separa los miles con espacio fino


def _tabla(total_2023: str = f"1{FINO}530") -> str:
    return "\n".join([
        f"Evolución del registro de nacimientos {TITULO}", "   2023-2025",
        "  ocurrencia     2023       2024      2025      registrados",
        f"    2023     1{FINO}157      324       49         {total_2023}",
        f"    2024                1{FINO}086      295       1{FINO}381",
        f"    2025                          1{FINO}058     1{FINO}058",
        "   Gráfica 3", "    75.6     78.6", "    2023     2024"])


def test_tabla_de_nacimientos_cruza_ocurrencia_y_registro():
    assert leer_tabla(_tabla()) == {2023: {2023: 1157, 2024: 324, 2025: 49}, 2024: {2024: 1086, 2025: 295},
                                    2025: {2025: 1058}}


def test_tabla_de_nacimientos_falla_si_no_cuadra():
    with pytest.raises(ValueError, match="la fila 2023 suma 1530, no 1531"):
        leer_tabla(_tabla(f"1{FINO}531"))
    with pytest.raises(ValueError, match="no se encontró la tabla"):
        leer_tabla("otro reporte")
    with pytest.raises(ValueError, match="se leyeron las filas"):
        leer_tabla(_tabla().replace(f"    2025                          1{FINO}058     1{FINO}058", ""))


def _wpp(tmp_path, nombre="WPP2024_Demographic_Indicators_Medium.csv.gz"):
    filas = ["LocID,ISO3_code,Location,Variant,Time,Births,Deaths,TFR,MedianAgePop",
             "484,MEX,Mexico,Medium,2023,2037.689,799.366,1.91,28.8856",
             "484,MEX,Mexico,Medium,2024,2023.623,813.827,1.8916,29.2524",
             "900,,World,Medium,2023,132000,61000,2.25,30.4"]
    with gzip.open(tmp_path / nombre, "wt", encoding="utf-8") as fh:
        fh.write("\n".join(filas))
    return parse_onu_wpp_indicadores(tmp_path, "onu_wpp_ind", "v")


def test_wpp_distingue_estimacion_de_proyeccion(tmp_path):
    obs, geos = _wpp(tmp_path)
    mex = obs.filter((pl.col("source_geo") == "MEX") & (pl.col("source_series") == "Births"))
    assert mex.sort("source_period").select("source_period", "value", "source_obs_status").rows() == [
        ("2023", 2037.689, "E"), ("2024", 2023.623, "F")]
    assert dict(geos.select("source_geo", "is_aggregate").iter_rows()) == {"MEX": False, "LOC900": True}


def test_wpp_exige_declarar_el_primer_anio_proyectado(tmp_path):
    with pytest.raises(ValueError, match="revisión desconocida"):
        _wpp(tmp_path, "WPP2027_Demographic_Indicators_Medium.csv.gz")


def _bise(tmp_path, periodo, freq="3"):
    serie = {"INDICADOR": "1002000026", "FREQ": freq, "LASTUPDATE": "28/09/2026 12:00:00 a. m.",
             "OBSERVATIONS": [{"TIME_PERIOD": periodo, "OBS_VALUE": "1678532.0"}]}
    (tmp_path / "bie_1002000026.json").write_text(json.dumps({"Series": [serie]}))
    return parse_inegi_bie(tmp_path, "inegi_vitales", "v")[0]["source_period"].to_list()


def test_series_anuales_de_inegi(tmp_path):
    assert _bise(tmp_path, "2025") == ["2025"]
    assert _bise(tmp_path, "2025/03", "8") == ["2025M03"]
    for periodo, freq in (("2025/03", "3"), ("2025", "8")):
        with pytest.raises(ValueError, match="fuera de rango"):
            _bise(tmp_path, periodo, freq)


def test_conector_usa_el_banco_declarado_y_no_guarda_el_token():
    rutas = []

    def responde(req: httpx.Request) -> httpx.Response:
        rutas.append(req.url.path)
        return httpx.Response(200, json={"Series": [{"LASTUPDATE": "28/09/2026 12:00:00 a. m."}]})

    ds = load_catalog(default_paths().catalog).datasets["inegi_vitales"].model_copy(
        update={"archivos": ["BISE/1002000026", "737121"]})
    res = INEGIBIE(httpx.Client(transport=httpx.MockTransport(responde)), token="secreto").fetch(ds)
    assert ["/BISE/2.0/" in r for r in rutas] == [True, False] and "/BIE-BISE/2.0/" in rutas[1]
    assert [f.name for f in res.files] == ["bie_1002000026.json", "bie_737121.json"]
    assert not any("secreto" in f.url for f in res.files)


def test_tarjeta_anual_no_llama_proyeccion_a_un_registro():
    serie = {"2023": (100.0, "A"), "2024": (110.0, "A"), "2025": (99.0, "A")}
    registro, linea = _fila(TarjetaAnual("n", "N", serie, "x:y", "nacimientos", ""), "2026-12-30")
    assert (registro["periodo_texto"], registro["cambio_12m"], len(linea)) == ("2025", pytest.approx(-10), 3)
    onu, _ = _fila(TarjetaAnual("p", "P", serie, "x:y", "millones", "", proyeccion_desde="2024"), "2026")
    assert onu["periodo_texto"] == "2025 (proyección)"
    corte, _ = _fila(TarjetaAnual("h", "H", serie, "x:y", "hijos", "", cambio_en="abs", hasta="2024"), "2026")
    assert (corte["periodo"], corte["cambio_12m"]) == ("2024", 10.0)


def test_comparar_usa_porcentaje_o_anios():
    assert comparar("Nacimientos", "2022", 81.0, 100.0, "conteo")["diferencia"] == pytest.approx(-19)
    assert comparar("Edad mediana", "2025", 31.9, 29.6, "edad")["diferencia"] == pytest.approx(2.3)
