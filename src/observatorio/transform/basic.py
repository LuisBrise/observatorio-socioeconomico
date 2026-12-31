"""Transformaciones básicas. Todas son funciones puras sobre DataFrames de Polars.

Formato de entrada "valores de indicador": columnas `geo_id`, `period`, `period_start`, `value`.
"""

from __future__ import annotations

import polars as pl

from observatorio.transform.registry import transform

VALUE_COLS = ["geo_id", "period", "period_start", "value"]


@transform("razon_geo", 1)
def razon_geo(values: pl.DataFrame, geo_denominador: str, escala: float = 1.0) -> pl.DataFrame:
    """Valor de cada geografía dividido entre el de `geo_denominador` en el mismo periodo."""
    den = values.filter(pl.col("geo_id") == geo_denominador).select(
        "period", pl.col("value").alias("_den"))
    return (values.join(den, on="period", how="inner")
            .filter(pl.col("_den") != 0)
            .with_columns((pl.col("value") / pl.col("_den") * escala).alias("value"))
            .select(VALUE_COLS))


@transform("per_capita", 1)
def per_capita(values: pl.DataFrame, poblacion: pl.DataFrame, escala: float = 1.0) -> pl.DataFrame:
    """Divide entre la población del mismo país y periodo (solo donde ambas existen)."""
    pop = poblacion.select("geo_id", "period", pl.col("value").alias("_pop"))
    return (values.join(pop, on=["geo_id", "period"], how="inner")
            .filter(pl.col("_pop") > 0)
            .with_columns((pl.col("value") / pl.col("_pop") * escala).alias("value"))
            .select(VALUE_COLS))


@transform("var_anual", 1)
def var_anual(values: pl.DataFrame) -> pl.DataFrame:
    """Variación porcentual respecto al periodo anterior (series anuales, sin huecos)."""
    s = values.sort("geo_id", "period_start").with_columns(
        pl.col("value").shift(1).over("geo_id").alias("_prev"),
        pl.col("period_start").dt.year().shift(1).over("geo_id").alias("_prev_year"),
    )
    return (s.filter(pl.col("_prev_year") == pl.col("period_start").dt.year() - 1)
            .filter(pl.col("_prev") != 0)
            .with_columns(((pl.col("value") / pl.col("_prev") - 1) * 100).alias("value"))
            .select(VALUE_COLS))


@transform("indice_base", 1)
def indice_base(values: pl.DataFrame, periodo_base: str) -> pl.DataFrame:
    """Índice = 100 en `periodo_base` para cada geografía que tenga dato en ese periodo."""
    base = values.filter(pl.col("period") == periodo_base).select(
        "geo_id", pl.col("value").alias("_base"))
    return (values.join(base, on="geo_id", how="inner")
            .filter(pl.col("_base") != 0)
            .with_columns((pl.col("value") / pl.col("_base") * 100).alias("value"))
            .select(VALUE_COLS))


