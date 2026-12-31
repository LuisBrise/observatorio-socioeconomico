"""De dónde viene el crecimiento del PIB por persona de México, por década (gráfica 1.3 del dashboard D1).

Dos fuentes, cada una completa: Penn World Table (desde 1960) y OIT con Banco Mundial (desde 1991). La
población total y por edad es la misma en ambas (ONU, por medio del Banco Mundial).
"""

from __future__ import annotations

import polars as pl

from observatorio.catalog import Catalog
from observatorio.paths import Paths
from observatorio.transform import LineageStep, get_transform
from observatorio.viz_data.common import ChartSpec, write_chart

FOCO = "MEX"
PARTES = ("total", "productividad", "ocupacion", "edad")
# 1960 es el primer año con población por edad; 2019, el último antes de la pandemia.
TRAMOS = [(1960, 1970), (1970, 1980), (1980, 1990), (1990, 2000), (2000, 2010), (2010, 2019)]
LARGOS = [(1960, 1980)]
QUIEBRE = 1980
INICIO_OIT = 1991                 # primer año de las estimaciones de la OIT
S_PIB, S_OCUPADOS = "pwt:rgdpna", "pwt:emp"
S_PIB_PC, S_TASA = "wb_wdi:NY.GDP.PCAP.PP.KD", "wb_wdi:SL.EMP.TOTL.SP.ZS"
S_POB, S_MENORES = "wb_wdi:SP.POP.TOTL", "wb_wdi:SP.POP.0014.TO.ZS"
INDICADORES = {
    S_PIB: "eco.actividad.pib.real_pwt", S_OCUPADOS: "eco.laboral.ocupacion.personas_pwt",
    S_PIB_PC: "eco.actividad.ingreso_pc.pib_pc_ppa", S_TASA: "eco.laboral.ocupacion.tasa_oit",
    S_POB: "dem.poblacion.tamano.total", S_MENORES: "dem.poblacion.estructura.menores_15",
}


def niveles_oit(pib_pc: pl.DataFrame, tasa: pl.DataFrame, poblacion: pl.DataFrame, menores: pl.DataFrame
                ) -> tuple[pl.DataFrame, pl.DataFrame]:
    """PIB y personas ocupadas a partir del PIB por persona y de la tasa de ocupación de 15 años y más."""
    d = poblacion.select("geo_id", "period", "period_start", pl.col("value").alias("n"))
    for nombre, s in (("y", pib_pc), ("t", tasa), ("j", menores)):
        d = d.join(s.select("period", pl.col("value").alias(nombre)), on="period", how="inner")
    base = ["geo_id", "period", "period_start"]
    ocupados = pl.col("t") / 100 * pl.col("n") * (1 - pl.col("j") / 100)
    return (d.select(*base, (pl.col("y") * pl.col("n")).alias("value")),
            d.select(*base, ocupados.alias("value")))


def con_rango(partes, tramos: list[tuple[int, int]]) -> pl.DataFrame:
    """Reparto de cada tramo y su mínimo y máximo al mover un año el inicio, el final o ambos."""
    filas = []
    for a, b in tramos:
        base = partes([(a, b)])
        if base.is_empty():
            continue
        vecinos = partes([(a + i, b + k) for i in (-1, 0, 1) for k in (-1, 0, 1)])
        filas.append(base.with_columns(
            *[pl.lit(vecinos[p].min()).alias(f"{p}_min") for p in PARTES],
            *[pl.lit(vecinos[p].max()).alias(f"{p}_max") for p in PARTES]))
    return pl.concat(filas)


