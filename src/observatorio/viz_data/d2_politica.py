"""Sección de política e instituciones del dashboard D2 (contexto anual, fuera del mapa mensual).

Cuatro piezas: tarjetas, participación electoral (cifras citadas), opinión sobre cada autoridad (ENVIPE) y
expertos (V-Dem) frente a encuestas (INEGI) en corrupción y tribunales. Expertos y encuestas miden cosas
distintas: se muestran juntos, nunca promediados ni restados.
"""

from __future__ import annotations

import polars as pl
import yaml

from observatorio.catalog import Catalog
from observatorio.paths import Paths
from observatorio.pipeline import read_lock
from observatorio.transform import LineageStep, get_transform
from observatorio.viz_data.common import ChartSpec, write_chart
from observatorio.viz_data.d2_demografia import DESDE, TarjetaAnual, _consultado, _fila
from observatorio.viz_data.d2_percepcion import MARGEN, _apilar, _serie
from observatorio.viz_data.d3 import _con_intervalo, _supera_margen

FOCO = "MEX"
DEMOCRACIA = "pol.democracia.indices.electoral"
JUDICIAL = "pol.democracia.componentes.control_judicial"
CORRUPCION_EXPERTOS = "pol.estado_derecho.corrupcion.indice_expertos"
TRAMITES = "pol.estado_derecho.corrupcion.tramites"
SERVICIOS = "pol.opinion.servicios.basicos"
SATISFACCION_TRAMITES = "pol.opinion.servicios.tramites"
CIFRA_OCULTA = "seg.justicia.cifra_oculta.delitos"
AUTORIDADES = {  # id → (título del panel, nombre dentro de una frase)
    "marina": ("Marina", "la Marina"),
    "ejercito": ("Ejército", "el Ejército"),
    "fgr": ("Fiscalía General (FGR)", "la Fiscalía General"),
    "policia_ministerial": ("Policía ministerial", "la policía ministerial"),
    "jueces": ("Jueces", "el conjunto de juezas y jueces"),
    "policia_estatal": ("Policía estatal", "la policía estatal"),
    "ministerio_publico": ("Ministerio Público", "el Ministerio Público"),
    "policia_municipal": ("Policía municipal", "la policía municipal"),
    "transito": ("Policía de tránsito", "la policía de tránsito"),
}
UMBRAL = 2.0  # puntos: un cambio menor entre dos encuestas se describe como «casi igual»
DATASETS = ("vdem", "inegi_encig", "inegi_envipe")
SIN_ESCALA = "Expertos y encuestas miden cosas distintas, en escalas distintas: no se restan ni promedian."


def _id(medida: str, autoridad: str) -> str:
    return f"pol.estado_derecho.autoridades.{medida}_{autoridad}"


def extremos(serie: pl.DataFrame) -> dict:
    """Primer y último dato de una serie y el cambio entre los dos."""
    s = serie.sort("period_start")
    a, b = s.row(0, named=True), s.row(-1, named=True)
    return {"desde": a["period"], "inicio": a["value"], "periodo": b["period"], "fin": b["value"],
            "cambio": b["value"] - a["value"]}


def comparar_margen(indice: pl.DataFrame, desde: str) -> dict:
    """Índice de expertos en `desde` y en su último año, con intervalos, y si el cambio los supera."""
    s = indice.sort("period")
    a, b = s.filter(pl.col("period") == desde).row(0, named=True), s.row(-1, named=True)
    campos = ("period", "value", "bajo", "alto")
    return {"inicio": {k: a[k] for k in campos}, "fin": {k: b[k] for k in campos},
            "supera_margen": _supera_margen(a, b), "sube": b["value"] > a["value"]}


def participacion(cita: dict) -> dict:
    """Porcentaje de la lista nominal que votó en cada elección y promedio por tipo de elección."""
    filas = [{**e, "valor": e["votos"] / e["lista"] * 100} for e in cita["elecciones"]]
    por_tipo = {t: [f["valor"] for f in filas if f["tipo"] == t] for t in ("presidencial", "intermedia")}
    return {"filas": filas,
            "promedios": {t: {"valor": sum(v) / len(v), "n": len(v)} for t, v in por_tipo.items()},
            "judicial": cita["judicial"]}


