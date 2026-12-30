"""Datasets de visualización del dashboard D3 · Democracia e instituciones en América Latina y el Caribe.

Los índices son juicios de expertos: nunca se publican sin su intervalo, y las clasificaciones de un país se
atribuyen siempre a la fuente que las hace.
"""

from __future__ import annotations

import polars as pl
import yaml

from observatorio.catalog import Catalog
from observatorio.paths import Paths
from observatorio.pipeline import load_current, read_lock
from observatorio.transform import LineageStep, get_transform
from observatorio.transform.groups import resolve_group
from observatorio.viz_data.common import ChartSpec, write_chart

FOCO = "MEX"
ALC = "G.ALC_CEPAL33"
DESDE = "1978"
VENTANA_CAMBIO = 10
ELECTORAL = "pol.democracia.indices.electoral"
REGIMEN = "pol.democracia.regimen.clase"
REGIMEN_AMB = "pol.democracia.regimen.clase_con_incertidumbre"
COMPONENTES = {
    "elecciones_limpias": "¿Las elecciones son libres y justas?",
    "libertad_asociacion": "¿Partidos y organizaciones civiles operan con libertad?",
    "libertad_expresion": "¿Se respetan la prensa y la expresión?",
    "igualdad_ley": "¿La ley se aplica con imparcialidad y hay acceso a la justicia?",
    "control_judicial": "¿El Ejecutivo acata a tribunales independientes?",
    "control_legislativo": "¿El Congreso y los órganos de control vigilan al Ejecutivo?",
}
CLASES = {0: "Autocracia cerrada", 1: "Autocracia electoral", 2: "Democracia electoral",
          3: "Democracia liberal"}
# Categorías intermedias: el intervalo de la clase alcanza a la vecina.
VECINA = {1: 1, 2: 0, 4: 2, 5: 1, 7: 3, 8: 2}
CAVEATS = [
    "Son juicios de expertos agregados con un modelo estadístico, no conteos ni opinión ciudadana. "
    "Dependen de cómo V-Dem define la democracia.",
    "La banda es un intervalo de credibilidad de 68 %: más estrecho que uno de 95 %. Un cambio que cabe "
    "dentro de las bandas no es concluyente.",
    "Todos los valores son de la versión {version} de V-Dem. Cada versión recalcula también los años "
    "pasados: no se deben mezclar con valores de versiones anteriores.",
    "Lo que depende de una elección, como el fraude, solo se evalúa en años electorales: entre elecciones "
    "conserva el valor de la última.",
    "Existe un debate académico sobre si los juicios de expertos exageran el retroceso democrático "
    "reciente (ver el final de la página).",
]


def _advertencias(paths: Paths) -> list[str]:
    version = read_lock(paths)["vdem"]["source_declared_version"].removesuffix(".0")
    return [c.replace("{version}", version) for c in CAVEATS]


def _con_intervalo(obs: pl.DataFrame, catalog: Catalog, ind_id: str) -> pl.DataFrame:
    """Estimación y límites de un índice, una fila por país y año. Exige los límites."""
    por_variante = {catalog.series_spec(s).variante: s for s in catalog.indicators[ind_id].series}
    base = (obs.filter(pl.col("series_id") == por_variante["estimacion"])
            .select("geo_id", "period", "period_start", "value"))
    for variante, nombre in (("inferior_68", "bajo"), ("superior_68", "alto")):
        base = base.join(obs.filter(pl.col("series_id") == por_variante[variante])
                         .select("geo_id", "period", pl.col("value").alias(nombre)), on=["geo_id", "period"])
    return base.sort("geo_id", "period")


def _clase(obs: pl.DataFrame, ind_id: str, catalog: Catalog) -> pl.DataFrame:
    return (obs.filter(pl.col("series_id") == catalog.indicators[ind_id].series[0])
            .select("geo_id", "period", pl.col("value").cast(pl.Int64).alias("clase")))


