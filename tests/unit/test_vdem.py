"""V-Dem: conector, parser, textos de clasificación y restauración desde un manifiesto."""

from __future__ import annotations

import hashlib
import importlib.util
import io
import json
from pathlib import Path

import httpx
import polars as pl
import pytest

from observatorio.catalog import load_catalog
from observatorio.ingestion.connectors.vdem import VDem
from observatorio.paths import default_paths
from observatorio.staging import vdem
from observatorio.viz_data.d3 import _supera_margen, _texto_clase

RAIZ = Path(__file__).parents[2]


def _crudo(filas: list[tuple[str, int, float, float, float]]) -> pl.DataFrame:
    df = pl.DataFrame(filas, schema=["country_text_id", "year", "v", "bajo", "alto"], orient="row")
    cols = [pl.col("country_text_id").alias("country_name")]
    for v in vdem.INDICES:
        cols += [pl.col("v").alias(v), pl.col("bajo").alias(f"{v}_codelow"),
                 pl.col("alto").alias(f"{v}_codehigh")]
    cols += [pl.lit(1.0).alias(v) for v in vdem.OTRAS]
    return df.with_columns(cols).with_columns(pl.col("year").cast(pl.Float64)).drop("v", "bajo", "alto")


def _parse(monkeypatch, filas):
    monkeypatch.setattr(vdem.pyreadr, "read_r", lambda *a, **k: {"vdem": _crudo(filas)})
    return vdem.parse_vdem(Path("."), "vdem", "v")


def test_parser_extrae_estimacion_y_limites(monkeypatch):
    obs, geos = _parse(monkeypatch, [("MEX", 1969, 0.2, 0.1, 0.3), ("MEX", 2025, 0.469, 0.418, 0.525),
                                     ("PSG", 2025, 0.1, 0.1, 0.1)])
    mex = dict(obs.filter(pl.col("source_geo") == "MEX").select("source_series", "value").iter_rows())
    assert set(obs["source_period"]) == {"2025"}  # lo anterior a 1970 se queda en el crudo
    assert (mex["v2x_polyarchy"], mex["v2x_polyarchy_codelow"], mex["v2x_polyarchy_codehigh"]) == (
        0.469, 0.418, 0.525)
    # Gaza es una unidad propia de V-Dem: nunca se trata como país.
    assert dict(geos.select("source_geo", "is_aggregate").iter_rows()) == {"MEX": False, "PSG": True}


@pytest.mark.parametrize(("filas", "mensaje"), [
    ([("MEX", 2025, 0.6, 0.4, 0.5)], "fuera de su intervalo"),
    ([("MEX", 2025, 0.5, None, 0.6)], "fuera de su intervalo"),
    ([("MEX", 2025, 0.5, 0.4, 0.6)] * 2, "más de una fila"),
])
def test_parser_rechaza_datos_incoherentes(monkeypatch, filas, mensaje):
    with pytest.raises(ValueError, match=mensaje):
        _parse(monkeypatch, filas)


def test_catalogo_declara_exactamente_lo_que_extrae_el_parser():
    ds = load_catalog(default_paths().catalog).datasets["vdem"]
    esperadas = {c for v in vdem.INDICES for c in (v, f"{v}_codelow", f"{v}_codehigh")} | set(vdem.OTRAS)
    assert {s.codigo for s in ds.series} == esperadas


def test_conector_declara_la_version_y_rechaza_otro_contenido():
    ds = load_catalog(default_paths().catalog).datasets["vdem"]

    def servidor(datos: bytes):
        ficha = b"Package: vdemdata\nVersion: 16.0\n"
        return httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(
            200, content=ficha if r.url.path.endswith("DESCRIPTION") else datos)))

    res = VDem(servidor(b"\x1f\x8b...")).fetch(ds)
    assert res.source_declared_version == "16.0"
    assert [f.name for f in res.files] == ["DESCRIPTION", "vdem.RData"]
    with pytest.raises(ValueError, match="no es un archivo RData"):
        VDem(servidor(b"<html>")).fetch(ds)


def test_la_clase_avisa_cuando_su_margen_alcanza_a_la_vecina():
    assert _texto_clase(1, 4) == "Autocracia electoral (su margen alcanza «democracia electoral»)"
    assert _texto_clase(2, 6) == "Democracia electoral"


def test_supera_margen_solo_si_los_intervalos_no_se_tocan():
    alto, bajo = {"bajo": 0.58, "alto": 0.70}, {"bajo": 0.42, "alto": 0.53}
    junto = {"bajo": 0.51, "alto": 0.59}
    assert _supera_margen(alto, bajo) and _supera_margen(bajo, alto)
    assert _supera_margen(alto, junto) is False
    assert _supera_margen({"valor": 65}, {"valor": 58}) is None


def _restaurador():
    spec = importlib.util.spec_from_file_location("restaurar", RAIZ / "scripts" / "restaurar_manifiesto.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize("coincide", [True, False])
def test_restaurar_exige_el_sha256_del_manifiesto(tmp_path, monkeypatch, coincide):
    mod = _restaurador()
    monkeypatch.setattr(mod.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(b"datos"))
    sha = hashlib.sha256(b"datos" if coincide else b"otros").hexdigest()
    m = tmp_path / "m.manifest.json"
    m.write_text(json.dumps({"source_id": "f", "dataset_id": "d", "vintage": "v",
                             "files": [{"name": "a.bin", "url": "https://x/a.bin", "sha256": sha}]}))
    if coincide:
        destino = mod.restaurar(m, tmp_path / "raw")
        assert (destino / "a.bin").read_bytes() == b"datos" and (destino / "_manifest.json").exists()
    else:
        with pytest.raises(ValueError, match="la fuente cambió"):
            mod.restaurar(m, tmp_path / "raw")
        assert not (tmp_path / "raw" / "f" / "d" / "v").exists()