def build(paths: Paths, catalog: Catalog, obs: pl.DataFrame) -> list[str]:
    if any(d not in read_lock(paths) for d in DATASETS):
        return []  # datos aún no fijados: la página muestra un aviso
    return [_tarjetas(paths, catalog, obs), _participacion(paths, catalog),
            _autoridades(paths, catalog, obs), _expertos(paths, catalog, obs)]


def _indice(obs: pl.DataFrame, catalog: Catalog, indicador: str) -> pl.DataFrame:
    return _con_intervalo(obs, catalog, indicador).filter(pl.col("geo_id") == FOCO)


def _tarjetas(paths: Paths, catalog: Catalog, obs: pl.DataFrame) -> str:
    def anual(indicador: str) -> dict[str, tuple[float, str]]:
        s = _serie(obs, catalog, indicador)
        return {p: (v, e) for p, v, e in s.select("period", "value", "obs_status").iter_rows()}

    def sid(indicador: str) -> str:
        return catalog.indicators[indicador].series[0]

    democracia = _indice(obs, catalog, DEMOCRACIA)
    reciente = democracia["period"].max()
    margen = comparar_margen(democracia, str(int(reciente) - 1))
    tramites = anual(TRAMITES)
    tarjetas = [
        TarjetaAnual("democracia", "Democracia electoral (juicio de expertos)", anual(DEMOCRACIA),
                     sid(DEMOCRACIA), "de 0 a 1", cambio_en="abs", decimales=2, unidad_cambio="puntos",
                     detalle=f"Margen de incertidumbre: {margen['fin']['bajo']:.2f} a "
                             f"{margen['fin']['alto']:.2f}. El cambio en un año "
                             + ("supera" if margen["supera_margen"] else "cabe dentro de") + " ese margen.",
                     nota="Índice de V-Dem. El detalle por componente y por país está en el tablero "
                          "Democracia e instituciones."),
        TarjetaAnual("tramites", "Vivieron corrupción al hacer un trámite", tramites, sid(TRAMITES),
                     "por cada 100 habitantes", cambio_en="abs", decimales=1, escala=1e-3, paso=2,
                     unidad_cambio="por cada 100",
                     nota="Ciudades de 100 mil habitantes o más. Cuenta a quienes tuvieron contacto con una "
                          "persona servidora pública y vivieron al menos un acto de corrupción."
                          + (" INEGI señala que el alza de 2023 a 2025 es estadísticamente significativa."
                             if max(tramites) == "2025" else "")),
        TarjetaAnual("servicios", "Satisfacción con los servicios públicos", anual(SERVICIOS),
                     sid(SERVICIOS), "%", cambio_en="pp", decimales=1, paso=2,
                     nota="Servicios básicos, como agua o policía, y bajo demanda, como salud o educación. "
                          "Ciudades de 100 mil habitantes o más."),
        TarjetaAnual("satisfaccion-tramites", "Satisfacción al hacer trámites y pagos",
                     anual(SATISFACCION_TRAMITES), sid(SATISFACCION_TRAMITES), "%", cambio_en="pp",
                     decimales=1, paso=2,
                     nota="Opinión sobre los trámites que la persona hizo. Ciudades de 100 mil habitantes o "
                          "más."),
        TarjetaAnual("cifra-oculta", "Delitos sin denuncia o sin carpeta de investigación",
                     anual(CIFRA_OCULTA), sid(CIFRA_OCULTA), "%", cambio_en="pp", decimales=1,
                     nota="INEGI la llama cifra oculta. Todo el país; no incluye homicidios."),
    ]
    filas, lineas = [], []
    for t in tarjetas:
        fila, linea = _fila(t, _consultado(paths, t.series_id))
        filas.append(fila)
        lineas += linea
    usados = [DEMOCRACIA, TRAMITES, SERVICIOS, SATISFACCION_TRAMITES, CIFRA_OCULTA]
    spec = ChartSpec(
        chart_id="d2/politica",
        question="¿Cómo cambian la democracia electoral, la corrupción en trámites, los servicios públicos y "
                 "la denuncia de delitos en México?",
        indicators=usados,
        caveats=[
            "La democracia electoral es un juicio de expertos con un margen de 68 %. Lo demás viene de "
            "encuestas de INEGI.",
            "La encuesta de trámites y servicios (ENCIG) se levanta cada dos años y no cubre localidades de "
            "menos de 100 mil habitantes. En 2023 no se pudo hacer en Acapulco por el huracán Otis.",
            f"Cambio típico: mediana del cambio absoluto entre dos datos seguidos desde {DESDE}, o desde el "
            "primer dato si es posterior.",
            MARGEN,
        ],
        transformations=[LineageStep("tasa_a_porcentaje@1", {"por": 100_000}, [TRAMITES]).to_dict()],
        series_usadas=[sid(i) for i in usados],
        periodos=sorted({f["periodo"] for f in filas}),
        advertir_fuentes=False,
    )
    write_chart(paths, catalog, spec, {"lineas": pl.DataFrame(lineas)},
                extra={"seccion": "Política e instituciones", "tarjetas": filas})
    return spec.chart_id


