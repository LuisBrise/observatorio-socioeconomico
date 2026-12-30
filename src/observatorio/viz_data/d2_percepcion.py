"""Sección de percepción del dashboard D2 (las dos tarjetas están en `d2.SECCIONES`).

Tres gráficas: hogar frente a país (ENCO), colonia frente a estado (ENVIPE) y percepción de inseguridad junto
a víctimas de delitos y homicidios. La percepción nunca se presenta como medida de incidencia.
"""

from __future__ import annotations

import polars as pl

from observatorio.catalog import Catalog
from observatorio.paths import Paths
from observatorio.pipeline import read_lock
from observatorio.transform import LineageStep, get_transform
from observatorio.viz_data.common import ChartSpec, write_chart

FOCO = "MEX"
CONFIANZA = "eco.expectativas.confianza"
INSEGURIDAD = "seg.percepcion.inseguridad"
VICTIMAS = "seg.victimizacion.prevalencia.personas"
HOMICIDIOS = "seg.violencia_letal.homicidio.defunciones"
TASA_HOMICIDIOS = "seg.violencia_letal.homicidio.tasa_inegi"
POBLACION = "dem.poblacion.tamano.total"
MARGEN = ("Son encuestas: tienen margen de error, que la API de INEGI no incluye. Un cambio pequeño entre "
          "dos periodos puede deberse al azar de la muestra.")
COLUMNAS = ("geo_id", "period", "period_start", "value", "obs_status")


def _serie(obs: pl.DataFrame, catalog: Catalog, indicador: str) -> pl.DataFrame:
    sid = catalog.indicators[indicador].series[0]
    return (obs.filter((pl.col("series_id") == sid) & (pl.col("geo_id") == FOCO))
            .select(COLUMNAS).sort("period_start"))


def comparar_pares(cerca: pl.DataFrame, lejos: pl.DataFrame) -> dict:
    """Último dato de las dos series y en cuántos periodos lo cercano estuvo por encima de lo lejano."""
    j = cerca.join(lejos, on="period", suffix="_lejos").sort("period")
    dif = j["value"] - j["value_lejos"]
    return {"periodo": j["period"][-1], "desde": j["period"][0], "cerca": j["value"][-1],
            "lejos": j["value_lejos"][-1], "periodos": j.height, "cerca_mayor": int((dif > 0).sum()),
            "lejos_mayor": int((dif < 0).sum())}


def resumen_maximo(serie: pl.DataFrame) -> dict:
    """Máximo (el más reciente si se repite), último dato y cambio relativo entre los dos."""
    s = serie.sort("period_start")
    ultimo = s.row(-1, named=True)
    maximo = s.filter(pl.col("value") == s["value"].max()).row(-1, named=True)
    return {"maximo": maximo["value"], "maximo_periodo": maximo["period"], "ultimo": ultimo["value"],
            "ultimo_periodo": ultimo["period"], "preliminar": ultimo["obs_status"] == "P",
            "cambio_pct": (ultimo["value"] / maximo["value"] - 1) * 100}


def _apilar(partes: dict[str, pl.DataFrame]) -> pl.DataFrame:
    return pl.concat([df.select(pl.lit(k).alias("serie"), "period", "value", "obs_status")
                      for k, df in partes.items()])


def _economia(paths: Paths, catalog: Catalog, obs: pl.DataFrame) -> str:
    ids = [f"{CONFIANZA}.hogar_hoy", f"{CONFIANZA}.pais_hoy"]
    hogar, pais = (_serie(obs, catalog, i) for i in ids)
    spec = ChartSpec(
        chart_id="d2/percepcion-economia",
        question="¿Cómo ve la gente la situación económica de su hogar y la del país, frente a hace un año?",
        indicators=ids,
        caveats=[
            "Escala de 0 a 100: «mucho mejor» vale 100, «mejor» 75, «igual» 50, «peor» 25 y «mucho peor» 0. "
            "Cada "
            "punto es el promedio de las respuestas, no un porcentaje de personas.",
            "Cada respuesta compara con los 12 meses anteriores: una línea estable por debajo de 50 "
            "significa que, en "
            "promedio, la gente responde una y otra vez que está peor que hace un año.",
            "La encuesta cubre 32 ciudades, no las zonas rurales.",
            "De abril a julio de 2020 los datos vienen de una encuesta telefónica. INEGI advierte que no son "
            "estrictamente comparables con el resto.",
            "Series desestacionalizadas por INEGI: cambian un poco hacia atrás cada mes.",
            MARGEN,
        ],
    )
    write_chart(paths, catalog, spec, {"serie": _apilar({"hogar": hogar, "pais": pais})},
                extra={"resumen": comparar_pares(hogar, pais)})
    return spec.chart_id


