"""Posición relativa de México en América Latina y el Caribe (gráfica 1.6 del dashboard D1).

Los diez indicadores y la regla de años se fijaron antes de calcular la posición de México; de los candidatos
solo se revisó cuántos países tenían dato.
"""

from __future__ import annotations

from dataclasses import dataclass

import polars as pl

from observatorio.catalog import Catalog
from observatorio.paths import Paths
from observatorio.transform import LineageStep, get_transform
from observatorio.viz_data.common import ChartSpec, write_chart

FOCO, INICIO, TOLERANCIA, RECIENTES = "MEX", 2000, 2, 2
S_PIB_FMI = "fmi_weo:NGDPRPPPPC"   # contraste del PIB por persona


@dataclass(frozen=True)
class Comparado:
    id: str
    nombre: str
    indicador: str
    serie: str
    unidad: str
    decimales: int = 1
    hasta: int | None = None      # último año que es estimación y no proyección
    encuesta: bool = False        # la encuesta de México cambió dentro del periodo


# WPP 2024: desde 2024 son proyecciones de la ONU.
INDICADORES = [
    Comparado("pib", "PIB por persona", "eco.actividad.ingreso_pc.pib_pc_ppa", "wb_wdi:NY.GDP.PCAP.PP.KD",
              "US$ PPA", 0),
    Comparado("ocupacion", "Tasa de ocupación", "eco.laboral.ocupacion.tasa_oit", "wb_wdi:SL.EMP.TOTL.SP.ZS",
              "%"),
    Comparado("vida", "Esperanza de vida", "dem.mortalidad.longevidad.esperanza_vida",
              "wb_wdi:SP.DYN.LE00.IN", "años", hasta=2023),
    Comparado("infancia", "Muertes antes de los 5 años", "dem.mortalidad.infancia.menores_5",
              "wb_wdi:SH.DYN.MORT", "por 1,000"),
    Comparado("secundaria", "Secundaria terminada", "bie.educacion.terminacion.secundaria",
              "wb_wdi:SE.SEC.CMPT.LO.ZS", "%"),
    Comparado("internet", "Uso de internet", "tec.digital.acceso.usuarios_internet", "wb_wdi:IT.NET.USER.ZS",
              "%"),
    Comparado("pobreza", "Pobreza", "bie.pobreza.internacional.linea_830",
              "wb_pip:pobreza_8.30.ingreso.nacional", "%", encuesta=True),
    Comparado("gini", "Desigualdad (Gini)", "bie.desigualdad.ingreso.gini_encuestas",
              "wb_pip:gini.ingreso.nacional", "puntos", encuesta=True),
    Comparado("homicidio", "Homicidios", "seg.violencia_letal.homicidio.tasa", "wb_wdi:VC.IHR.PSRC.P5",
              "por 100 mil"),
    Comparado("democracia", "Democracia electoral", "pol.democracia.indices.electoral", "vdem:v2x_polyarchy",
              "de 0 a 1", 2),
]


def _signo(x: float) -> int:
    return (x > 0) - (x < 0)


def comparar(values: pl.DataFrame, grupos: dict[str, list[str]], principal: str) -> dict | None:
    """Posición en el grupo principal y si el sentido del cambio se sostiene con otros años y otro grupo.

    `firme` exige el mismo sentido en todas las combinaciones: inicio de 1998 a 2002, final en cualquiera de
    los tres últimos años con dato de México y cada uno de los grupos.
    """
    posicion = get_transform("posicion_grupo@1")
    fin = int(values.filter(pl.col("geo_id") == FOCO)["period"].max())
    base = posicion(values, grupos[principal], FOCO, INICIO, fin, TOLERANCIA)
    if base is None:
        return None
    cambios: dict[str, list[float]] = {}
    for nombre, miembros in grupos.items():
        pruebas = (posicion(values, miembros, FOCO, i, f, TOLERANCIA)
                   for i in range(INICIO - TOLERANCIA, INICIO + TOLERANCIA + 1)
                   for f in range(fin - RECIENTES, fin + 1))
        cambios[nombre] = [r["fin"]["posicion"] - r["inicio"]["posicion"] for r in pruebas if r]
    sentidos = {_signo(c) for lista in cambios.values() for c in lista}
    return {**base, "firme": len(sentidos) == 1 and 0 not in sentidos,
            "cambio_min": min(cambios[principal]), "cambio_max": max(cambios[principal])}


