"""Lista de cambios inusuales del dashboard D2 (gráfica 2.2).

Ordena los indicadores del mapa por lo inusual de su cambio en 12 meses. El método está en
`observatorio.analysis.cambios`; su calibración y lo que habría señalado en el pasado, en
`analyses/2026-12-31_cambios_inusuales.py`.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

import polars as pl

from observatorio.analysis.cambios import (
    MINIMO,
    ORDEN,
    SIMULACIONES,
    TASA_FALSAS,
    benjamini_hochberg,
    cambio_inusual,
    cambios_12m,
)
from observatorio.catalog import Catalog
from observatorio.paths import Paths
from observatorio.transform import LineageStep
from observatorio.viz_data.common import ChartSpec, write_chart

ANALISIS = "analyses/2026-12-31_cambios_inusuales.py"
RESULTADOS = "analyses/resultados/2026-12-31_cambios_inusuales.json"


@dataclass
class SerieCambio:
    """Una tarjeta del tablero vista como serie de cambios en 12 meses."""

    id: str
    etiqueta: str
    seccion: str
    unidad: str               # unidad del cambio: "%", "pp" o "puntos"
    decimales: int
    periodo_texto: str
    indicador: str
    valores: pl.DataFrame
    ruptura: str | None
    indicadores: list[str] = field(default_factory=list)
    series: list[str] = field(default_factory=list)
    pasos: list[dict] = field(default_factory=list)

    def cambios(self, desde: str) -> dict[str, float]:
        return cambios_12m(self.valores, self.unidad == "%", desde, self.ruptura)


def evaluar(series: list[SerieCambio], desde: str) -> tuple[list[dict], list[dict]]:
    """Filas evaluadas, de la más a la menos inusual, y series que no se pueden evaluar."""
    filas, fuera = [], []
    for s in series:
        r = cambio_inusual(s.cambios(desde), s.id)
        if r is None:
            motivo = "la fuente cambió su metodología" if s.ruptura else "su historia es corta"
            fuera.append({"id": s.id, "etiqueta": s.etiqueta, "motivo": motivo})
            continue
        filas.append({"id": s.id, "etiqueta": s.etiqueta, "seccion": s.seccion, "unidad": s.unidad,
                      "decimales": s.decimales, "periodo_texto": s.periodo_texto, **r})
    filas.sort(key=lambda f: f["p"])
    for f, destaca in zip(filas, benjamini_hochberg([f["p"] for f in filas]) if filas else [], strict=True):
        f["destaca"] = destaca
    return filas, fuera


def build(paths: Paths, catalog: Catalog, series: list[SerieCambio], desde: str) -> list[str]:
    filas, fuera = evaluar(series, desde)
    if not filas:
        return []
    usadas = [s for s in series if s.id in {f["id"] for f in filas}]
    retro = json.loads((paths.root / RESULTADOS).read_text(encoding="utf-8"))
    params = {"desde": desde, "minimo": MINIMO, "orden": ORDEN, "simulaciones": SIMULACIONES,
              "tasa_falsas": TASA_FALSAS}
    pasos = [p for s in usadas for p in s.pasos]
    pasos.append(LineageStep("cambio_inusual@1", params, [s.indicador for s in usadas]).to_dict())
    spec = ChartSpec(
        chart_id="d2/cambios",
        question="¿Qué indicadores cambiaron en 12 meses de forma inusual para su propia historia?",
        indicators=list(dict.fromkeys(i for s in usadas for i in s.indicadores)),
        caveats=[
            "Inusual no quiere decir malo, bueno ni importante. Un cambio puede importar mucho sin ser "
            "inusual, y la lista no dice por qué ocurrió.",
            "Cada cambio se compara solo con la historia del mismo indicador, no con la de los demás.",
            "Salir de la banda gris no basta para destacar: al mirar muchos indicadores a la vez, es normal "
            "que alguno salga por azar.",
            "La regla es exigente: deja pasar cambios reales con tal de no dar falsas alarmas. Que nada "
            "destaque no significa que nada esté cambiando.",
            "La pandemia está dentro de la historia de casi todas las series y ensancha lo que se considera "
            "habitual.",
            "Mide el cambio de un año. No detecta lo que se mueve poco a poco durante varios.",
            "Varios indicadores comparten datos, como exportaciones, importaciones y balanza: si dos "
            "destacan a la vez, no son dos señales independientes.",
            "Las cifras recientes son preliminares y cada indicador llega a un mes distinto.",
            "No entran los indicadores anuales ni la inseguridad percibida, que es trimestral y tiene poca "
            "historia."
            + "".join(f" Tampoco {f['etiqueta'].lower()}, porque {f['motivo']}." for f in fuera),
        ],
        transformations=pasos,
        series_usadas=list(dict.fromkeys(x for s in usadas for x in s.series)),
        periodos=sorted({f["periodo"] for f in filas}),
        advertir_fuentes=False,
    )
    write_chart(paths, catalog, spec, {"filas": pl.DataFrame(filas)},
                extra={"fuera": fuera, "tasa_falsas": TASA_FALSAS, "retro": retro["retro"],
                       "calibracion": retro["calibracion"]["regla"], "analisis": ANALISIS})
    return [spec.chart_id]