def build(paths: Paths, catalog: Catalog, obs: pl.DataFrame) -> list[str]:
    mex = obs.filter((pl.col("geo_id") == FOCO) & pl.col("series_id").is_in(list(INDICADORES)))
    series = {s: mex.filter(pl.col("series_id") == s).select("geo_id", "period", "period_start", "value")
              for s in INDICADORES}
    if any(d.is_empty() for d in series.values()):
        return []
    descomponer = get_transform("descomposicion_ingreso@1")
    comunes = (series[S_POB], series[S_MENORES])

    def pwt(tramos: list[tuple[int, int]]) -> pl.DataFrame:
        return descomponer(series[S_PIB], series[S_OCUPADOS], *comunes, tramos)

    pib, ocupados = niveles_oit(series[S_PIB_PC], series[S_TASA], *comunes)

    def oit(tramos: list[tuple[int, int]]) -> pl.DataFrame:
        return descomponer(pib, ocupados, *comunes, tramos)

    fin_pwt = int(series[S_PIB]["period"].max())
    fin_oit = int(pib["period"].max())
    tramos = [*TRAMOS, (TRAMOS[-1][1], fin_pwt)]
    propios = con_rango(pwt, tramos)
    contraste = oit([(max(a, INICIO_OIT), b) for a, b in tramos if b > INICIO_OIT])
    largos = pwt([*LARGOS, (QUIEBRE, fin_pwt)])
    reciente = oit([(TRAMOS[-1][1], fin_oit)])
    spec = ChartSpec(
        chart_id="d1/crecimiento-mex",
        question=("¿Cuánto del crecimiento del PIB por persona de México corresponde a productividad, a "
                  "ocupación y a edad de la población?"),
        indicators=list(INDICADORES.values()),
        caveats=[
            "Es una identidad contable: reparte el crecimiento entre tres partes que suman el total, pero no "
            "explica por qué cambió cada una.",
            "Productividad es PIB por persona ocupada, no por hora. Puede bajar sin que nadie produzca "
            "menos, si los empleos que se suman producen poco, como pasa con parte del empleo informal.",
            "Edad de trabajar es tener 15 años o más, sin límite superior: el envejecimiento no aparece aquí "
            "como una resta.",
            "Antes de los noventa, el empleo se estima a partir de censos cada diez años. El de 1980 se ha "
            "criticado por contar trabajadores de más (Rendón y Salas, 1986, Estudios Demográficos y "
            "Urbanos). Si así fue, la productividad creció más en los setenta y cayó más en los ochenta de "
            "lo que muestra la gráfica, pero no cambia el sentido.",
            "El resultado depende de los años elegidos: la línea delgada muestra el rango al mover un año el "
            "inicio o el final. En los últimos dos periodos ese rango incluye 2020, el año de la pandemia.",
            "Las dos fuentes no son independientes: usan las mismas cuentas nacionales y población, y la "
            "Penn World Table toma de la OIT el empleo desde 2019. Coincidir no descarta un error común.",
            f"La Penn World Table llega a {fin_pwt}. Los años {int(fin_pwt) + 1} y siguientes usan población "
            "proyectada y PIB que aún se revisa.",
            "Penn World Table 11.0: Feenstra, Inklaar y Timmer (2015), «The Next Generation of the Penn "
            "World Table», American Economic Review, 105(10), 3150-3182, www.ggdc.net/pwt.",
        ],
        transformations=[
            LineageStep("descomposicion_ingreso@1", {"fuente": "Penn World Table", "tramos": tramos},
                        [INDICADORES[s] for s in (S_PIB, S_OCUPADOS, S_POB, S_MENORES)]).to_dict(),
            LineageStep("descomposicion_ingreso@1", {
                "fuente": "OIT y Banco Mundial", "pib": "PIB por persona × población",
                "ocupados": "tasa de ocupación × población de 15 años y más"},
                [INDICADORES[s] for s in (S_PIB_PC, S_TASA, S_POB, S_MENORES)]).to_dict()],
        series_usadas=list(INDICADORES),
        advertir_fuentes=False,
    )
    write_chart(paths, catalog, spec, {"partes": propios, "contraste": contraste, "largos": largos,
                                       "reciente": reciente}, extra={"foco": FOCO})
    return [spec.chart_id]
