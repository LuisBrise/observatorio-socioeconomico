"""Sección de demografía del dashboard D2 (contexto anual).

Tres piezas: tarjetas con el último dato anual, nacimientos según tres medidas, y una tabla que compara a
INEGI con la ONU. La demografía cambia despacio: sus tarjetas no llevan percentil y no entran en el mapa
mensual.
"""

from __future__ import annotations

from dataclasses import dataclass

import polars as pl
import yaml

from observatorio.catalog import Catalog
from observatorio.paths import Paths
from observatorio.pipeline import read_lock
from observatorio.viz_data.common import ChartSpec, write_chart

FOCO = "MEX"
DESDE = "1994"  # inicio de los registros vitales de INEGI en su API
POBLACION = "dem.poblacion.tamano.total"
VIDA = "dem.mortalidad.longevidad.esperanza_vida"
REGISTRADOS = "dem.fecundidad.nacimientos.registrados"
OCURRIDOS = "dem.fecundidad.nacimientos.ocurridos"
MISMO_ANIO = "dem.fecundidad.nacimientos.ocurridos_mismo_anio"
NAC_ONU = "dem.fecundidad.nacimientos.estimados_onu"
DEFUNCIONES = "dem.mortalidad.defunciones.registradas"
DEF_ONU = "dem.mortalidad.defunciones.estimadas_onu"
HIJOS = "dem.fecundidad.tasa_global.hijos_por_mujer"
EDAD = "dem.poblacion.estructura.edad_mediana"
CENSO = "dem.poblacion.tamano.censal"
INTERCENSAL = "dem.poblacion.tamano.viviendas_particulares"
DATASETS = ("inegi_vitales", "inegi_enr", "onu_wpp_ind")

Serie = dict[str, tuple[float, str]]  # periodo → (valor, estatus)


@dataclass
class TarjetaAnual:
    id: str
    titulo: str
    serie: Serie
    series_id: str
    unidad: str
    nota: str
    cambio_en: str = "%"      # "%" (relativo), "pp" o "abs" (en la unidad de la serie)
    decimales: int = 0
    escala: float = 1.0
    hasta: str = "9999"       # último año que se muestra
    proyeccion_desde: str = "9999"  # a partir de este año la fuente proyecta: la tarjeta lo dice
    paso: int = 1             # años entre un dato y el siguiente (2 en las encuestas bienales)
    unidad_cambio: str | None = None  # si la del valor no sirve para nombrar un cambio
    detalle: str | None = None


def _serie(obs: pl.DataFrame, sid: str) -> Serie:
    f = obs.filter((pl.col("series_id") == sid) & (pl.col("geo_id") == FOCO)).sort("period")
    return {p: (v, e) for p, v, e in f.select("period", "value", "obs_status").iter_rows()}


def _mediana(xs: list[float]) -> float:
    return float(pl.Series(xs).median())


def _fila(t: TarjetaAnual, consultado: str) -> tuple[dict, list[dict]]:
    """Tarjeta anual y su línea. El cambio típico es la mediana del cambio absoluto entre
    dos datos seguidos (`paso` años) desde `DESDE`."""
    serie = {p: v * t.escala for p, (v, _) in t.serie.items() if DESDE <= p <= t.hasta}
    ultimo = max(serie)

    def cambio(p: str) -> float | None:
        previo = serie.get(str(int(p) - t.paso))
        if previo is None:
            return None
        return serie[p] - previo if t.cambio_en in ("abs", "pp") else (serie[p] / previo - 1) * 100

    cambios = [abs(c) for p in serie if (c := cambio(p)) is not None]
    fila = {
        "id": t.id, "titulo": t.titulo, "unidad": t.unidad, "cambio_en": t.cambio_en,
        "decimales": t.decimales, "nota": t.nota, "actualizado_fuente": None, "consultado": consultado,
        "anual": True, "paso": t.paso, "unidad_cambio": t.unidad_cambio, "detalle": t.detalle,
        "percentil": None, "ruptura": None,
        "valor": serie[ultimo], "periodo": ultimo,
        "periodo_texto": ultimo + (" (proyección)" if ultimo >= t.proyeccion_desde else ""),
        "cambio_12m": cambio(ultimo), "cambio_tipico": _mediana(cambios),
        "rango": {"min": min(serie.values()), "max": max(serie.values()), "desde": min(serie)},
    }
    return fila, [{"tarjeta": t.id, "period": p, "value": v} for p, v in sorted(serie.items())]


