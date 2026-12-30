"""Datasets de visualización del dashboard D2 · Pulso de México.

Diseño (docs/diseno/09-dashboards-iniciales.md §4): no hay índice compuesto ni semáforo. Cada
indicador se muestra en una tarjeta con su propio contexto histórico: último dato, fecha de la
fuente, línea de los últimos 10 años sobre el rango histórico, percentil del dato actual en su
historia (color neutral) y cambio en 12 meses frente a su rango típico.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass

import polars as pl

from observatorio.catalog import Catalog
from observatorio.ingestion.base import RawStore
from observatorio.paths import Paths
from observatorio.pipeline import indicator_values, load_current, read_lock
from observatorio.transform import LineageStep, get_transform
from observatorio.viz_data.common import ChartSpec, write_chart

VENTANA = "2005-01"  # inicio común de la historia de referencia (la ENOE empieza en 2005)
ANIOS_LINEA = 10
MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]


@dataclass
class Tarjeta:
    id: str
    titulo: str
    indicador: str            # indicador mostrado (puede ser derivado)
    base: str                 # indicador con serie (para la derivación y la fecha de la fuente)
    unidad: str
    # "" = la serie tal cual; "var12" = variación anual; "suma12" = suma de 12 meses;
    # "suma12_real" = suma de 12 meses en pesos constantes (usa `insumos`: tipo de cambio y precios).
    derivar: str = ""
    insumos: tuple[str, ...] = ()
    cambio_en: str = "pp"     # "pp" (puntos) o "%" (variación relativa)
    nota: str = ""
    # Las series con tendencia (índices de nivel) casi siempre están en su máximo: su percentil
    # histórico no informa y no se muestra.
    percentil: bool = True
    decimales: int = 1
    advertencias: tuple[str, ...] = ()


def _mes(period: str) -> str:
    y, m = period.split("-")
    return f"{MESES[int(m) - 1]} {y}"


def _derivar(t: Tarjeta, leer: Callable[[str], pl.DataFrame]
             ) -> tuple[pl.DataFrame, pl.DataFrame | None, str, list[dict]]:
    """Valores que muestra la tarjeta, serie mensual de la que se suman, unidad y transformaciones.

    `leer` devuelve los valores (geo_id, period, period_start, value) de un indicador del catálogo.
    """
    base = leer(t.base)
    if t.derivar == "":
        return base, None, t.unidad, []
    if t.derivar == "var12":
        return (get_transform("var_interanual@1")(base, rezago=12), None, t.unidad,
                [LineageStep("var_interanual@1", {"rezago": 12}, [t.base]).to_dict()])
    pasos, unidad, entrada = [], t.unidad, t.base
    if t.derivar == "suma12_real":
        tc, precios = (leer(i) for i in t.insumos)
        mes = min(x["period"].max() for x in (base, tc, precios))
        params = {"periodo_base": mes, "escala": 0.001}
        base = get_transform("pesos_constantes@1")(base, tc, precios, **params)
        pasos.append(LineageStep("pesos_constantes@1", params, [t.base, *t.insumos]).to_dict())
        unidad, entrada = f"{t.unidad} de {_mes(mes)}", "pesos_constantes@1 (paso anterior)"
    pasos.append(LineageStep("suma_movil@1", {"meses": 12}, [entrada]).to_dict())
    return get_transform("suma_movil@1")(base, meses=12), base, unidad, pasos


def _solo_ultimo_mes(mensual: pl.DataFrame, decimales: int) -> str:
    """Texto con el dato del último mes y su cambio frente al mismo mes del año anterior."""
    m = {r["period"]: r["value"] for r in mensual.to_dicts()}
    ultimo = max(m)
    hace12 = f"{int(ultimo[:4]) - 1}{ultimo[4:]}"
    texto = f"Solo {_mes(ultimo)}: {m[ultimo]:,.{decimales}f}"
    if m.get(hace12):
        cambio = (m[ultimo] / m[hace12] - 1) * 100
        texto += f" ({'−' if cambio < 0 else '+'}{abs(cambio):.1f} % frente a {_mes(hace12)})"
    return texto + "."


def _fecha_fuente(paths: Paths, catalog: Catalog, series_id: str) -> str | None:
    """Fecha de última actualización declarada por la fuente (solo la declara el BIE de INEGI)."""
    dataset_id, codigo = series_id.split(":", 1)
    entry = read_lock(paths).get(dataset_id)
    if not entry:
        return None
    store = RawStore(paths.raw, paths.root)
    carpeta = store.dataset_dir(catalog.datasets[dataset_id].fuente, dataset_id) / entry["vintage"]
    path = carpeta / f"bie_{codigo}.json"
    if not path.exists():
        return None
    texto = json.loads(path.read_text(encoding="utf-8"))["Series"][0].get("LASTUPDATE") or ""
    d, m, y = (texto.split(" ")[0].split("/") + ["", "", ""])[:3]
    return f"{y}-{m}-{d}" if y else None


def _contexto(v: pl.DataFrame, cambio_en: str, rupturas: list[str], con_percentil: bool = True) -> dict:
    """Estadísticos de contexto histórico de una serie mensual (columnas period, period_start, value)."""
    v = v.sort("period_start")
    ultimo = v.row(-1, named=True)
    hist = v.filter(pl.col("period") >= VENTANA)
    ruptura = next((r for r in rupturas if r <= ultimo["period"]), None)
    # Con una ruptura metodológica, la historia anterior no es comparable: sin percentil ni rango.
    comparable = hist if ruptura is None else hist.filter(pl.col("period") >= ruptura)
    n = comparable.height
    percentil = (None if ruptura is not None or n < 60 or not con_percentil
                 else round(float((comparable["value"] <= ultimo["value"]).mean()) * 100))
    inicio = ultimo["period_start"]
    hace12 = v.filter(pl.col("period_start") == inicio.replace(year=inicio.year - 1))
    cambio = None
    if hace12.height and (ruptura is None or hace12["period"][0] >= ruptura):
        prev = hace12["value"][0]
        cambio = ultimo["value"] - prev if cambio_en == "pp" else (ultimo["value"] / prev - 1) * 100
    # Rango típico del cambio en 12 meses: mediana del valor absoluto en la ventana histórica.
    s = hist.with_columns(pl.col("period_start").dt.offset_by("12mo").alias("_k"))
    pares = s.join(s.select(pl.col("_k").alias("period_start"), pl.col("value").alias("_prev")),
                   on="period_start")
    dif = ((pares["value"] - pares["_prev"]) if cambio_en == "pp"
           else (pares["value"] / pares["_prev"] - 1) * 100)
    tipico = float(dif.abs().median()) if pares.height and ruptura is None else None
    corte = f"{int(ultimo['period'][:4]) - ANIOS_LINEA}{ultimo['period'][4:]}"
    linea = v.filter(pl.col("period") > corte).select("period", "value")
    return {
        "valor": ultimo["value"], "periodo": ultimo["period"], "periodo_texto": _mes(ultimo["period"]),
        "percentil": percentil, "cambio_12m": cambio, "cambio_tipico": tipico,
        "rango": {"min": float(hist["value"].min()), "max": float(hist["value"].max()),
                  "desde": hist["period"].min()},
        "ruptura": ruptura, "linea": linea.to_dicts(),
    }


SECCIONES: dict[str, tuple[str, list[Tarjeta]]] = {
    "precios": ("Precios y política monetaria", [
        Tarjeta("inflacion", "Inflación general anual (INPC)", "eco.precios.inflacion.anual",
                "eco.precios.inflacion.inpc", "%", derivar="var12", decimales=2,
                nota="Meta de Banxico: 3 % ± 1 punto. El percentil compara con la historia de la serie, "
                     "no con la meta."),
        Tarjeta("tasa_objetivo", "Tasa objetivo de Banxico (fin de mes)",
                "eco.precios.politica_monetaria.tasa_objetivo",
                "eco.precios.politica_monetaria.tasa_objetivo", "%", decimales=2,
                nota="Es un instrumento de política, no un resultado: responde a la inflación esperada. Es "
                     "nominal; no es la tasa que pagan hogares y empresas."),
    ]),
    "actividad": ("Actividad económica", [
        Tarjeta("igae", "IGAE: variación anual (serie original)", "eco.actividad.coyuntura.igae_var_anual",
                "eco.actividad.coyuntura.igae", "%", derivar="var12",
                nota="Aproximación mensual al PIB. La serie original compara meses con distinto número de "
                     "días hábiles."),
        Tarjeta("igae_sa", "IGAE desestacionalizado", "eco.actividad.coyuntura.igae_sa",
                "eco.actividad.coyuntura.igae_sa", "índice 2018 = 100", cambio_en="%",
                nota="INEGI reestima la serie desestacionalizada cada mes: los meses recientes cambian. "
                     "Es un índice con tendencia: no se muestra percentil histórico.", percentil=False),
    ]),
    "empleo": ("Empleo", [
        Tarjeta("desocupacion", "Tasa de desocupación (desestacionalizada)",
                "eco.laboral.desocupacion.tasa_sa",
                "eco.laboral.desocupacion.tasa_sa", "% de la PEA",
                nota="Baja en parte porque mucha gente se ocupa en la informalidad: no mide la calidad "
                     "del empleo. "
                     "Abril-junio de 2020: encuesta telefónica (ETOE)."),
    ]),
    "externo": ("Tipo de cambio y remesas", [
        Tarjeta("fix", "Tipo de cambio FIX, promedio mensual", "eco.externo.tipo_cambio.fix_mensual",
                "eco.externo.tipo_cambio.fix_mensual", "pesos por dólar", cambio_en="%", decimales=2,
                percentil=False,
                nota="Un aumento es una depreciación del peso: favorece a exportadores y a quien recibe "
                     "remesas, y encarece importaciones y deudas en dólares. Es nominal y tiene tendencia: "
                     "no se muestra percentil histórico."),
        Tarjeta("remesas", "Remesas recibidas, suma de 12 meses", "eco.externo.remesas.acumulado_12m",
                "eco.externo.remesas.ingresos", "millones de dólares", derivar="suma12", cambio_en="%",
                percentil=False, decimales=0,
                nota="Se suman 12 meses porque la serie es muy estacional. Son dólares corrientes y la serie "
                     "tiene tendencia: no se muestra percentil histórico.",
                advertencias=(
                    "Remesas: dinero que entra por medios registrados (99 % transferencias electrónicas). "
                    "No dice cuántos hogares lo reciben, y algunos estudios sostienen que incluye "
                    "transferencias que no son remesas familiares. La parte en efectivo de los meses "
                    "recientes es preliminar (menos de 1 %).",)),
        Tarjeta("remesas_reales", "Poder de compra de las remesas, 12 meses",
                "eco.externo.remesas.acumulado_12m_real", "eco.externo.remesas.ingresos",
                "miles de millones de pesos", derivar="suma12_real", cambio_en="%", percentil=False,
                insumos=("eco.externo.tipo_cambio.fix_mensual", "eco.precios.inflacion.inpc"),
                nota="Cálculo propio: los dólares de cada mes, en pesos al FIX de ese mes y descontando la "
                     "inflación en México. Baja si el peso se aprecia o suben los precios, aunque lleguen "
                     "más dólares.",
                advertencias=(
                    "Poder de compra de las remesas: es una aproximación. Los hogares reciben un tipo de "
                    "cambio algo menor al FIX, quien envía paga comisiones y la canasta del INPC es urbana. "
                    "El nivel se expresa en precios del último mes, así que cambia con cada actualización; "
                    "las variaciones no cambian por ese motivo.",)),
    ]),
    "seguridad": ("Seguridad", [
        Tarjeta("homicidio", "Víctimas de homicidio doloso por mes (SESNSP)",
                "seg.violencia_letal.homicidio.victimas_doloso_mensual",
                "seg.violencia_letal.homicidio.victimas_doloso_mensual", "víctimas", cambio_en="%",
                nota="Carpetas de investigación. Nueva metodología desde enero de 2026: no se compara con la "
                     "historia anterior. Ver el tablero de violencia letal."),
    ]),
}


def build(paths: Paths, catalog: Catalog) -> list[str]:
    obs = load_current(paths)
    lock = read_lock(paths)

    def leer(ind_id: str) -> pl.DataFrame:
        return indicator_values(obs, catalog, ind_id).select("geo_id", "period", "period_start", "value")

    built = []
    for seccion, (titulo, tarjetas) in SECCIONES.items():
        filas, lineas, indicadores, series, transformaciones, caveats, propias = [], [], [], [], [], [], []
        for t in tarjetas:
            sids = [catalog.indicators[i].series[0] for i in (t.base, *t.insumos)]
            if any(x.split(":", 1)[0] not in lock for x in sids):
                continue  # datos aún no fijados: la página muestra un aviso en lugar de la tarjeta
            sid = sids[0]
            valores, mensual, unidad, pasos = _derivar(t, leer)
            transformaciones += pasos
            rupturas = sorted(obs.filter((pl.col("series_id") == sid) & (pl.col("obs_status") == "B"))
                              ["period"].unique().to_list())
            ctx = _contexto(valores, t.cambio_en, rupturas, t.percentil)
            en_curso = not obs.filter((pl.col("series_id") == sid) & (pl.col("obs_status") == "P")
                                      & (pl.col("period") == ctx["periodo"])).is_empty()
            if en_curso and t.base == "eco.precios.politica_monetaria.tasa_objetivo":
                ctx["periodo_texto"] += " (mes en curso)"
            if mensual is not None:
                ctx["periodo_texto"] = f"12 meses a {ctx['periodo_texto']}"
                ctx["detalle"] = _solo_ultimo_mes(mensual, 0 if t.derivar == "suma12" else 1)
            vintage = lock[sid.split(":", 1)[0]]["vintage"]
            lineas += [{"tarjeta": t.id, **x} for x in ctx.pop("linea")]
            filas.append({"id": t.id, "titulo": t.titulo, "unidad": unidad, "cambio_en": t.cambio_en,
                          "decimales": t.decimales,
                          "nota": t.nota, "actualizado_fuente": _fecha_fuente(paths, catalog, sid),
                          "consultado": f"{vintage[:4]}-{vintage[5:7]}-{vintage[8:10]}", **ctx})
            indicadores += [t.indicador, t.base, *t.insumos]
            series += sids
            propias += t.advertencias
        if not filas:
            continue
        if any(f["percentil"] is not None for f in filas):
            caveats.append(
                f"Percentil: posición del último dato entre todos los meses desde {VENTANA[:4]} o desde el "
                "inicio de la serie si es posterior (0 = el más bajo, 100 = el más alto). No es un juicio: "
                "un percentil alto puede ser bueno o malo según el indicador.")
        caveats += [
            *propias,
            "Cambio típico: mediana del cambio absoluto en 12 meses en el mismo periodo.",
            "Las cifras de los meses más recientes pueden revisarse en publicaciones posteriores.",
        ]
        spec = ChartSpec(
            chart_id=f"d2/{seccion}",
            question=(f"¿Cómo están los indicadores de {titulo.lower()} respecto a su propia historia "
                      "reciente?"),
            indicators=list(dict.fromkeys(indicadores)),
            caveats=caveats,
            transformations=transformaciones,
            series_usadas=list(dict.fromkeys(series)),
            periodos=sorted({f["periodo"] for f in filas}),
        )
        write_chart(paths, catalog, spec, {"lineas": pl.DataFrame(lineas)},
                    extra={"seccion": titulo, "tarjetas": filas})
        built.append(spec.chart_id)
    return built