@transform("distribucion_grupo", 1)
def distribucion_grupo(
    values: pl.DataFrame,
    miembros: list[str],
    poblacion: pl.DataFrame | None = None,
    cobertura_minima: float = 0.8,
) -> pl.DataFrame:
    """Distribución de un indicador dentro de un grupo, por periodo.

    Devuelve n, mediana, cuartiles, mínimo y máximo (no ponderados: cada país cuenta
    igual) y la cobertura: proporción de miembros con dato y, si se da `poblacion`,
    proporción de la población del grupo cubierta. Si la cobertura de población (o de
    miembros, sin población) es menor que `cobertura_minima`, los estadísticos se anulan
    y `cobertura_suficiente` es falso: preferimos un hueco a un agregado engañoso.
    """
    v = values.filter(pl.col("geo_id").is_in(miembros))
    stats = v.group_by("period", "period_start").agg(
        pl.len().alias("n"),
        pl.col("value").median().alias("mediana"),
        pl.col("value").quantile(0.25, interpolation="linear").alias("p25"),
        pl.col("value").quantile(0.75, interpolation="linear").alias("p75"),
        pl.col("value").min().alias("minimo"),
        pl.col("value").max().alias("maximo"),
        pl.col("geo_id").alias("_geos"),
    ).with_columns((pl.col("n") / len(miembros)).alias("cobertura_miembros"))

    if poblacion is not None:
        pop = poblacion.filter(pl.col("geo_id").is_in(miembros)).select(
            "geo_id", "period", pl.col("value").alias("_pop"))
        total = pop.group_by("period").agg(pl.col("_pop").sum().alias("_pop_total"))
        covered = (v.select("geo_id", "period").join(pop, on=["geo_id", "period"], how="inner")
                   .group_by("period").agg(pl.col("_pop").sum().alias("_pop_cov")))
        stats = (stats.join(total, on="period", how="left").join(covered, on="period", how="left")
                 .with_columns((pl.col("_pop_cov") / pl.col("_pop_total"))
                               .alias("cobertura_poblacion"))
                 .drop("_pop_total", "_pop_cov"))
        cov_col = "cobertura_poblacion"
    else:
        stats = stats.with_columns(pl.lit(None, dtype=pl.Float64).alias("cobertura_poblacion"))
        cov_col = "cobertura_miembros"

    ok = pl.col(cov_col).fill_null(0) >= cobertura_minima
    stat_cols = ["mediana", "p25", "p75", "minimo", "maximo"]
    return (stats.with_columns(ok.alias("cobertura_suficiente"))
            .with_columns([pl.when(ok).then(pl.col(c)).otherwise(None).alias(c)
                           for c in stat_cols])
            .drop("_geos")
            .sort("period_start"))


@transform("suma", 1)
def suma(*partes: pl.DataFrame) -> pl.DataFrame:
    """Suma de varias series por geografía y periodo (solo donde todas tienen dato)."""
    out = partes[0].select("geo_id", "period", "period_start", pl.col("value").alias("_v0"))
    for i, p in enumerate(partes[1:], start=1):
        out = out.join(p.select("geo_id", "period", pl.col("value").alias(f"_v{i}")),
                       on=["geo_id", "period"], how="inner")
    cols = [f"_v{i}" for i in range(len(partes))]
    return out.with_columns(pl.sum_horizontal(cols).alias("value")).select(VALUE_COLS)


@transform("poblacion_por_participacion", 1)
def poblacion_por_participacion(nacional: pl.DataFrame, anclas: pl.DataFrame, geo_nacional: str,
                                desde: int, hasta: int) -> pl.DataFrame:
    """Población anual por unidad subnacional = población nacional anual × participación de la unidad.

    `anclas` trae poblaciones de las unidades y del total (`geo_nacional`) en años de censo o conteo.
    La participación se calcula en cada año ancla con su propio total (misma fuente), se interpola
    linealmente entre anclas y se mantiene constante fuera de ellas. Es una estimación: no captura
    cambios de tendencia entre censos.
    """
    tot = anclas.filter(pl.col("geo_id") == geo_nacional).select("period", pl.col("value").alias("_tot"))
    shares = (anclas.filter(pl.col("geo_id") != geo_nacional).join(tot, on="period")
              .with_columns((pl.col("value") / pl.col("_tot")).alias("share"),
                            pl.col("period").cast(pl.Int32).alias("anio")))
    nac = (nacional.filter((pl.col("geo_id") == geo_nacional)
                           & pl.col("period").str.contains(r"^\d{4}$"))
           .with_columns(pl.col("period").cast(pl.Int32).alias("anio"))
           .filter(pl.col("anio").is_between(desde, hasta))
           .select("anio", "period", "period_start", pl.col("value").alias("_nac")))
    rows = []
    for geo in shares["geo_id"].unique().sort().to_list():
        s = shares.filter(pl.col("geo_id") == geo).sort("anio")
        xs, ys = s["anio"].to_list(), s["share"].to_list()
        for anio, period, start, valor in nac.iter_rows():
            if anio <= xs[0]:
                share = ys[0]
            elif anio >= xs[-1]:
                share = ys[-1]
            else:
                i = next(k for k in range(len(xs) - 1) if xs[k] <= anio <= xs[k + 1])
                w = (anio - xs[i]) / (xs[i + 1] - xs[i])
                share = ys[i] * (1 - w) + ys[i + 1] * w
            rows.append({"geo_id": geo, "period": period, "period_start": start, "value": valor * share})
    return pl.DataFrame(rows, schema={"geo_id": pl.String, "period": pl.String,
                                      "period_start": pl.Date, "value": pl.Float64})