def _consultado(paths: Paths, sid: str) -> str:
    v = read_lock(paths)[sid.split(":", 1)[0]]["vintage"]
    return f"{v[:4]}-{v[5:7]}-{v[8:10]}"


def comparar(tema: str, periodo: str, inegi: float, onu: float, formato: str,
             proyeccion: bool = False, nota: str = "") -> dict:
    """Fila INEGI vs ONU. La diferencia es relativa a la ONU, salvo en edades (años)."""
    dif = inegi - onu if formato == "edad" else (inegi / onu - 1) * 100
    return {"tema": tema, "periodo": periodo, "inegi": inegi, "onu": onu, "formato": formato,
            "proyeccion": proyeccion, "diferencia": dif, "nota": nota}


def build(paths: Paths, catalog: Catalog, obs: pl.DataFrame) -> list[str]:
    if any(d not in read_lock(paths) for d in DATASETS):
        return []  # datos aún no fijados: la página muestra un aviso
    sid = {i: catalog.indicators[i].series[0]
           for i in (POBLACION, VIDA, REGISTRADOS, OCURRIDOS, MISMO_ANIO, NAC_ONU, DEFUNCIONES, DEF_ONU,
                     HIJOS, EDAD, CENSO, INTERCENSAL)}
    s = {i: _serie(obs, x) for i, x in sid.items()}
    edad_inegi_id = catalog.indicators[EDAD].series[1]
    edad_inegi = _serie(obs, edad_inegi_id)
    ultima = max(p for p, (_, e) in s[NAC_ONU].items() if e == "E")
    enadid = yaml.safe_load((paths.catalog / "citas" / "fecundidad_mex.yaml").read_text(encoding="utf-8"))
    return [_tarjetas(paths, catalog, s, sid, ultima, enadid),
            _nacimientos(paths, catalog, s, sid),
            _fuentes(paths, catalog, s, sid, ultima, enadid, edad_inegi, edad_inegi_id)]