def _texto_clase(clase: int, amb: int) -> str:
    """Clase de V-Dem y, si su incertidumbre alcanza la vecina, cuál es."""
    vecina = VECINA.get(amb)
    return CLASES[clase] + (f" (su margen alcanza «{CLASES[vecina].lower()}»)" if vecina is not None else "")


def build(paths: Paths, catalog: Catalog) -> list[str]:
    if "vdem" not in read_lock(paths):
        return []
    obs = load_current(paths).filter(pl.col("series_id").str.starts_with("vdem:"))
    miembros = resolve_group(catalog, ALC, {})
    return [_trayectorias(paths, catalog, obs, miembros), _componentes(paths, catalog, obs, miembros),
            _cambio(paths, catalog, obs, miembros), _fuentes_mexico(paths, catalog, obs)]


def _trayectorias(paths: Paths, catalog: Catalog, obs: pl.DataFrame, miembros: list[str]) -> str:
    """3.1 · Democracia electoral por país, con su banda de incertidumbre."""
    v = _con_intervalo(obs, catalog, ELECTORAL).filter(
        pl.col("geo_id").is_in(miembros) & (pl.col("period") >= DESDE))
    nombres = {g: catalog.geo_name(g) for g in miembros}
    con_dato = set(v["geo_id"])
    paneles = [{"id": g, "titulo": nombres[g]}
               for g in sorted(con_dato, key=lambda g: (g != FOCO, nombres[g]))]
    sin_dato = sorted(nombres[g] for g in miembros if g not in con_dato)
    spec = ChartSpec(
        chart_id="d3/trayectorias",
        question="¿Cómo ha evolucionado la democracia electoral en cada país de América Latina y el Caribe?",
        indicators=[ELECTORAL],
        caveats=[*_advertencias(paths), f"V-Dem no cubre a {', '.join(sin_dato[:-1])} ni {sin_dato[-1]}."],
        groups={ALC: sorted(con_dato)},
    )
    write_chart(paths, catalog, spec,
                {"series": v.select(pl.col("geo_id").alias("panel"), "period", "value", "bajo", "alto")},
                extra={"paneles": paneles, "foco": FOCO})
    return spec.chart_id


def _componentes(paths: Paths, catalog: Catalog, obs: pl.DataFrame, miembros: list[str]) -> str:
    """3.2 · Componentes de la democracia en México, con la mediana regional como referencia."""
    dist = get_transform("distribucion_grupo@1")
    partes, paneles, pasos, inds = [], [], [], []
    for clave, pregunta in COMPONENTES.items():
        ind = f"pol.democracia.componentes.{clave}"
        v = _con_intervalo(obs, catalog, ind).filter(pl.col("period") >= DESDE)
        con_dato = sorted(set(v["geo_id"]) & set(miembros))
        med = dist(v.select("geo_id", "period", "period_start", "value"), con_dato)
        partes.append(v.filter(pl.col("geo_id") == FOCO)
                      .join(med.select("period", "mediana"), on="period", how="left")
                      .select(pl.lit(clave).alias("panel"), "period", "value", "bajo", "alto",
                              pl.col("mediana").alias("referencia")))
        paneles.append({"id": clave, "titulo": catalog.indicators[ind].nombre, "nota": pregunta})
        pasos.append(LineageStep("distribucion_grupo@1", {"cobertura_minima": 0.8}, [ind]).to_dict())
        inds.append(ind)
    fijos = []
    for ind in ("pol.democracia.componentes.sufragio", "pol.democracia.componentes.cargos_electos"):
        s = obs.filter((pl.col("series_id") == catalog.indicators[ind].series[0]) & (pl.col("geo_id") == FOCO)
                       & (pl.col("period") >= DESDE))["value"]
        if s.min() == s.max():
            fijos.append(catalog.indicators[ind].nombre.lower())
    spec = ChartSpec(
        chart_id="d3/componentes-mex",
        question="¿En qué componentes de la democracia se concentran los cambios de México?",
        indicators=inds,
        caveats=[
            *_advertencias(paths),
            "Los cambios de partido en la Presidencia se marcan como contexto: que un índice se mueva "
            "después de una fecha no prueba que esa sea la causa.",
            "La línea gris es la mediana de los países de la región con datos: cada país cuenta igual, sin "
            "importar su tamaño.",
            *([f"No se dibujan {' ni '.join(fijos)}: en México no han cambiado desde {DESDE}."]
              if fijos else []),
        ],
        transformations=pasos,
        groups={ALC: con_dato},
    )
    eventos = [{"id": e.id, "titulo": e.titulo, "inicio": e.fecha_inicio[:4]}
               for e in sorted(catalog.events.values(), key=lambda e: e.fecha_inicio)
               if e.tipo == "alternancia"]
    write_chart(paths, catalog, spec, {"series": pl.concat(partes)},
                extra={"paneles": paneles, "foco": None, "eventos": eventos})
    return spec.chart_id