@transform("var_interanual", 1)
def var_interanual(values: pl.DataFrame, rezago: int = 12) -> pl.DataFrame:
    """Variación porcentual respecto al mismo periodo `rezago` meses antes (series mensuales).

    Se empareja por fecha (no por posición): si falta el mes de comparación, no hay variación.
    """
    prev = values.select("geo_id", pl.col("period_start").dt.offset_by(f"{rezago}mo").alias("period_start"),
                         pl.col("value").alias("_prev"))
    return (values.join(prev, on=["geo_id", "period_start"], how="inner")
            .filter(pl.col("_prev") != 0)
            .with_columns(((pl.col("value") / pl.col("_prev") - 1) * 100).alias("value"))
            .select(VALUE_COLS).sort("geo_id", "period_start"))


@transform("suma_movil", 1)
def suma_movil(values: pl.DataFrame, meses: int = 12) -> pl.DataFrame:
    """Suma de los últimos `meses` meses (series mensuales), solo si están todos: un hueco anula la suma."""
    s = values.sort("geo_id", "period_start").with_columns(
        pl.col("value").rolling_sum(window_size=meses).over("geo_id").alias("_suma"),
        pl.col("period_start").shift(meses - 1).over("geo_id").alias("_primero"),
    )
    return (s.filter(pl.col("_primero") == pl.col("period_start").dt.offset_by(f"-{meses - 1}mo"))
            .with_columns(pl.col("_suma").alias("value")).select(VALUE_COLS))


@transform("pesos_constantes", 1)
def pesos_constantes(dolares: pl.DataFrame, tipo_cambio: pl.DataFrame, precios: pl.DataFrame,
                     periodo_base: str, escala: float = 1.0) -> pl.DataFrame:
    """Dólares → pesos del mismo periodo → pesos con los precios de `periodo_base`."""
    base = precios.filter(pl.col("period") == periodo_base)
    if base.height != 1:
        raise ValueError(f"pesos_constantes: sin índice de precios en {periodo_base}")
    k = ["geo_id", "period"]
    return (dolares.join(tipo_cambio.select(*k, pl.col("value").alias("_tc")), on=k, how="inner")
            .join(precios.select(*k, pl.col("value").alias("_ip")), on=k, how="inner")
            .with_columns((pl.col("value") * pl.col("_tc") * base["value"][0] / pl.col("_ip") * escala)
                          .alias("value"))
            .select(VALUE_COLS).sort("geo_id", "period_start"))


@transform("dolares_a_pesos", 1)
def dolares_a_pesos(dolares: pl.DataFrame, tipo_cambio: pl.DataFrame) -> pl.DataFrame:
    """Dólares → pesos corrientes con el tipo de cambio promedio del mismo periodo."""
    k = ["geo_id", "period"]
    return (dolares.join(tipo_cambio.select(*k, pl.col("value").alias("_tc")), on=k, how="inner")
            .with_columns((pl.col("value") * pl.col("_tc")).alias("value"))
            .select(VALUE_COLS).sort("geo_id", "period_start"))