def _participacion(paths: Paths, catalog: Catalog) -> str:
    cita = yaml.safe_load((paths.catalog / "citas" / "participacion_mex.yaml").read_text(encoding="utf-8"))
    datos = participacion(cita)
    spec = ChartSpec(
        chart_id="d2/politica-participacion",
        question="¿Qué parte de la lista nominal vota en las elecciones federales?",
        indicators=[],
        caveats=[
            "Votos entre personas inscritas en la lista nominal. Quien no tiene credencial vigente no "
            "cuenta: respecto a toda la población adulta, el porcentaje sería distinto.",
            "En años presidenciales se usa la votación para Presidencia; en los intermedios, la de "
            "diputaciones.",
            "Empieza en 1997 porque en 1991 y 1994 International IDEA y el INE publican cifras distintas.",
            "Son cifras citadas de International IDEA, no una serie descargada. Los votos de 2018, 2021 y "
            "2024 y el porcentaje de 2003 coinciden con los del INE.",
            "La elección judicial de 2025 no está en la gráfica: fue la primera de su tipo y no renovó la "
            "Presidencia ni el Congreso.",
        ],
        periodos=[f["anio"] for f in datos["filas"]],
        advertir_fuentes=False,
        citas=[{**{k: cita[k] for k in ("fuente", "url", "referencia")},
                "consultado": f"{cita['consultado']:%d/%m/%Y}",
                "archivo": "catalog/citas/participacion_mex.yaml"}],
    )
    filas = pl.DataFrame(datos.pop("filas"))
    write_chart(paths, catalog, spec, {"filas": filas}, extra=datos)
    return spec.chart_id


def _autoridades(paths: Paths, catalog: Catalog, obs: pl.DataFrame) -> str:
    medidas = ("efectividad", "corrupcion")
    series = {(a, m): _serie(obs, catalog, _id(m, a)) for a in AUTORIDADES for m in medidas}
    paneles = [{"id": a, "titulo": titulo, "nombre": nombre, **{m: extremos(series[a, m]) for m in medidas}}
               for a, (titulo, nombre) in AUTORIDADES.items()]
    paneles.sort(key=lambda p: -p["efectividad"]["fin"])
    tabla = pl.concat([_apilar({m: series[a, m]}).with_columns(pl.lit(a).alias("panel"))
                       for a in AUTORIDADES for m in medidas])
    ids = [_id(m, a) for a in AUTORIDADES for m in medidas]
    spec = ChartSpec(
        chart_id="d2/politica-autoridades",
        question="¿Qué opina la gente de cada autoridad de seguridad y justicia?",
        indicators=ids,
        caveats=[
            "Son opiniones, no mediciones del desempeño ni de actos de corrupción.",
            "Cada porcentaje se calcula entre quienes identifican a esa autoridad, no entre toda la "
            "población.",
            "Las dos preguntas son independientes: una misma persona puede considerar que una autoridad es "
            "efectiva y también corrupta.",
            "Faltan la Guardia Nacional y la Fuerza Aérea, porque la API de INEGI no tiene sus series, y la "
            "Policía Federal, que dejó de existir.",
            "La Fiscalía General aparece desde 2014; hasta 2018 era la Procuraduría (PGR). De la policía de "
            "tránsito, la pregunta sobre corrupción empieza en 2013.",
            MARGEN,
        ],
        advertir_fuentes=False,
    )
    write_chart(paths, catalog, spec, {"serie": tabla}, extra={"paneles": paneles, "umbral": UMBRAL})
    return spec.chart_id