def _cambio(paths: Paths, catalog: Catalog, obs: pl.DataFrame, miembros: list[str]) -> str:
    """3.4 · Cambio en diez años: separa los cambios mayores que la incertidumbre de los que no lo son."""
    v = _con_intervalo(obs, catalog, ELECTORAL).filter(pl.col("geo_id").is_in(miembros))
    fin = v["period"].max()
    inicio = str(int(fin) - VENTANA_CAMBIO)
    cols = ["geo_id", "value", "bajo", "alto"]
    d = (v.filter(pl.col("period") == inicio).select(cols)
         .join(v.filter(pl.col("period") == fin).select(cols), on="geo_id", suffix="_fin"))
    for ind, nombre in ((REGIMEN, "clase"), (REGIMEN_AMB, "amb")):
        c = _clase(obs, ind, catalog)
        for periodo, sufijo in ((inicio, ""), (fin, "_fin")):
            d = d.join(c.filter(pl.col("period") == periodo)
                       .select("geo_id", pl.col("clase").alias(f"{nombre}{sufijo}")), on="geo_id")
    filas = [{
        "geo_id": f["geo_id"], "nombre": catalog.geo_name(f["geo_id"]),
        "inicio": f["value"], "inicio_bajo": f["bajo"], "inicio_alto": f["alto"],
        "fin": f["value_fin"], "fin_bajo": f["bajo_fin"], "fin_alto": f["alto_fin"],
        "cambio": round(f["value_fin"] - f["value"], 3),
        # Regla: el cambio es mayor que la incertidumbre si los dos intervalos no se tocan.
        "supera_margen": f["bajo_fin"] > f["alto"] or f["alto_fin"] < f["bajo"],
        "clase_inicio": _texto_clase(f["clase"], f["amb"]),
        "clase_fin": _texto_clase(f["clase_fin"], f["amb_fin"]),
    } for f in d.iter_rows(named=True)]
    filas.sort(key=lambda f: f["cambio"])
    clases = _clase(obs, REGIMEN, catalog).filter(pl.col("geo_id") == FOCO).sort("period")
    actual = clases["clase"][-1]
    otras = clases.filter(pl.col("clase") != actual)["period"]
    mex = next(f for f in filas if f["geo_id"] == FOCO)
    spec = ChartSpec(
        chart_id="d3/cambio-alc",
        question=(f"¿Qué países de la región cambiaron entre {inicio} y {fin} más que su margen de "
                  "incertidumbre?"),
        indicators=[ELECTORAL, REGIMEN, REGIMEN_AMB],
        caveats=[
            *_advertencias(paths),
            f"El cambio depende del año de inicio: la regla es siempre {VENTANA_CAMBIO} años antes del "
            "último dato.",
            "Un cambio «mayor que el margen» significa que los intervalos de los dos años no se tocan. No "
            "dice cuál fue la causa.",
            "La clasificación parte un índice continuo con umbrales: un país cercano a un umbral puede "
            "cambiar de clase con un cambio pequeño. Por eso se indica cuándo su margen alcanza la clase "
            "vecina.",
        ],
        groups={ALC: sorted(f["geo_id"] for f in filas)},
        periodos=[inicio, fin],
    )
    write_chart(paths, catalog, spec, {"filas": pl.DataFrame(filas)}, extra={
        "foco": FOCO, "anio_inicio": inicio, "anio_fin": fin,
        "mexico": {**mex, "clase_desde": min(p for p in clases["period"] if p > otras.max())}})
    return spec.chart_id