@transform("razon", 1)
def razon(numerador: pl.DataFrame, denominador: pl.DataFrame, escala: float = 100.0) -> pl.DataFrame:
    """Numerador / denominador × `escala`, donde ambos existen y el denominador no es cero."""
    den = denominador.select("geo_id", "period", pl.col("value").alias("_den"))
    return (numerador.join(den, on=["geo_id", "period"], how="inner").filter(pl.col("_den") != 0)
            .with_columns((pl.col("value") / pl.col("_den") * escala).alias("value"))
            .select(VALUE_COLS).sort("geo_id", "period_start"))


@transform("porcentaje_pib", 1)
def porcentaje_pib(values: pl.DataFrame, pib: pl.DataFrame, rezago_maximo: int = 2) -> pl.DataFrame:
    """Serie mensual como porcentaje del PIB nominal de los últimos cuatro trimestres terminados.

    `pib` es trimestral a tasa anual (como lo publica INEGI): el PIB de un año es el promedio de sus
    cuatro trimestres. Para cada mes se usan los cuatro trimestres más recientes que ya terminaron; si
    el último aún no se publica, los cuatro anteriores (hasta `rezago_maximo` trimestres de atraso).
    """
    p = pib.sort("geo_id", "period_start").with_columns(
        pl.col("value").rolling_mean(window_size=4).over("geo_id").alias("_pib"),
        pl.col("period_start").shift(3).over("geo_id").alias("_primero"),
        pl.col("period_start").dt.offset_by("2mo").alias("_mes"),  # último mes del trimestre
    ).filter(pl.col("_primero") == pl.col("period_start").dt.offset_by("-9mo")).select(
        "geo_id", "_mes", "_pib").sort("_mes")
    return (values.sort("period_start")
            .join_asof(p, left_on="period_start", right_on="_mes", by="geo_id", strategy="backward",
                       check_sortedness=False)
            .filter(pl.col("_pib").is_not_null()
                    & (pl.col("_mes") > pl.col("period_start").dt.offset_by(f"-{3 * (rezago_maximo + 1)}mo")))
            .with_columns((pl.col("value") / pl.col("_pib") * 100).alias("value"))
            .select(VALUE_COLS).sort("geo_id", "period_start"))


@transform("percentil_historico", 1)
def percentil_historico(values: pl.DataFrame, desde: str, trimestral: bool = False) -> pl.DataFrame:
    """Percentil de cada mes en la historia completa de su serie: % de los meses con un valor menor o igual.

    La referencia va de `desde` al último dato (también incluye meses posteriores al que se evalúa). Con
    `trimestral`, la referencia son los cierres de trimestre y el último dato, para que los años con dato
    mensual no pesen más que los que solo lo tienen trimestral.
    """
    v = values.filter(pl.col("period") >= desde).sort("geo_id", "period_start")
    partes = []
    for (_,), g in v.group_by(["geo_id"], maintain_order=True):
        ref = g
        if trimestral:
            ref = g.filter((pl.col("period_start").dt.month() % 3 == 0)
                           | (pl.col("period") == g["period"].max()))
        orden = ref["value"].sort()
        partes.append(g.with_columns(
            pl.Series("value", orden.search_sorted(g["value"], side="right")) / orden.len() * 100))
    return (pl.concat(partes) if partes else v).select(VALUE_COLS)


@transform("tasa_a_porcentaje", 1)
def tasa_a_porcentaje(values: pl.DataFrame, por: float = 100_000) -> pl.DataFrame:
    """Tasa por cada `por` habitantes → de cada 100 habitantes."""
    return values.with_columns(pl.col("value") * 100 / por)


def dato_cercano(values: pl.DataFrame, anio: int, tolerancia: int) -> dict[str, tuple[str, float]]:
    """Por geografía anual, el dato más cercano a `anio` dentro de ±`tolerancia` (en empate, el anterior)."""
    v = (values.with_columns(pl.col("period").cast(pl.Int32).alias("_y"))
         .with_columns((pl.col("_y") - anio).abs().alias("_d")).filter(pl.col("_d") <= tolerancia)
         .sort("geo_id", "_d", "_y").group_by("geo_id", maintain_order=True).first())
    return {g: (p, x) for g, p, x in v.select("geo_id", "period", "value").iter_rows()}


