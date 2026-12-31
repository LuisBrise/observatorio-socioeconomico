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
from observatorio.viz_data import d2_cambios, d2_demografia, d2_percepcion, d2_politica
from observatorio.viz_data.common import ChartSpec, write_chart

VENTANA = "2005-01"  # inicio común de la historia de referencia (la ENOE empieza en 2005)
ANIOS_LINEA = 10
PIB = "eco.actividad.pib.nominal_trimestral"
FIX = "eco.externo.tipo_cambio.fix_mensual"
TRIMESTRES = ["primer", "segundo", "tercer", "cuarto"]
MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]


@dataclass
class Tarjeta:
    id: str
    titulo: str
    indicador: str            # indicador mostrado (puede ser derivado)
    base: str                 # indicador con serie (para la derivación y la fecha de la fuente)
    unidad: str
    # "" = la serie tal cual; "var12" = variación anual; "suma12" = suma de 12 meses;
    # "suma12_real" = suma de 12 meses en pesos constantes (usa `insumos`: tipo de cambio y precios);
    # "suma12_pib" = suma de 12 meses como % del PIB (`insumos`: PIB trimestral);
    # "suma12_usd_pib" = igual, para series en dólares (`insumos`: tipo de cambio y PIB trimestral);
    # "suma12_razon" = suma de 12 meses como % de la de otra serie (`insumos`: denominador);
    # "saldo_pib" = saldo de fin de mes como % del PIB (`insumos`: PIB trimestral).
    derivar: str = ""
    insumos: tuple[str, ...] = ()
    cambio_en: str = "pp"     # "pp" (puntos porcentuales), "abs" (en la unidad de la serie) o "%" (relativo)
    nota: str = ""
    # Las series con tendencia (índices de nivel) casi siempre están en su máximo: su percentil
    # histórico no informa y no se muestra.
    percentil: bool = True
    # Series con parte de la historia solo trimestral: el percentil usa cierres de trimestre (y el último
    # dato) para que los años con dato mensual no pesen el triple.
    trimestral: bool = False
    decimales: int = 1
    dolares: bool = False     # la serie base está en dólares (para el monto que acompaña al porcentaje)
    advertencias: tuple[str, ...] = ()
    corto: str = ""           # etiqueta en el mapa de percentiles; vacía = no aparece en el mapa
    # Etiqueta en la lista de cambios inusuales: None = la del mapa; vacía = no aparece en la lista.
    en_cambios: str | None = None


def _mes(period: str) -> str:
    y, m = period.split("-")
    if m.startswith("Q"):
        return f"{TRIMESTRES[int(m[1]) - 1]} trimestre de {y}"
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
    if t.derivar == "saldo_pib":
        return (get_transform("porcentaje_pib@1")(base, leer(t.insumos[0])), None, t.unidad,
                [LineageStep("porcentaje_pib@1", {}, [t.base, t.insumos[0]]).to_dict()])
    pasos, unidad, entrada = [], t.unidad, t.base
    if t.derivar == "suma12_real":
        tc, precios = (leer(i) for i in t.insumos)
        mes = min(x["period"].max() for x in (base, tc, precios))
        params = {"periodo_base": mes, "escala": 0.001}
        base = get_transform("pesos_constantes@1")(base, tc, precios, **params)
        pasos.append(LineageStep("pesos_constantes@1", params, [t.base, *t.insumos]).to_dict())
        unidad, entrada = f"{t.unidad} de {_mes(mes)}", "pesos_constantes@1 (paso anterior)"
    en_pesos = base
    if t.derivar == "suma12_usd_pib":
        en_pesos = get_transform("dolares_a_pesos@1")(base, leer(t.insumos[0]))
        pasos.append(LineageStep("dolares_a_pesos@1", {}, [t.base, t.insumos[0]]).to_dict())
        entrada = "dolares_a_pesos@1 (paso anterior)"
    suma = get_transform("suma_movil@1")
    pasos.append(LineageStep("suma_movil@1", {"meses": 12}, [entrada]).to_dict())
    valores, previo = suma(en_pesos, meses=12), "suma_movil@1 (paso anterior)"
    if t.derivar in ("suma12_pib", "suma12_usd_pib"):
        valores = get_transform("porcentaje_pib@1")(valores, leer(t.insumos[-1]))
        pasos.append(LineageStep("porcentaje_pib@1", {}, [previo, t.insumos[-1]]).to_dict())
    elif t.derivar == "suma12_razon":
        valores = get_transform("razon@1")(valores, suma(leer(t.insumos[0]), meses=12))
        pasos.append(LineageStep("suma_movil@1", {"meses": 12}, [t.insumos[0]]).to_dict())
        pasos.append(LineageStep("razon@1", {"escala": 100}, [previo, f"suma de {t.insumos[0]}"]).to_dict())
    return valores, base, unidad, pasos


