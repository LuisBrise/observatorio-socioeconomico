"""Banxico SIE: token solo en el encabezado, parser mensual y de fin de mes, mes en curso."""

import json

import httpx
import polars as pl
import pytest

from observatorio.ingestion.connectors.banxico_sie import BanxicoSIE
from observatorio.staging.banxico_sie import parse_banxico_sie
from observatorio.validation.checks import WARN, compare_vintages

TOKEN = "token-secreto-de-prueba"


class DS:
    id = "banxico_sie"
    archivos = ["SF61745", "SF17908"]


def cuerpo(serie, datos):
    return {"bmx": {"series": [{"idSerie": serie, "titulo": "x",
                                "datos": [{"fecha": f, "dato": d} for f, d in datos]}]}}


def test_token_solo_en_encabezado():
    vistos = []

    def handler(req: httpx.Request) -> httpx.Response:
        vistos.append(req.headers["bmx-token"])
        return httpx.Response(200, json=cuerpo(req.url.path.split("/")[-2], [("30/12/2026", "6.25")]))

    r = BanxicoSIE(httpx.Client(transport=httpx.MockTransport(handler)), token=TOKEN).fetch(DS)
    assert vistos == [TOKEN, TOKEN]
    assert r.source_declared_version == "2026-12-30"
    assert [f.name for f in r.files] == ["sie_SF61745.json", "sie_SF17908.json"]
    assert not any(TOKEN in f.url or TOKEN in str(f.params) for f in r.files)


def test_no_sigue_redirecciones():
    destinos = []

    def handler(req: httpx.Request) -> httpx.Response:
        destinos.append(req.url.host)
        return httpx.Response(302, headers={"location": "https://otro.example/x"})

    cliente = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True)
    with pytest.raises(httpx.HTTPStatusError):
        BanxicoSIE(cliente, token=TOKEN).fetch(DS)
    assert destinos == ["www.banxico.org.mx"]


def test_parse(tmp_path):
    (tmp_path / "sie_SF61745.json").write_text(json.dumps(cuerpo("SF61745", [
        ("29/11/2026", "6.50"), ("30/11/2026", "6.25"), ("01/12/2026", "6.25"), ("02/12/2026", "N/E")])))
    (tmp_path / "sie_SF17908.json").write_text(json.dumps(cuerpo("SF17908", [
        ("01/10/1991", "0.0000"), ("01/11/1991", "3.0698"), ("01/11/2026", "1,018.9643")])))
    obs, _ = parse_banxico_sie(tmp_path, "banxico_sie", "v1")
    v = {(r["source_series"], r["source_period"]): (r["value"], r["source_obs_status"])
         for r in obs.to_dicts()}
    assert v == {
        ("SF61745.fin_de_mes", "2026M11"): (6.25, ""),    # último valor del mes
        ("SF61745.fin_de_mes", "2026M12"): (6.25, "P"),   # mes en curso
        ("SF17908", "1991M11"): (3.0698, ""),             # los ceros previos al FIX no son datos
        ("SF17908", "2026M11"): (1018.9643, ""),
    }


def test_serie_mensual_con_datos_diarios_falla(tmp_path):
    (tmp_path / "sie_SF17908.json").write_text(json.dumps(cuerpo("SF17908", [
        ("01/11/2026", "18.9"), ("02/11/2026", "19.0")])))
    with pytest.raises(ValueError, match="no es mensual"):
        parse_banxico_sie(tmp_path, "banxico_sie", "v1")


def test_revision_del_mes_en_curso_no_advierte():
    def tabla(valor, estatus):
        return pl.DataFrame({"series_id": ["s", "s"], "geo_id": ["MEX"] * 2, "period": ["2026-11", "2026-12"],
                             "value": [6.5, valor], "obs_status": ["A", estatus]})

    base = {"revision_advertencia_pct": 0.1, "revision_advertencia_share": 0.0}
    nuevo, viejo = tabla(6.25, "A"), tabla(6.5, "P")
    res, _ = compare_vintages(nuevo, viejo, {**base, "revision_ignorar_preliminares": 1})
    assert [r.severity for r in res if r.check == "revisiones"] == ["INFO"]
    res, _ = compare_vintages(nuevo, viejo, base)
    assert [r.severity for r in res if r.check == "revisiones"] == [WARN]