@transform("posicion_grupo", 1)
def posicion_grupo(values: pl.DataFrame, miembros: list[str], foco: str, inicio: int, fin: int,
                   tolerancia: int = 2) -> dict | None:
    """Posición de `foco` en un grupo en dos años: % de los demás con un valor menor (empates, la mitad).

    Solo cuentan los países con dato en ambos años, para que la posición no cambie porque entren o salgan
    países. No dice si un valor alto es favorable.
    """
    v = values.filter(pl.col("geo_id").is_in(miembros))
    a, b = dato_cercano(v, inicio, tolerancia), dato_cercano(v, fin, tolerancia)
    if foco not in a or foco not in b:
        return None
    paises = sorted(set(a) & set(b))
    otros = [g for g in paises if g != foco]
    if not otros:
        return None

    def lugar(datos: dict[str, tuple[str, float]]) -> dict:
        x = datos[foco][1]
        menores = sum(datos[g][1] < x for g in otros)
        iguales = sum(datos[g][1] == x for g in otros)
        valores = sorted(datos[g][1] for g in paises)
        k = len(valores)
        return {"periodo": datos[foco][0], "valor": x, "menores": menores, "iguales": iguales,
                "posicion": (menores + iguales / 2) / len(otros) * 100,
                "mediana": (valores[(k - 1) // 2] + valores[k // 2]) / 2}

    return {"inicio": lugar(a), "fin": lugar(b), "otros": len(otros),
            "paises": [{"geo_id": g, "periodo_inicio": a[g][0], "valor_inicio": a[g][1],
                        "periodo_fin": b[g][0], "valor_fin": b[g][1]} for g in paises]}


@transform("descomposicion_ingreso", 1)
def descomposicion_ingreso(pib: pl.DataFrame, ocupados: pl.DataFrame, poblacion: pl.DataFrame,
                           menores_15: pl.DataFrame, tramos: list[tuple[int, int]]) -> pl.DataFrame:
    """Reparte el crecimiento anual del PIB por persona de una geografía entre tres partes que suman el total.

    PIB/población = PIB/ocupados × ocupados/población de 15+ × población de 15+/población. Los cambios son
    diferencias de logaritmos × 100 entre años (casi iguales a % anual), para que la suma sea exacta.
    `menores_15` es el porcentaje de la población de 0 a 14 años. Es una identidad: reparte, no explica.
    """
    d = pib.select("period", pl.col("value").alias("y"))
    for nombre, serie in (("e", ocupados), ("n", poblacion), ("j", menores_15)):
        d = d.join(serie.select("period", pl.col("value").alias(nombre)), on="period", how="inner")
    if d["period"].is_duplicated().any():
        raise ValueError("descomposicion_ingreso: se espera una sola geografía")
    adultos = pl.col("n") * (1 - pl.col("j") / 100)
    logs = {int(p): v for p, *v in d.select(
        "period", (pl.col("y") / pl.col("n")).log().alias("total"),
        (pl.col("y") / pl.col("e")).log().alias("productividad"),
        (pl.col("e") / adultos).log().alias("ocupacion"),
        (adultos / pl.col("n")).log().alias("edad")).iter_rows()}
    filas = []
    for a, b in tramos:
        if a in logs and b in logs:
            c = [(z - x) / (b - a) * 100 for x, z in zip(logs[a], logs[b], strict=True)]
            filas.append({"desde": a, "hasta": b, "total": c[0], "productividad": c[1], "ocupacion": c[2],
                          "edad": c[3]})
    return pl.DataFrame(filas, schema={"desde": pl.Int64, "hasta": pl.Int64, "total": pl.Float64,
                                       "productividad": pl.Float64, "ocupacion": pl.Float64,
                                       "edad": pl.Float64})