def _monto(mensual: pl.DataFrame, dolares: bool) -> str:
    """Suma de 12 meses de una serie en millones de pesos o de dólares."""
    total = get_transform("suma_movil@1")(mensual, meses=12).sort("period_start")["value"][-1]
    if dolares:
        return f"En dólares: {'−' if total < 0 else ''}{abs(total) / 1e3:,.1f} mil millones."
    return _billones(total)


def _billones(millones: float) -> str:
    signo = "−" if millones < 0 else ""
    return f"En pesos corrientes: {signo}{abs(millones) / 1e6:,.2f} billones."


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


def _contexto(v: pl.DataFrame, cambio_en: str, rupturas: list[str], con_percentil: bool = True,
              trimestral: bool = False) -> dict:
    """Estadísticos de contexto histórico de una serie mensual (columnas period, period_start, value)."""
    v = v.sort("period_start")
    ultimo = v.row(-1, named=True)
    hist = v.filter(pl.col("period") >= VENTANA)
    if trimestral:
        hist = hist.filter((pl.col("period_start").dt.month() % 3 == 0)
                           | (pl.col("period") == ultimo["period"]))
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
        cambio = ultimo["value"] - prev if cambio_en != "%" else (ultimo["value"] / prev - 1) * 100
    # Rango típico del cambio en 12 meses: mediana del valor absoluto en la ventana histórica.
    s = hist.with_columns(pl.col("period_start").dt.offset_by("12mo").alias("_k"))
    pares = s.join(s.select(pl.col("_k").alias("period_start"), pl.col("value").alias("_prev")),
                   on="period_start")
    dif = ((pares["value"] - pares["_prev"]) if cambio_en != "%"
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


def _fila_mapa(t: Tarjeta, valores: pl.DataFrame, rupturas: list[str], unidad: str
               ) -> tuple[dict, list[dict], list[dict]] | None:
    """Fila del mapa de percentiles: descripción, celdas mensuales y transformaciones.

    Las tarjetas sin percentil por tendencia entran con su cambio en 12 meses. Si hubo una ruptura
    metodológica, solo se comparan entre sí los meses anteriores a ella y no hay percentil de hoy.
    """
    pasos, etiqueta = [], t.corto
    if not t.percentil:
        valores = get_transform("var_interanual@1")(valores, rezago=12)
        pasos.append(LineageStep("var_interanual@1", {"rezago": 12}, [t.indicador]).to_dict())
        etiqueta, unidad = f"{t.corto} (cambio anual)", "%"
    ultimo = valores["period"].max()
    ruptura = next((r for r in rupturas if r <= ultimo), None)
    if ruptura:
        valores = valores.filter(pl.col("period") < ruptura)
    valores = valores.filter(pl.col("period") >= VENTANA).sort("period_start")
    # Misma regla que las tarjetas: al menos 60 puntos de comparación (trimestres, si la historia lo es).
    puntos = valores.filter((pl.col("period_start").dt.month() % 3 == 0)
                            | (pl.col("period") == valores["period"].max())) if t.trimestral else valores
    if puntos.height < 60:
        return None
    params = {"desde": VENTANA, "trimestral": t.trimestral}
    pct = get_transform("percentil_historico@1")(valores, **params)
    pasos.append(LineageStep("percentil_historico@1", params, [t.indicador]).to_dict())
    celdas = [{"fila": t.id, "period": p, "value": v, "percentil": round(q)}
              for p, v, q in zip(valores["period"], valores["value"], pct["value"], strict=True)]
    fila = {"id": t.id, "etiqueta": etiqueta, "unidad": unidad, "desde": celdas[0]["period"],
            "decimales": 1 if not t.percentil else t.decimales,
            "periodo": celdas[-1]["period"], "periodo_texto": _mes(celdas[-1]["period"]),
            "valor": celdas[-1]["value"], "hoy": None if ruptura else celdas[-1]["percentil"],
            "ruptura": _mes(ruptura) if ruptura else None}
    return fila, celdas, pasos


SECCIONES: dict[str, tuple[str, list[Tarjeta]]] = {
    "precios": ("Precios y política monetaria", [
        Tarjeta("inflacion", "Inflación general anual (INPC)", "eco.precios.inflacion.anual",
                "eco.precios.inflacion.inpc", "%", derivar="var12", decimales=2,
                corto="Inflación anual (%)",
                nota="Meta de Banxico: 3 % ± 1 punto. El percentil compara con la historia de la serie, "
                     "no con la meta."),
        Tarjeta("tasa_objetivo", "Tasa objetivo de Banxico (fin de mes)",
                "eco.precios.politica_monetaria.tasa_objetivo",
                "eco.precios.politica_monetaria.tasa_objetivo", "%", decimales=2,
                corto="Tasa objetivo de Banxico (%)",
                nota="Es un instrumento de política, no un resultado: responde a la inflación esperada. Es "
                     "nominal; no es la tasa que pagan hogares y empresas."),
    ]),
    "actividad": ("Actividad económica", [
        Tarjeta("igae", "IGAE: variación anual (serie original)", "eco.actividad.coyuntura.igae_var_anual",
                "eco.actividad.coyuntura.igae", "%", derivar="var12",
                corto="Actividad económica, IGAE (cambio anual)", en_cambios="",
                nota="Aproximación mensual al PIB. La serie original compara meses con distinto número de "
                     "días hábiles."),
        Tarjeta("igae_sa", "IGAE desestacionalizado", "eco.actividad.coyuntura.igae_sa",
                "eco.actividad.coyuntura.igae_sa", "índice 2018 = 100", cambio_en="%",
                en_cambios="Actividad económica, IGAE",
                nota="INEGI reestima la serie desestacionalizada cada mes: los meses recientes cambian. "
                     "Es un índice con tendencia: no se muestra percentil histórico.", percentil=False),
    ]),
    "empleo": ("Empleo", [
        Tarjeta("desocupacion", "Tasa de desocupación (desestacionalizada)",
                "eco.laboral.desocupacion.tasa_sa",
                "eco.laboral.desocupacion.tasa_sa", "% de la PEA",
                corto="Tasa de desocupación (%)",
                nota="Baja en parte porque mucha gente se ocupa en la informalidad: no mide la calidad "
                     "del empleo. "
                     "Abril-junio de 2020: encuesta telefónica (ETOE)."),
    ]),
    "externo": ("Tipo de cambio y remesas", [
        Tarjeta("fix", "Tipo de cambio FIX, promedio mensual", "eco.externo.tipo_cambio.fix_mensual",
                "eco.externo.tipo_cambio.fix_mensual", "pesos por dólar", cambio_en="%", decimales=2,
                percentil=False,
                corto="Dólar, FIX",
                nota="Un aumento es una depreciación del peso: favorece a exportadores y a quien recibe "
                     "remesas, y encarece importaciones y deudas en dólares. Es nominal y tiene tendencia: "
                     "no se muestra percentil histórico."),
        Tarjeta("remesas", "Remesas recibidas, suma de 12 meses", "eco.externo.remesas.acumulado_12m",
                "eco.externo.remesas.ingresos", "millones de dólares", derivar="suma12", cambio_en="%",
                percentil=False, decimales=0,
                corto="Remesas en dólares",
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
                corto="Poder de compra de remesas",
                nota="Cálculo propio: los dólares de cada mes, en pesos al FIX de ese mes y descontando la "
                     "inflación en México. Baja si el peso se aprecia o suben los precios, aunque lleguen "
                     "más dólares.",
                advertencias=(
                    "Poder de compra de las remesas: es una aproximación. Los hogares reciben un tipo de "
                    "cambio algo menor al FIX, quien envía paga comisiones y la canasta del INPC es urbana. "
                    "El nivel se expresa en precios del último mes, así que cambia con cada actualización; "
                    "las variaciones no cambian por ese motivo.",)),
    ]),
    "comercio": ("Comercio exterior", [
        Tarjeta("balanza", "Balanza comercial, 12 meses", "eco.externo.comercio.balanza_pib",
                "eco.externo.comercio.balanza", "% del PIB", derivar="suma12_usd_pib", insumos=(FIX, PIB),
                dolares=True,
                corto="Balanza comercial (% del PIB)",
                nota="Exportaciones menos importaciones de mercancías; negativo = déficit. Un superávit no "
                     "es mejor por sí mismo: puede venir de vender más o de comprar menos, como en 2020.",
                advertencias=(
                    "Solo mercancías: no incluye servicios como turismo o transporte, ni remesas. El último "
                    "mes son cifras oportunas y se revisa.",
                    "Las exportaciones se miden por su valor completo, no por lo que se agrega en México: "
                    "incluyen insumos importados. Los bienes intermedios son cerca del 80 % de las "
                    "importaciones, así que ambas suelen moverse juntas.",
                    "Los porcentajes del PIB convierten los dólares de cada mes al FIX promedio: también "
                    "cambian cuando el peso se aprecia o se deprecia.",
                    "La elaboran en conjunto el SAT, la Secretaría de Economía, Banxico e INEGI con los "
                    "pedimentos de aduana; que Banxico e INEGI coincidan no es una verificación "
                    "independiente.",)),
        Tarjeta("exportaciones", "Exportaciones, suma de 12 meses",
                "eco.externo.comercio.exportaciones_12m", "eco.externo.comercio.exportaciones",
                "millones de dólares", derivar="suma12", cambio_en="%", percentil=False, decimales=0,
                corto="Exportaciones",
                nota="Dólares corrientes y valor bruto: incluye lo que costaron los insumos importados. La "
                     "serie tiene tendencia: no se muestra percentil histórico."),
        Tarjeta("importaciones", "Importaciones, suma de 12 meses",
                "eco.externo.comercio.importaciones_12m", "eco.externo.comercio.importaciones",
                "millones de dólares", derivar="suma12", cambio_en="%", percentil=False, decimales=0,
                corto="Importaciones",
                nota="Dólares corrientes. La mayor parte son insumos y piezas para producir, no bienes de "
                     "consumo. La serie tiene tendencia: no se muestra percentil histórico."),
        Tarjeta("petrolera", "Balanza petrolera, 12 meses", "eco.externo.comercio.balanza_petrolera_pib",
                "eco.externo.comercio.balanza_petrolera", "% del PIB", derivar="suma12_usd_pib",
                insumos=(FIX, PIB), dolares=True,
                corto="Balanza petrolera (% del PIB)",
                nota="Exportaciones menos importaciones de crudo, gasolinas, gas y otros petrolíferos. "
                     "Depende del precio, del volumen exportado y de cuánto se refina en el país."),
        Tarjeta("eeuu", "Manufacturas que van a Estados Unidos, 12 meses",
                "eco.externo.comercio.manufacturas_eeuu_pct", "eco.externo.comercio.manufacturas_eeuu",
                "% de las exportaciones manufactureras", derivar="suma12_razon", dolares=True,
                insumos=("eco.externo.comercio.manufacturas",),
                corto="Manufacturas a EE. UU. (% del total)",
                nota="Mide concentración en un solo mercado. Más concentración puede reflejar integración y "
                     "también mayor exposición a lo que ocurra en ese país."),
    ]),
    "fiscal": ("Finanzas públicas", [
        Tarjeta("balance", "Balance presupuestario, 12 meses", "eco.fiscal.balance.presupuestario_pib",
                "eco.fiscal.balance.presupuestario", "% del PIB", derivar="suma12_pib", insumos=(PIB,),
                corto="Balance presupuestario (% del PIB)",
                nota="Ingresos menos gasto del sector público federal; negativo = déficit. No es bueno ni "
                     "malo por sí mismo: depende de en qué se usa, cómo se financia y el momento económico.",
                advertencias=(
                    "Cuentas del sector público presupuestario federal: Gobierno Federal, Pemex, CFE, IMSS e "
                    "ISSSTE. No incluyen gobiernos estatales ni municipales, salvo lo que la Federación les "
                    "transfiere.",
                    "El balance presupuestario es más estrecho que los requerimientos financieros del sector "
                    "público (RFSP), la medida que determina la deuda amplia: por eso se "
                    "muestran las dos.",
                    "Desde 2009 el gasto incluye inversión de Pemex que antes se registraba fuera del "
                    "presupuesto, y hay ingresos y gastos extraordinarios que no se repiten: el percentil y "
                    "el cambio en 12 meses los incluyen.",
                    "Son cifras de Hacienda republicadas por Banxico; las del año en curso son "
                    "preliminares. El PIB es el promedio de los últimos cuatro trimestres terminados, y "
                    "también se revisa.",)),
        Tarjeta("rfsp", "Balance amplio (RFSP), 12 meses", "eco.fiscal.balance.rfsp_pib",
                "eco.fiscal.balance.rfsp", "% del PIB", derivar="suma12_pib", insumos=(PIB,),
                corto="Balance amplio, RFSP (% del PIB)",
                nota="Agrega al balance presupuestario obligaciones que quedan fuera del presupuesto (IPAB, "
                     "FONADIN, Pidiregas, banca de desarrollo). Es la medida de déficit más amplia que "
                     "publica Hacienda; negativo = déficit."),
        Tarjeta("tributarios", "Ingresos tributarios, 12 meses", "eco.fiscal.ingresos.tributarios_pib",
                "eco.fiscal.ingresos.tributarios", "% del PIB", derivar="suma12_pib", insumos=(PIB,),
                corto="Ingresos tributarios (% del PIB)",
                nota="Solo impuestos federales: no incluye cuotas de seguridad social, ingresos "
                     "petroleros ni impuestos locales. Más recaudación puede venir de más actividad, de "
                     "mejor cobro o de tasas más altas."),
        Tarjeta("gasto", "Gasto neto, 12 meses", "eco.fiscal.gasto.neto_pib", "eco.fiscal.gasto.neto",
                "% del PIB", derivar="suma12_pib", insumos=(PIB,),
                corto="Gasto neto (% del PIB)",
                nota="Todo el gasto presupuestario, incluidos intereses y participaciones a estados. No dice "
                     "en qué se gasta ni con qué resultado; también sube si cae el PIB, como en 2020."),
        Tarjeta("deuda", "Deuda amplia (SHRFSP)", "eco.fiscal.deuda.shrfsp_pib",
                "eco.fiscal.deuda.shrfsp", "% del PIB", derivar="saldo_pib", insumos=(PIB,),
                trimestral=True,
                corto="Deuda amplia (% del PIB)",
                nota="Deuda neta del sector público federal. Sube por nueva deuda, porque el peso se "
                     "deprecia o porque cae el PIB, como en 2020. No hay un umbral único a partir del cual "
                     "sea insostenible.",
                advertencias=(
                    "Hacienda divide la deuda entre el PIB que estima para todo el año; aquí se usa el PIB "
                    "observado de los últimos cuatro trimestres. Dentro del año el porcentaje puede diferir "
                    "alrededor de un punto del oficial.",
                    "Antes de 2014 la deuda solo tiene dato por trimestre: su percentil compara cierres de "
                    "trimestre. No incluye deuda de estados y municipios.",)),
        Tarjeta("costo_financiero", "Costo financiero de la deuda, 12 meses",
                "eco.fiscal.deuda.costo_financiero_ingresos", "eco.fiscal.deuda.costo_financiero",
                "% de los ingresos", derivar="suma12_razon",
                insumos=("eco.fiscal.ingresos.presupuestarios",),
                corto="Costo de la deuda (% de ingresos)",
                nota="De cada 100 pesos de ingresos públicos, cuántos van a intereses y otros costos de la "
                     "deuda. Depende de cuánto se debe y de las tasas de interés."),
    ]),
    "seguridad": ("Seguridad", [
        Tarjeta("homicidio", "Víctimas de homicidio doloso por mes (SESNSP)",
                "seg.violencia_letal.homicidio.victimas_doloso_mensual",
                "seg.violencia_letal.homicidio.victimas_doloso_mensual", "víctimas", cambio_en="%",
                corto="Víctimas de homicidio doloso",
                nota="Carpetas de investigación. Nueva metodología desde enero de 2026: no se compara con la "
                     "historia anterior. Ver el tablero de violencia letal."),
    ]),
    "percepcion": ("Percepción", [
        Tarjeta("confianza", "Confianza del consumidor (desestacionalizada)",
                "eco.expectativas.confianza.total",
                "eco.expectativas.confianza.total", "puntos", cambio_en="abs",
                corto="Confianza del consumidor",
                nota="Promedio de cinco preguntas sobre la economía del hogar y del país, de 0 a 100. Con 50 "
                     "puntos, las respuestas de mejora y de empeoramiento se compensan. Encuesta en 32 "
                     "ciudades.",
                advertencias=(
                    "Son encuestas: tienen margen de error, que la API de INEGI no incluye. Un cambio "
                    "pequeño entre dos periodos puede deberse al azar de la muestra.",
                    "Confianza del consumidor: de abril a julio de 2020 los datos vienen de una encuesta "
                    "telefónica. INEGI advierte que no son estrictamente comparables con el resto.")),
        Tarjeta("inseguridad", "Consideran inseguro vivir en su ciudad", "seg.percepcion.inseguridad.ciudad",
                "seg.percepcion.inseguridad.ciudad", "%",
                nota="Personas de 18 años y más en las ciudades de la encuesta. Mide percepción, no delitos. "
                     "Es trimestral y empieza en 2013: aún no tiene historia suficiente para un percentil.",
                advertencias=(
                    "Inseguridad en la ciudad: representa a las ciudades de la encuesta (91 en 2026), no a "
                    "todo el país. El segundo trimestre de 2020 no se levantó por la pandemia.",)),
    ]),
}


def _mapa(paths: Paths, catalog: Catalog, mapa: dict[str, list]) -> str:
    """Mapa de percentiles: todas las tarjetas comparables, mes a mes, sin combinarlas en un índice."""
    ultimo = max(c["period"] for c in mapa["celdas"])
    corte = f"{int(ultimo[:4]) - ANIOS_LINEA}{ultimo[4:]}"
    celdas = [c for c in mapa["celdas"] if c["period"] > corte]
    spec = ChartSpec(
        chart_id="d2/mapa",
        question="¿Qué indicadores están fuera de lo habitual respecto a su propia historia, y cuándo lo han "
                 "estado?",
        indicators=list(dict.fromkeys(mapa["indicadores"])),
        caveats=[
            "Fuera de lo habitual no quiere decir malo ni bueno. Por construcción, cada indicador pasa cerca "
            "de una quinta parte de su historia en alguno de los dos extremos.",
            "Las series que suben o bajan poco a poco durante años, como la deuda o los impuestos, tienden "
            "a estar en un extremo al inicio y al final de su historia. Que haya más colores fuertes "
            "en los años recientes se debe en parte a eso, no solo a que pasen cosas inusuales.",
            "El color dice si el valor es alto o bajo, no si conviene. En los balances, un percentil bajo es "
            "un déficit mayor; en el tipo de cambio, uno alto es una depreciación del peso.",
            "Que varios indicadores estén en un extremo a la vez no prueba que uno cause a otro, y varios "
            "comparten datos (las cuentas públicas, el PIB, el tipo de cambio): no son señales "
            "independientes. Por eso no se suman ni se promedian.",
            f"Cada mes se compara con toda la historia disponible desde {VENTANA[:4]}, incluidos los meses "
            "posteriores. Las series cortas empiezan después y las que tienen tendencia usan su cambio "
            "frente al mismo mes del año anterior.",
            "Los indicadores se publican con distinto rezago: el último mes con color no es el mismo en "
            "todos. Las cifras recientes son preliminares.",
            "Las advertencias de cada indicador están en su sección, más abajo.",
        ],
        transformations=mapa["pasos"],
        series_usadas=list(dict.fromkeys(mapa["series"])),
        periodos=sorted({c["period"] for c in celdas}),
        advertir_fuentes=False,
    )
    write_chart(paths, catalog, spec, {"celdas": pl.DataFrame(celdas)}, extra={"filas": mapa["filas"]})
    return spec.chart_id


def _lector(obs: pl.DataFrame, catalog: Catalog) -> Callable[[str], pl.DataFrame]:
    def leer(ind_id: str) -> pl.DataFrame:
        return indicator_values(obs, catalog, ind_id).select("geo_id", "period", "period_start", "value")

    return leer


def _rupturas(obs: pl.DataFrame, sid: str) -> list[str]:
    return sorted(obs.filter((pl.col("series_id") == sid) & (pl.col("obs_status") == "B"))
                  ["period"].unique().to_list())


def series_cambios(obs: pl.DataFrame, catalog: Catalog, lock: dict) -> list[d2_cambios.SerieCambio]:
    """Las tarjetas mensuales, con el mismo valor y el mismo tipo de cambio que muestran."""
    leer, series = _lector(obs, catalog), []
    for titulo, tarjetas in SECCIONES.values():
        for t in tarjetas:
            etiqueta = t.corto if t.en_cambios is None else t.en_cambios
            sids = [catalog.indicators[i].series[0] for i in (t.base, *t.insumos)]
            if not etiqueta or any(x.split(":", 1)[0] not in lock for x in sids):
                continue
            valores, _, unidad, pasos = _derivar(t, leer)
            ultimo = valores["period"].max()
            series.append(d2_cambios.SerieCambio(
                id=t.id, etiqueta=etiqueta, seccion=titulo,
                unidad=unidad if t.cambio_en == "abs" else t.cambio_en,
                decimales=1 if t.cambio_en == "%" else t.decimales, periodo_texto=_mes(ultimo),
                indicador=t.indicador, valores=valores,
                ruptura=next((r for r in _rupturas(obs, sids[0]) if r <= ultimo), None),
                indicadores=[t.indicador, t.base, *t.insumos], series=sids, pasos=pasos))
    return series


def build(paths: Paths, catalog: Catalog) -> list[str]:
    obs = load_current(paths)
    lock = read_lock(paths)
    leer = _lector(obs, catalog)
    built = []
    mapa: dict[str, list] = {"filas": [], "celdas": [], "pasos": [], "indicadores": [], "series": []}
    for seccion, (titulo, tarjetas) in SECCIONES.items():
        filas, lineas, indicadores, series, transformaciones, caveats, propias = [], [], [], [], [], [], []
        for t in tarjetas:
            sids = [catalog.indicators[i].series[0] for i in (t.base, *t.insumos)]
            if any(x.split(":", 1)[0] not in lock for x in sids):
                continue  # datos aún no fijados: la página muestra un aviso en lugar de la tarjeta
            sid = sids[0]
            valores, mensual, unidad, pasos = _derivar(t, leer)
            transformaciones += pasos
            rupturas = _rupturas(obs, sid)
            ctx = _contexto(valores, t.cambio_en, rupturas, t.percentil, t.trimestral)
            en_curso = not obs.filter((pl.col("series_id") == sid) & (pl.col("obs_status") == "P")
                                      & (pl.col("period") == ctx["periodo"])).is_empty()
            if en_curso and t.base == "eco.precios.politica_monetaria.tasa_objetivo":
                ctx["periodo_texto"] += " (mes en curso)"
            if t.corto and (fila := _fila_mapa(t, valores, rupturas, unidad)):
                mapa["filas"].append({"seccion": titulo, **fila[0]})
                mapa["celdas"] += fila[1]
                mapa["pasos"] += pasos + fila[2]
                mapa["indicadores"] += [t.indicador, t.base, *t.insumos]
                mapa["series"] += sids
            if mensual is not None:
                ctx["periodo_texto"] = f"12 meses a {ctx['periodo_texto']}"
                ctx["detalle"] = (_monto(mensual, t.dolares)
                                  if t.derivar in ("suma12_pib", "suma12_usd_pib", "suma12_razon")
                                  else _solo_ultimo_mes(mensual, 0 if t.derivar == "suma12" else 1))
            elif t.derivar == "saldo_pib":
                ctx["detalle"] = _billones(leer(t.base).sort("period_start")["value"][-1])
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
    if mapa["filas"]:
        built.append(_mapa(paths, catalog, mapa))
    built += d2_cambios.build(paths, catalog, series_cambios(obs, catalog, lock), VENTANA)
    for seccion in (d2_percepcion, d2_politica, d2_demografia):
        built += seccion.build(paths, catalog, obs)
    return built
