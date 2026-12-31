"""D1: posición de México en la región, reparto del crecimiento y Penn World Table."""

from __future__ import annotations

import json
import math
from datetime import date
from types import SimpleNamespace

import polars as pl
import pytest

from observatorio.ingestion.connectors.dataverse import Dataverse
from observatorio.transform.basic import dato_cercano, descomposicion_ingreso, posicion_grupo
from observatorio.viz_data.d1_crecimiento import con_rango, niveles_oit
from observatorio.viz_data.d1_posicion import comparar


def _valores(filas: list[tuple[str, int, float]]) -> pl.DataFrame:
    return pl.DataFrame({"geo_id": [g for g, _, _ in filas], "period": [str(a) for _, a, _ in filas],
                         "period_start": [date(a, 1, 1) for _, a, _ in filas],
                         "value": [v for *_, v in filas]},
                        schema_overrides={"value": pl.Float64})


def test_dato_cercano_prefiere_el_mas_cercano_y_luego_el_anterior():
    v = _valores([("A", 1999, 1), ("A", 2001, 2), ("B", 2002, 3), ("C", 2003, 4)])
    assert dato_cercano(v, 2000, 2) == {"A": ("1999", 1.0), "B": ("2002", 3.0)}


def test_posicion_solo_cuenta_paises_con_dato_en_ambos_anios():
    v = _valores([("MEX", 2000, 5), ("A", 2000, 1), ("B", 2000, 5), ("C", 2000, 9), ("D", 2000, 0),
                  ("MEX", 2020, 6), ("A", 2020, 7), ("B", 2020, 8), ("C", 2020, 9)])
    r = posicion_grupo(v, ["MEX", "A", "B", "C", "D"], "MEX", 2000, 2020)
    assert r["otros"] == 3                                        # D no tiene dato final
    assert r["inicio"]["posicion"] == pytest.approx(50.0)         # supera a A y empata con B
    assert (r["fin"]["posicion"], r["fin"]["menores"]) == (0.0, 0)
    assert r["fin"]["valor"] > r["inicio"]["valor"]               # avanza y aun así baja de posición
    assert posicion_grupo(v.filter(pl.col("geo_id") != "MEX"), ["A", "B"], "MEX", 2000, 2020) is None


def test_firme_exige_el_mismo_sentido_en_todos_los_anios_y_grupos():
    anios = [*range(1998, 2003), *range(2018, 2021)]
    base = {"MEX": 5, "A": 1, "B": 2, "C": 9}
    def caso(finales: dict[str, float]) -> pl.DataFrame:
        return _valores([(g, a, x if a < 2010 else finales[g]) for g, x in base.items() for a in anios])

    grupos = {"todos": ["MEX", "A", "B", "C"], "grandes": ["MEX", "C"]}
    sube = comparar(caso({"MEX": 10, "A": 1, "B": 2, "C": 9}), grupos, "todos")
    assert sube["firme"] is True
    # En el grupo completo baja (lo rebasa A), pero entre los grandes no cambia: no es firme.
    baja = comparar(caso({"MEX": 5, "A": 6, "B": 2, "C": 9}), grupos, "todos")
    assert baja["fin"]["posicion"] < baja["inicio"]["posicion"]
    assert baja["firme"] is False


def test_las_tres_partes_suman_el_crecimiento_total():
    pib = _valores([("MEX", 1990, 100), ("MEX", 2000, 180)])
    ocupados = _valores([("MEX", 1990, 10), ("MEX", 2000, 15)])
    poblacion = _valores([("MEX", 1990, 30), ("MEX", 2000, 36)])
    menores = _valores([("MEX", 1990, 40), ("MEX", 2000, 30)])
    f = descomposicion_ingreso(pib, ocupados, poblacion, menores, [(1990, 2000), (1990, 2010)])
    assert f.height == 1                                          # sin 2010 no se inventa un tramo
    x = f.row(0, named=True)
    assert x["total"] == pytest.approx(math.log((180 / 36) / (100 / 30)) * 10)
    assert x["productividad"] + x["ocupacion"] + x["edad"] == pytest.approx(x["total"])
    assert x["edad"] == pytest.approx(math.log(0.7 / 0.6) * 10)


def test_niveles_oit_recupera_ocupados_y_pib():
    pib, ocupados = niveles_oit(_valores([("MEX", 2000, 20)]), _valores([("MEX", 2000, 50)]),
                                _valores([("MEX", 2000, 1000)]), _valores([("MEX", 2000, 30)]))
    assert ocupados["value"][0] == pytest.approx(350)             # 50 % de los 700 de 15 años y más
    assert pib["value"][0] == pytest.approx(20_000)


def test_el_rango_contiene_al_valor_central():
    def partes(tramos):
        return pl.DataFrame([{"desde": a, "hasta": b, "total": float(b - a), "productividad": float(a),
                              "ocupacion": 0.0, "edad": 1.0} for a, b in tramos])
    r = con_rango(partes, [(1990, 2000)]).row(0, named=True)
    assert (r["total_min"], r["total"], r["total_max"]) == (8.0, 10.0, 12.0)
    assert (r["productividad_min"], r["productividad_max"]) == (1989.0, 1991.0)


def test_dataverse_rechaza_archivos_incompletos_o_retirados():
    archivo = {"id": 7, "filename": "a.xlsx", "filesize": 3}
    ficha = {"data": {"latestVersion": {"versionNumber": 2, "versionMinorNumber": 0,
                                        "releaseTime": "2025-10-10T11:49:22Z",
                                        "files": [{"dataFile": archivo}]}}}

    class Cliente:
        def __init__(self, contenido: bytes):
            self.contenido = contenido

        def get(self, url, params=None, headers=None):
            cuerpo = json.dumps(ficha).encode() if "datasets" in url else self.contenido
            return SimpleNamespace(content=cuerpo, status_code=200, raise_for_status=lambda: None)

    def pedir(contenido: bytes, archivo: int):
        ds = SimpleNamespace(acceso=SimpleNamespace(endpoint="https://x.org/api/datasets/1"),
                             archivos=[f"https://x.org/api/access/datafile/{archivo}"])
        return Dataverse(Cliente(contenido)).fetch(ds)

    r = pedir(b"abc", 7)
    assert [f.name for f in r.files] == ["ficha.json", "a.xlsx"]
    assert r.source_declared_version == "2.0 (2025-10-10)"
    with pytest.raises(ValueError, match="bytes"):
        pedir(b"ab", 7)
    with pytest.raises(ValueError, match="versión vigente"):
        pedir(b"abc", 8)