def _tarjetas(paths: Paths, catalog: Catalog, s: dict[str, Serie], sid: dict[str, str], ultima: str,
              enadid: dict) -> str:
    natural = {p: (v - s[DEFUNCIONES][p][0], "A") for p, (v, _) in s[REGISTRADOS].items()
               if p in s[DEFUNCIONES]}
    reciente = max(natural)
    nuevo = enadid["valores"][-1]
    tarjetas = [
        TarjetaAnual("poblacion", "Población", s[POBLACION], sid[POBLACION], "millones", decimales=1,
                     escala=1e-6, hasta=reciente, proyeccion_desde=str(int(ultima) + 1),
                     nota=f"Estimación de la ONU, publicada por el Banco Mundial. Desde {int(ultima) + 1} es "
                          "proyección. INEGI obtiene una cifra algo menor: ver la comparación."),
        TarjetaAnual("nacimientos", "Nacimientos registrados (INEGI)", s[REGISTRADOS], sid[REGISTRADOS],
                     "nacimientos",
                     nota="Cuenta los registros del año, incluidos los de quienes nacieron antes. Para ver "
                          "cuántos "
                          "nacen cada año, mira la gráfica siguiente."),
        TarjetaAnual("defunciones", "Defunciones registradas (INEGI)", s[DEFUNCIONES], sid[DEFUNCIONES],
                     "defunciones",
                     nota="Por todas las causas. Tiende a subir porque la población crece y envejece; el "
                          "pico de "
                          "2020 y 2021 corresponde a la pandemia."),
        TarjetaAnual("natural", "Nacimientos menos defunciones (registrados)", natural, sid[REGISTRADOS],
                     "personas",
                     nota="Cuánto crecería la población sin contar la migración. Es una aproximación, porque "
                          "los "
                          "nacimientos se cuentan al registrarse."),
        TarjetaAnual("hijos", "Hijos por mujer (ONU)", s[HIJOS], sid[HIJOS], "hijos", cambio_en="abs",
                     decimales=2, hasta=ultima,
                     nota="Hijos que tendría una mujer en toda su vida con las tasas de ese año. La encuesta "
                          "de INEGI "
                          f"obtiene menos: {nuevo['valor']:.2f} en promedio de {nuevo['anios'][0]} a "
                          f"{nuevo['anios'][-1]}."),
        TarjetaAnual("vida", "Esperanza de vida al nacer (ONU)", s[VIDA], sid[VIDA], "años", cambio_en="abs",
                     decimales=1, hasta=ultima,
                     nota="Años que viviría un recién nacido si la mortalidad de ese año no cambiara. Una "
                          "crisis "
                          "temporal, como la pandemia, la baja aunque después se recupere."),
    ]
    filas, lineas = [], []
    for t in tarjetas:
        fila, linea = _fila(t, _consultado(paths, t.series_id))
        filas.append(fila)
        lineas += linea
    usados = [POBLACION, REGISTRADOS, DEFUNCIONES, HIJOS, VIDA]
    spec = ChartSpec(
        chart_id="d2/demografia",
        question="¿Cómo cambian la población, los nacimientos, las defunciones y la esperanza de vida en "
                 "México?",
        indicators=usados,
        caveats=[
            "Los datos son anuales y no todos llegan al mismo año: los registros de INEGI llegan a "
            f"{reciente} y las "
            f"estimaciones de la ONU a {ultima}.",
            "Más o menos nacimientos, hijos o defunciones no es bueno ni malo por sí mismo.",
            f"Cambio típico: mediana del cambio absoluto de un año a otro desde {DESDE}.",
        ],
        series_usadas=[sid[i] for i in usados],
        periodos=sorted({f["periodo"] for f in filas}),
        advertir_fuentes=False,
    )
    write_chart(paths, catalog, spec, {"lineas": pl.DataFrame(lineas)},
                extra={"seccion": "Demografía", "tarjetas": filas})
    return spec.chart_id


def _nacimientos(paths: Paths, catalog: Catalog, s: dict[str, Serie], sid: dict[str, str]) -> str:
    fin = max(s[REGISTRADOS])
    filas = [{"serie": clave, "period": p, "value": v, "obs_status": e}
             for clave, ind in (("onu", NAC_ONU), ("registrados", REGISTRADOS), ("ocurridos", OCURRIDOS))
             for p, (v, e) in s[ind].items() if DESDE <= p <= fin]
    ant = str(int(fin) - 1)
    completos = [p for p, (_, e) in s[OCURRIDOS].items() if e != "P"]

    def cambio(ind: str) -> float:
        return (s[ind][fin][0] / s[ind][ant][0] - 1) * 100

    extra = {
        "fin": fin, "anterior": ant,
        "cambio_registrados": cambio(REGISTRADOS), "cambio_mismo_anio": cambio(MISMO_ANIO),
        "de_otros_anios": (1 - s[MISMO_ANIO][fin][0] / s[REGISTRADOS][fin][0]) * 100,
    }
    spec = ChartSpec(
        chart_id="d2/nacimientos",
        question="¿Cuántas personas nacen al año en México, según cómo se cuente?",
        indicators=[REGISTRADOS, OCURRIDOS, MISMO_ANIO, NAC_ONU],
        caveats=[
            f"Los nacimientos ocurridos después de {max(completos)} están incompletos y van a subir: muchas "
            "familias registran a sus hijos uno o dos años después. Los de los años anteriores también suben "
            "un poco "
            "en cada edición.",
            "El registro no incluye a quienes nunca se registran; la estimación de la ONU sí intenta "
            "contarlos, con "
            "un modelo.",
            "La proyección de la ONU se hizo a mediados de 2024 y no usa los datos que INEGI publicó "
            "después. Su "
            "próxima revisión está prevista para julio de 2027.",
            "En 2020 se registraron menos nacimientos y en 2021 más: parte de los registros de 2020 se "
            "aplazó.",
        ],
        series_usadas=[sid[i] for i in (REGISTRADOS, OCURRIDOS, MISMO_ANIO, NAC_ONU)],
        periodos=sorted({f["period"] for f in filas}),
        advertir_fuentes=False,
    )
    write_chart(paths, catalog, spec, {"serie": pl.DataFrame(filas)}, extra=extra)
    return spec.chart_id


