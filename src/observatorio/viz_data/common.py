"""Escritura de datasets de visualización con su archivo de procedencia.

Contrato (docs/diseno/06-pipeline-y-validacion.md §9): cada gráfica recibe
`site/data/{chart_id}/data.json` (solo lo que dibuja), un CSV por tabla para descarga y
`provenance.json` con la cadena completa hasta los archivos crudos.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import polars as pl

from observatorio.catalog import Catalog
from observatorio.ingestion.base import RawStore, _git_sha
from observatorio.paths import Paths
from observatorio.pipeline import read_lock
from observatorio.staging.banxico_sie import codigo_fuente

CAMPOS_CITA = ("fuente", "url", "referencia", "consultado", "archivo")


@dataclass
class ChartSpec:
    chart_id: str
    question: str
    indicators: list[str]
    caveats: list[str]
    transformations: list[dict] = field(default_factory=list)
    groups: dict[str, list[str]] = field(default_factory=dict)
    # Si se indica, solo estas series aparecen en la procedencia y en las advertencias de fuente
    # (p. ej., la gráfica usa la población de WDI pero no la del FMI).
    series_usadas: list[str] | None = None
    # Años que cubre la gráfica cuando sus tablas no tienen columna de periodo (p. ej., sumas).
    periodos: list[str] | None = None
    # Falso en gráficas de conjunto: las advertencias de "una sola fuente" están en la sección de cada
    # indicador.
    advertir_fuentes: bool = True
    # Cifras citadas de `catalog/citas/` (no pasan por el pipeline). Cada una exige los campos de CAMPOS_CITA.
    citas: list[dict[str, str]] = field(default_factory=list)


def series_base(catalog: Catalog, ind_id: str) -> list[str]:
    """Series de un indicador o, si es derivado, las del indicador del que parte (en cadena)."""
    ind = catalog.indicators[ind_id]
    if ind.series or not ind.derivacion or "indicador" not in ind.derivacion.parametros:
        return list(ind.series)
    return series_base(catalog, str(ind.derivacion.parametros["indicador"]))


def _es_archivo_de(codigo: str, archivo: str) -> bool:
    """El código aparece completo en el nombre: `SG1` está en `sie_SG1.json`, no en `sie_SG10.json`."""
    return re.search(rf"(?<![A-Za-z0-9]){re.escape(codigo)}(?![A-Za-z0-9])", archivo) is not None


def _series_provenance(paths: Paths, catalog: Catalog, indicator_ids: list[str]) -> list[dict]:
    lock = read_lock(paths)
    store = RawStore(paths.raw, paths.root)
    out, seen = [], set()
    for ind_id in indicator_ids:
        ind = catalog.indicators[ind_id]
        series = list(ind.series)
        if ind.derivacion:
            series += series_base(catalog, ind_id)
        for sid in series:
            if sid in seen:
                continue
            seen.add(sid)
            dataset_id = sid.split(":", 1)[0]
            if dataset_id not in lock:  # serie del catálogo aún no publicada
                continue
            ds = catalog.datasets[dataset_id]
            entry = lock[dataset_id]
            manifest = store.manifest(ds.fuente, dataset_id, entry["vintage"])
            # Si ningún archivo lleva el código de la serie (la fuente publica todo junto), la serie sale
            # del conjunto: se listan todos los archivos de la versión y se dice así.
            propios = [f for f in manifest["files"]
                       if _es_archivo_de(codigo_fuente(sid.split(":", 1)[1]), f["name"])]
            out.append({
                "series_id": sid,
                "dataset": ds.nombre,
                "source": catalog.sources[ds.fuente].nombre,
                "vintage": entry["vintage"],
                "retrieved_at": manifest["retrieved_at"],
                "source_declared_version": manifest.get("source_declared_version"),
                "raw_content_sha256": manifest["content_sha256"],
                "raw_files": [{"name": f["name"], "sha256": f["sha256"], "url": f["url"]}
                              for f in propios or manifest["files"]],
                "raw_files_compartidos": not propios,
                "license": ds.licencia.nombre,
                "license_url": str(ds.licencia.url),
                "validation_status": entry.get("validation_status"),
                "known_breaks": [b.model_dump() for b in ds.rupturas_conocidas if b.serie == sid],
            })
    return out


def write_chart(paths: Paths, catalog: Catalog, spec: ChartSpec,
                tables: dict[str, pl.DataFrame], extra: dict | None = None) -> Path:
    out = paths.site_data / spec.chart_id
    out.mkdir(parents=True, exist_ok=True)
    payload = {name: df.with_columns(pl.col(pl.Date).cast(pl.String)).to_dicts()
               for name, df in tables.items()}
    if extra:
        payload.update(extra)
    (out / "data.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    for name, df in tables.items():
        df.write_csv(out / f"{name}.csv")
    series = _series_provenance(paths, catalog, spec.indicators)
    if spec.series_usadas is not None:
        series = [s for s in series if s["series_id"] in spec.series_usadas]
    # Indicadores sin una segunda fuente independiente → advertencia explícita.
    from observatorio.validation.cross_source import series_origin

    una_fuente: dict[str, list[str]] = {}
    for ind_id in spec.indicators if spec.advertir_fuentes else []:
        ind = catalog.indicators[ind_id]
        base = series_base(catalog, ind_id)
        if not ind.series and any(catalog.indicators[i].series == base for i in spec.indicators):
            continue  # derivado de un indicador que ya está en la gráfica: misma advertencia
        base = [b for b in base if b.split(":", 1)[0] in read_lock(paths)  # solo lo publicado
                and catalog.series_spec(b).variante in ("estimacion", "mediana")
                and (spec.series_usadas is None or b in spec.series_usadas)]
        origins = {series_origin(catalog, s) for s in base}
        if len(origins) >= 2:
            dis = [d for d in catalog.discrepancies.values() if set(d.series) <= set(base)]
            spec.caveats.append(
                f"{ind.nombre}: contrastado con fuentes independientes "
                f"({', '.join(base[1:])})"
                + (f"; diferencias documentadas en {', '.join(d.id for d in dis)} "
                   f"(estado: {', '.join(d.estado for d in dis)})." if dis
                   else "; las diferencias aún no están documentadas."))
        # Comparación con un registro independiente de OTRO concepto, documentada como discrepancia.
        relacionadas = [d for d in catalog.discrepancies.values()
                        if set(base) & set(d.series)
                        and {series_origin(catalog, s) for s in d.series} - origins]
        # Mismo concepto si alguna serie de otro origen en la discrepancia pertenece a este indicador.
        es_mismo = {d.id: any(catalog.series_spec(x).indicador == ind_id
                              for x in d.series if series_origin(catalog, x) not in origins)
                    for d in relacionadas}
        mismo = [d for d in relacionadas if es_mismo[d.id]]
        otros = [d for d in relacionadas if not es_mismo[d.id]]
        if len(origins) < 2 and mismo:
            spec.caveats.append(
                f"{ind.nombre}: esta gráfica usa una sola fuente; está contrastada con otra fuente del "
                f"mismo concepto en {', '.join(d.id for d in mismo)} "
                f"(estado: {', '.join(d.estado for d in mismo)}).")
        elif len(origins) < 2 and otros:
            spec.caveats.append(
                f"{ind.nombre}: sin otra fuente del mismo concepto; comparado con un registro independiente "
                f"de concepto distinto en {', '.join(d.id for d in otros)} "
                f"(estado: {', '.join(d.estado for d in otros)}).")
        elif len(origins) < 2:
            una_fuente.setdefault(", ".join(sorted(origins)), []).append(ind.nombre)
    for origen, nombres in una_fuente.items():
        spec.caveats.append(
            f"{'; '.join(nombres)}: por ahora {'provienen' if len(nombres) > 1 else 'proviene'} de una sola "
            f"fuente ({origen}); aún sin verificar contra una fuente independiente.")
    # Valores revisados como "dudoso" que aparecen en esta gráfica → advertencia automática.
    sids = {s["series_id"] for s in series}
    geos = {g for df in tables.values() if "geo_id" in df.columns for g in df["geo_id"].to_list()}
    geos |= {g for members in spec.groups.values() for g in members}
    # Solo los años que la gráfica muestra: columnas `period` o `anio_*` de sus tablas.
    periods: set[str] = set(spec.periodos or [])
    for df in ([] if spec.periodos else tables.values()):
        for col in df.columns:
            if col == "period" or col.startswith("anio"):
                periods |= {str(v) for v in df[col].drop_nulls().to_list()}
    doubtful = [r for r in catalog.outlier_reviews.values()
                if r.resolucion in ("dudoso", "ruptura_metodologica")
                and r.serie in sids and r.geo in geos and (not periods or r.periodo in periods)]
    if doubtful:
        spec.caveats.append(
            "Valores de la fuente marcados como dudosos o con ruptura metodológica tras revisión "
            "(se conservan): "
            + "; ".join(f"{catalog.geo_name(r.geo)} {r.periodo}"
                        + (" (ruptura)" if r.resolucion == "ruptura_metodologica" else "")
                        for r in doubtful)
            + ". Ver catalog/revisiones/.")
    provenance = {
        "chart_id": spec.chart_id,
        "question": spec.question,
        "built_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "git_sha": _git_sha(paths.root),
        "indicators": [{"id": i, "nombre": catalog.indicators[i].nombre,
                        "unidad": catalog.indicators[i].unidad,
                        "derivacion": (catalog.indicators[i].derivacion.model_dump()
                                       if catalog.indicators[i].derivacion else None)}
                       for i in spec.indicators],
        "series": series,
        "citas": spec.citas,
        "transformations": spec.transformations,
        "groups": spec.groups,
        "caveats": spec.caveats,
        "licenses": sorted({s["license"] for s in series}),
    }
    missing = [k for k in ("series", "caveats") if not provenance[k]]
    if spec.citas and "series" in missing:  # una gráfica puede apoyarse solo en citas, si están completas
        missing.remove("series")
    missing += [f"cita.{k}" for c in spec.citas for k in CAMPOS_CITA if not c.get(k)]
    if missing:  # Compuerta C5: sin procedencia completa no se publica.
        raise ValueError(f"{spec.chart_id}: procedencia incompleta ({missing})")
    (out / "provenance.json").write_text(
        json.dumps(provenance, ensure_ascii=False, indent=2), encoding="utf-8")
    return out