def build(paths: Paths, catalog: Catalog, obs: pl.DataFrame, alc: list[str], grandes: list[str]) -> list[str]:
    grupos = {"G.ALC_CEPAL33": alc, "G.ALC_GRANDES": sorted(set(grandes) | {FOCO})}
    filas, paises, usados, prepandemia = [], [], [], None
    for c in INDICADORES:
        v = obs.filter((pl.col("series_id") == c.serie) & pl.col("geo_id").is_in(alc))
        if c.hasta:
            v = v.filter(pl.col("period") <= str(c.hasta))
        r = comparar(v, grupos, "G.ALC_CEPAL33") if v.height else None
        if r is None:
            continue
        a, b = r["inicio"], r["fin"]
        if c.id == "vida":
            prepandemia = get_transform("posicion_grupo@1")(v, alc, FOCO, INICIO, 2019, TOLERANCIA)
        usados.append(c)
        filas.append({
            "id": c.id, "nombre": c.nombre, "unidad": c.unidad, "decimales": c.decimales, "firme": r["firme"],
            "otros": r["otros"], "periodo_inicio": a["periodo"], "periodo_fin": b["periodo"],
            "posicion_inicio": a["posicion"], "posicion_fin": b["posicion"],
            "menores_inicio": a["menores"], "menores_fin": b["menores"],
            "valor_inicio": a["valor"], "valor_fin": b["valor"],
            "mediana_inicio": a["mediana"], "mediana_fin": b["mediana"],
            "cambio_min": r["cambio_min"], "cambio_max": r["cambio_max"], "encuesta": c.encuesta})
        paises += [{"indicador": c.id, "pais": catalog.geo_name(p["geo_id"]), **p} for p in r["paises"]]
    if not filas:
        return []
    ids = [c.indicador for c in usados]
    contraste, series_fmi = [], []
    fmi = obs.filter((pl.col("series_id") == S_PIB_FMI) & pl.col("geo_id").is_in(alc))
    pib = next((f for f in filas if f["id"] == "pib"), None)
    if pib and fmi.height:
        otra = get_transform("posicion_grupo@1")(fmi, alc, FOCO, INICIO, int(pib["periodo_fin"]), TOLERANCIA)
        contraste = [f"Con los datos del FMI, la posición de México en PIB por persona pasa de "
                     f"{otra['inicio']['posicion']:.0f} a {otra['fin']['posicion']:.0f} %, frente a "
                     f"{pib['posicion_inicio']:.0f} a {pib['posicion_fin']:.0f} % con los del Banco Mundial."]
        series_fmi = [S_PIB_FMI]
    spec = ChartSpec(
        chart_id="d1/posicion-alc",
        question=("¿En qué indicadores cambió la posición de México dentro de América Latina y el Caribe "
                  "desde 2000?"),
        indicators=ids,
        caveats=[
            "La posición es relativa: puede bajar aunque México avance, si otros avanzan más. Estar arriba "
            "solo significa tener un valor más alto, no uno mejor.",
            "Los indicadores no se promedian ni se resumen en una posición general. Se eligieron antes de "
            "calcular la posición de México; otra selección mostraría otro panorama.",
            "Cada país cuenta igual: Granada pesa lo mismo que Brasil. Por eso un cambio solo se considera "
            "firme si también ocurre entre los países de más de 10 millones de habitantes.",
            "Solo se comparan países con dato en ambos años, con dos años de margen. En pobreza y "
            "desigualdad son pocos, porque se exige una encuesta nacional de ingreso.",
            "En pobreza y desigualdad, la encuesta de México cambió en 2016: el valor de 2000 y el actual "
            "no son del todo comparables.",
            "Una diferencia pequeña puede mover varios lugares cuando muchos países tienen valores "
            "parecidos.",
            "Esperanza de vida, muertes antes de los 5 años y ocupación son estimaciones modeladas; la "
            "democracia electoral es un índice de expertos con márgenes de incertidumbre que aquí no se "
            "muestran.",
            "La calidad del registro de homicidios varía entre países y mejoró en varios desde 2000.",
            *contraste,
            *([f"La pandemia redujo la esperanza de vida de forma distinta en cada país. En 2019, antes, "
               f"México superaba al {prepandemia['fin']['posicion']:.0f} % de los demás países en ese "
               f"indicador."]
              if prepandemia else []),
        ],
        transformations=[LineageStep(
            "posicion_grupo@1", {"grupo": "G.ALC_CEPAL33", "contraste": "G.ALC_GRANDES", "foco": FOCO,
                                 "inicio": INICIO, "fin": "último año con dato de México",
                                 "tolerancia": TOLERANCIA}, ids).to_dict()],
        groups=grupos,
        series_usadas=[*(c.serie for c in usados), *series_fmi],
        advertir_fuentes=False,
    )
    write_chart(paths, catalog, spec, {"posiciones": pl.DataFrame(filas), "paises": pl.DataFrame(paises)},
                extra={"foco": FOCO})
    return [spec.chart_id]