def _fuentes(paths: Paths, catalog: Catalog, s: dict[str, Serie], sid: dict[str, str], ultima: str,
             enadid: dict, edad_inegi: Serie, edad_inegi_id: str) -> str:
    completos = sorted(p for p, (_, e) in s[OCURRIDOS].items() if e != "P" and p < ultima)
    primero, ultimo = completos[0], completos[-1]
    encuesta = max(s[INTERCENSAL])
    anios = enadid["valores"][-1]["anios"]
    trienio = f"{anios[0]}–{anios[-1]}"
    censo = max(s[CENSO])
    filas = [
        comparar("Defunciones", ultima, s[DEFUNCIONES][ultima][0], s[DEF_ONU][ultima][0], "conteo"),
        *(comparar("Nacimientos ocurridos", p, s[OCURRIDOS][p][0], s[NAC_ONU][p][0], "conteo")
          for p in (primero, ultimo)),
        *(comparar("Hijos por mujer", f"promedio {v['anios'][0]}–{v['anios'][-1]}", v["valor"],
                   sum(s[HIJOS][a][0] for a in v["anios"]) / len(v["anios"]), "tasa")
          for v in enadid["valores"]),
        comparar("Población", censo, s[CENSO][censo][0], s[POBLACION][censo][0], "conteo"),
        comparar("Población", encuesta, s[INTERCENSAL][encuesta][0], s[POBLACION][encuesta][0], "conteo",
                 proyeccion=encuesta > ultima, nota="INEGI: solo viviendas particulares, al 15 de octubre"),
        comparar("Edad mediana", encuesta, edad_inegi[encuesta][0], s[EDAD][encuesta][0], "edad",
                 proyeccion=encuesta > ultima),
    ]
    usados = [DEFUNCIONES, DEF_ONU, OCURRIDOS, NAC_ONU, HIJOS, CENSO, INTERCENSAL, POBLACION, EDAD]
    spec = ChartSpec(
        chart_id="d2/demografia-fuentes",
        question="¿Coinciden INEGI y la ONU sobre la población de México?",
        indicators=usados,
        caveats=[
            "Que dos fuentes difieran no dice cuál se equivoca. El registro puede perder nacimientos que "
            "nunca se "
            "inscriben; el modelo de la ONU puede tardar en incorporar un cambio reciente.",
            "No son fuentes del todo independientes: la ONU usa, entre otros insumos, censos, encuestas y "
            "registros "
            "nacionales.",
            f"Los nacimientos ocurridos en {ultimo} todavía pueden subir un poco con registros tardíos, pero "
            "la "
            "diferencia es mucho mayor que lo que suele agregarse después de tres años.",
            f"Hijos por mujer: la encuesta de INEGI (ENADID) mide el promedio de tres años; {trienio} "
            "incluye "
            "la pandemia. La cifra se cita de su comunicado.",
            "Falta la otra fuente oficial, CONAPO: su servidor no nos permite descargar la base de forma "
            "automática.",
        ],
        series_usadas=[*(sid[i] for i in usados), edad_inegi_id],
        periodos=sorted({f["periodo"][-4:] for f in filas}),
        advertir_fuentes=False,
    )
    write_chart(paths, catalog, spec, {"filas": pl.DataFrame(filas)},
                extra={"cita": {**{k: enadid[k] for k in ("fuente", "url", "referencia")},
                                "consultado": f"{enadid['consultado']:%d/%m/%Y}"},
                       "nac_primero": primero, "nac_ultimo": ultimo, "anio_registro": max(s[OCURRIDOS])})
    return spec.chart_id
