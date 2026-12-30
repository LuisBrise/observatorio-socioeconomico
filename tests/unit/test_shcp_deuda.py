"""Hacienda: TLS verificado con intermedios, CSV de RFSP y SHRFSP con sus partes, percentil trimestral."""

import ssl
from datetime import date

import httpx
import polars as pl
import pytest

from observatorio.ingestion.connectors.shcp import INTERMEDIOS, SHCP, contexto_tls
from observatorio.staging.shcp_deuda import PARTES, parse_shcp_deuda
from observatorio.viz_data.d2 import _contexto

CAB = "CICLO,MES,CLAVE_DE_CONCEPTO,NOMBRE,UNIDAD_DE_MEDIDA,MONTO\n"


def escribir(carpeta, rfsp_total=-20018691, unidad="Miles de Pesos"):
    # Octubre de 2026, cifras de Hacienda (miles de pesos)
    partes = [29675174, 482385, -1426800, -7525739, -195874, -312178, -40715659]
    filas = [f"2026,Octubre,RF000000SPFC,x,{unidad},{rfsp_total}"]
    filas += [f"2026,Octubre,{c},x,{unidad},{v}" for c, v in zip(PARTES["RF000000SPFC"], partes, strict=True)]
    (carpeta / "rfsp.csv").write_text(CAB + "\n".join(filas))
    (carpeta / "shrfsp_deuda_amplia_actual.csv").write_text(CAB + "\n".join([
        "2026,Octubre,SHRF5000,x,Miles de Pesos,19736688868",
        "2026,Octubre,SHRF5100,x,Miles de Pesos,15320324133",
        "2026,Octubre,SHRF5200,x,Miles de Pesos,4416364735"]))


def test_parser(tmp_path):
    escribir(tmp_path)
    obs, _ = parse_shcp_deuda(tmp_path, "shcp_deuda", "v1")
    assert obs.select("source_series", "source_period", "value").rows() == [
        ("RF000000SPFC", "2026M10", -20018691.0), ("SHRF5000", "2026M10", 19736688868.0)]


@pytest.mark.parametrize("cambio", [{"rfsp_total": 20018691}, {"unidad": "Millones de Pesos"}])
def test_parser_rechaza_inconsistencias(tmp_path, cambio):
    escribir(tmp_path, **cambio)
    with pytest.raises(ValueError):
        parse_shcp_deuda(tmp_path, "shcp_deuda", "v1")


def test_tls_sigue_verificando():
    ctx = contexto_tls()
    assert ctx.verify_mode == ssl.CERT_REQUIRED and ctx.check_hostname
    assert not ctx.verify_flags & ssl.VERIFY_X509_PARTIAL_CHAIN
    assert INTERMEDIOS.read_text().count("BEGIN CERTIFICATE") == 4


def test_conector_rechaza_html_y_toma_la_fecha():
    class DS:
        archivos = ["https://x.mx/a/rfsp.csv"]

    def cliente(cuerpo):
        return httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(
            200, text=cuerpo, headers={"last-modified": "Mon, 30 Nov 2026 20:54:29 GMT"})))

    res = SHCP(client=cliente(CAB)).fetch(DS())
    assert res.source_declared_version == "2026-11-30" and res.files[0].name == "rfsp.csv"
    with pytest.raises(ValueError):
        SHCP(client=cliente("<html>")).fetch(DS())


def test_percentil_con_cierres_de_trimestre():
    # 2006-2013 trimestral en 10; 2014-2026 mensual en 20 salvo el último dato, 15
    filas = [(y, m, 10.0) for y in range(2006, 2014) for m in (3, 6, 9, 12)]
    filas += [(y, m, 20.0) for y in range(2014, 2027) for m in range(1, 13) if (y, m) < (2026, 10)]
    filas.append((2026, 10, 15.0))
    v = pl.DataFrame([{"period": f"{y}-{m:02d}", "period_start": date(y, m, 1), "value": x}
                      for y, m, x in filas])
    assert _contexto(v, "pp", [], trimestral=True)["percentil"] == round(33 / (32 + 51 + 1) * 100)
    assert _contexto(v, "pp", [])["percentil"] == round(33 / 186 * 100)
    assert _contexto(v, "pp", [], trimestral=True)["cambio_12m"] == -5.0  # contra octubre de 2025