def _cercania(paths: Paths, catalog: Catalog, obs: pl.DataFrame) -> str:
    niveles = ("colonia", "municipio", "entidad")
    ids = [f"{INSEGURIDAD}.{n}" for n in niveles]
    a_porcentaje = get_transform("tasa_a_porcentaje@1")
    series = {n: a_porcentaje(_serie(obs, catalog, i)) for n, i in zip(niveles, ids, strict=True)}
    spec = ChartSpec(
        chart_id="d2/percepcion-cercania",
        question="¿Cuántas personas consideran inseguros su colonia, su municipio y su estado?",
        indicators=ids,
        caveats=[
            "Mide percepción, no delitos.",
            "Se pregunta en marzo y abril de cada año; en 2020, solo en marzo, y en 2026, de febrero a "
            "abril.",
            "En zonas rurales la pregunta es por la localidad, no por la colonia.",
            MARGEN,
        ],
        transformations=[LineageStep("tasa_a_porcentaje@1", {"por": 100_000}, ids).to_dict()],
    )
    write_chart(paths, catalog, spec, {"serie": _apilar(series)},
                extra={"resumen": comparar_pares(series["colonia"], series["entidad"])})
    return spec.chart_id


def _delitos(paths: Paths, catalog: Catalog, obs: pl.DataFrame) -> str:
    a_porcentaje = get_transform("tasa_a_porcentaje@1")
    entidad, ciudad = f"{INSEGURIDAD}.entidad", f"{INSEGURIDAD}.ciudad"
    percibe, victimas = (a_porcentaje(_serie(obs, catalog, i)) for i in (entidad, VICTIMAS))
    conteo = _serie(obs, catalog, HOMICIDIOS)
    poblacion = _serie(obs, catalog, POBLACION).drop("obs_status")
    homicidios = (get_transform("per_capita@1")(conteo.drop("obs_status"), poblacion, escala=100_000)
                  .join(conteo.select("period", "obs_status"), on="period")
                  .filter(pl.col("period") >= victimas["period"].min()))
    series = {"estado": percibe, "ciudad": _serie(obs, catalog, ciudad), "victimas": victimas,
              "homicidios": homicidios.select(COLUMNAS)}
    textos = {
        "estado": ("Consideran inseguro su estado", "% de personas de 18 años y más",
                   "Percepción · todo el país"),
        "ciudad": ("Consideran insegura su ciudad", "% de personas de 18 años y más",
                   "Percepción · ciudades de la encuesta"),
        "victimas": ("Fueron víctimas de algún delito", "% de personas de 18 años y más en el año",
                     "Experiencia · todo el país"),
        "homicidios": ("Homicidios", "por cada 100 mil habitantes en el año", "Registro · todo el país"),
    }
    prelim = homicidios.filter(pl.col("obs_status") == "P")["period"].to_list()
    spec = ChartSpec(
        chart_id="d2/percepcion-delitos",
        question="¿La percepción de inseguridad se mueve junto con los delitos y los homicidios?",
        indicators=[entidad, ciudad, VICTIMAS, TASA_HOMICIDIOS, HOMICIDIOS, POBLACION],
        caveats=[
            "Cada panel tiene su propia escala, que empieza en cero: compara la forma de las líneas, no su "
            "altura.",
            "Que dos medidas suban o bajen a la vez no prueba que una cause a la otra.",
            "El cambio desde el máximo siempre es una baja, por construcción. Sirve para comparar cuánto "
            "bajó cada medida, no para evaluar el periodo completo.",
            "La encuesta de víctimas incluye los delitos que no se denunciaron, pero no los homicidios, "
            "porque pregunta a las propias víctimas y a sus hogares. Cuenta personas, no delitos.",
            "Las cuatro medidas no se refieren a la misma fecha: la percepción por estado es de marzo y "
            "abril; la de ciudades, de cada trimestre, y las víctimas y los homicidios, del año completo.",
            "La percepción en ciudades no tiene dato en el segundo trimestre de 2020 (la encuesta se "
            "canceló).",
            *([f"Homicidios: cifra preliminar en {', '.join(prelim)}."] if prelim else []),
            MARGEN,
        ],
        transformations=[
            LineageStep("tasa_a_porcentaje@1", {"por": 100_000}, [entidad, VICTIMAS]).to_dict(),
            LineageStep("per_capita@1", {"poblacion": POBLACION, "escala": 100_000},
                        [HOMICIDIOS, POBLACION]).to_dict(),
        ],
        series_usadas=[catalog.indicators[i].series[0]
                       for i in (entidad, ciudad, VICTIMAS, HOMICIDIOS, POBLACION)],
    )
    paneles = [{"id": k, "titulo": t, "unidad": u, "tipo": tipo, **resumen_maximo(series[k])}
               for k, (t, u, tipo) in textos.items()]
    write_chart(paths, catalog, spec, {"serie": _apilar(series)}, extra={"paneles": paneles})
    return spec.chart_id


def build(paths: Paths, catalog: Catalog, obs: pl.DataFrame) -> list[str]:
    lock = read_lock(paths)
    built = []
    if "inegi_enco" in lock:
        built.append(_economia(paths, catalog, obs))
    if "inegi_envipe" in lock:
        built.append(_cercania(paths, catalog, obs))
    if {"inegi_envipe", "inegi_ensu", "inegi_homicidios"} <= lock.keys():
        built.append(_delitos(paths, catalog, obs))
    return built