def _supera_margen(inicio: dict, fin: dict) -> bool | None:
    """Los intervalos no se tocan. None si la fuente no publica intervalos."""
    if "bajo" not in inicio or "bajo" not in fin:
        return None
    return fin["bajo"] > inicio["alto"] or fin["alto"] < inicio["bajo"]


def _fuentes_mexico(paths: Paths, catalog: Catalog, obs: pl.DataFrame) -> str:
    """3.3 · México según tres fuentes. IDEA y Freedom House son cifras citadas (catalog/citas), no dataset:
    sus condiciones no permiten redistribuir la base completa."""
    c = yaml.safe_load((paths.catalog / "citas" / "democracia_mex.yaml").read_text(encoding="utf-8"))
    v = _con_intervalo(obs, catalog, ELECTORAL).filter(pl.col("geo_id") == FOCO)

    def vdem(anio: str) -> dict:
        f = v.filter(pl.col("period") == anio).row(0, named=True)
        return {"valor": f["value"], "bajo": f["bajo"], "alto": f["alto"]}

    en_fin = (pl.col("geo_id") == FOCO) & (pl.col("period") == c["anio_fin"])
    clase, amb = (_clase(obs, i, catalog).filter(en_fin)["clase"][0] for i in (REGIMEN, REGIMEN_AMB))
    nombre, _, margen = _texto_clase(clase, amb).partition(" (")
    filas = [{"fuente": "V-Dem", "url": str(catalog.sources["vdem"].url), "escala": 1,
              "mide": "Democracia electoral: sufragio, cargos electos, elecciones limpias y libertades "
                      "(0 a 1)",
              "inicio": vdem(c["anio_inicio"]), "fin": vdem(c["anio_fin"]),
              "descripcion": f"«{nombre}»" + (f" ({margen}" if margen else "")}]
    filas += [{**q, "consultado": f"{q['consultado']:%d/%m/%Y}"} for q in c["citas"]]
    for f in filas:
        f["supera_margen"] = _supera_margen(f["inicio"], f["fin"])
    nuevo = v["period"].max()
    aviso = [f"V-Dem ya publica {nuevo}; la tabla llega a {c['anio_fin']} porque las citas de las otras "
             "fuentes aún no se actualizan."] if nuevo > c["anio_fin"] else []
    spec = ChartSpec(
        chart_id="d3/fuentes-mex",
        question="¿Coinciden V-Dem, International IDEA y Freedom House sobre México?",
        indicators=[ELECTORAL, REGIMEN, REGIMEN_AMB],
        caveats=[
            "Cada fuente mide un concepto distinto y con otra escala: los valores no se comparan entre sí, "
            "solo la dirección y el tamaño del cambio dentro de cada una.",
            "No son tres verificaciones independientes: International IDEA usa, entre otros insumos, "
            "indicadores de V-Dem y de Freedom House.",
            f"Se compara {c['anio_inicio']} con {c['anio_fin']} porque {c['anio_inicio']} es el primer año "
            "con página pública de México en el sitio actual de Freedom House.",
            "Los valores de International IDEA y Freedom House son citas puntuales de sus publicaciones, "
            f"consultadas el {c['citas'][0]['consultado']:%d/%m/%Y}; sus bases completas no se redistribuyen "
            "aquí.",
            *aviso,
        ],
        periodos=[c["anio_inicio"], c["anio_fin"]],
        advertir_fuentes=False,
    )
    write_chart(paths, catalog, spec, {}, extra={"filas": filas, "anio_inicio": c["anio_inicio"],
                                                 "anio_fin": c["anio_fin"]})
    return spec.chart_id