def _expertos(paths: Paths, catalog: Catalog, obs: pl.DataFrame) -> str:
    """Dos temas, dos miradas. Cada tema empieza en el primer año con encuesta."""
    ef, co = _id("efectividad", "jueces"), _id("corrupcion", "jueces")
    gente = {"tramites": get_transform("tasa_a_porcentaje@1")(_serie(obs, catalog, TRAMITES)),
             "jueces_efectivos": _serie(obs, catalog, ef), "jueces_corruptos": _serie(obs, catalog, co)}
    indices = {"corrupcion": _indice(obs, catalog, CORRUPCION_EXPERTOS),
               "tribunales": _indice(obs, catalog, JUDICIAL)}
    primera = {"corrupcion": gente["tramites"]["period"].min(),
               "tribunales": gente["jueces_efectivos"]["period"].min()}
    inicio = min(primera.values())
    indices = {k: v.filter(pl.col("period") >= inicio) for k, v in indices.items()}
    temas = {}
    for k, s in indices.items():
        temas[k] = {"expertos": comparar_margen(s, primera[k])}
        if primera[k] != inicio:  # la conclusión puede depender del año inicial: se dice
            temas[k]["alterno"] = comparar_margen(s, inicio)
    temas["corrupcion"]["gente"] = extremos(gente["tramites"])
    temas["tribunales"]["gente"] = extremos(gente["jueces_efectivos"])
    temas["tribunales"]["corruptos"] = extremos(gente["jueces_corruptos"])
    tabla = pl.concat([
        *[s.select(pl.lit(k).alias("serie"), "period", "value", "bajo", "alto") for k, s in indices.items()],
        *[s.select(pl.lit(k).alias("serie"), "period", "value", pl.lit(None, pl.Float64).alias("bajo"),
                   pl.lit(None, pl.Float64).alias("alto")) for k, s in gente.items()]])
    usados = [CORRUPCION_EXPERTOS, TRAMITES, JUDICIAL, ef, co]
    spec = ChartSpec(
        chart_id="d2/politica-expertos",
        question="¿Qué ven los expertos y qué dice la gente sobre la corrupción y los tribunales?",
        indicators=usados,
        caveats=[
            SIN_ESCALA,
            "Corrupción: V-Dem abarca al Ejecutivo, al sector público, al Congreso y al Poder Judicial, "
            "incluidos sobornos y desvío de recursos. La encuesta solo capta la que viven las personas al "
            "hacer trámites en ciudades de 100 mil habitantes o más.",
            "Tribunales: V-Dem evalúa si el Ejecutivo acata las sentencias y si los tribunales actúan con "
            "independencia. La encuesta pregunta si las juezas y los jueces son efectivos y si son "
            "corruptos.",
            "El reporte de INEGI de la edición 2025 muestra la corrupción en trámites solo desde 2017. Los "
            "datos de 2013 y 2015 vienen de su API, que no advierte un cambio de método.",
            "La banda es el margen de incertidumbre de V-Dem (68 %). Las encuestas también tienen margen de "
            "error, pero la API de INEGI no lo incluye.",
            "Existe un debate académico sobre si los juicios de expertos exageran el retroceso democrático "
            "reciente (ver el tablero Democracia e instituciones).",
        ],
        transformations=[LineageStep("tasa_a_porcentaje@1", {"por": 100_000}, [TRAMITES]).to_dict()],
        advertir_fuentes=False,
    )
    write_chart(paths, catalog, spec, {"serie": tabla}, extra={"temas": temas})
    return spec.chart_id
