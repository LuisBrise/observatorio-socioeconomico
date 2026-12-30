"""Parser de la tabla 1 del reporte de la Estadística de Nacimientos Registrados (INEGI, PDF).

La tabla cruza el año en que ocurrió cada nacimiento con el año en que se registró. INEGI no la ofrece en su
API, así que se lee del reporte y se comprueba con sus propias sumas: cada fila debe sumar el total impreso y
ninguna celda puede ser de un registro anterior al nacimiento. Si algo no cuadra, falla sin guardar nada.

Series (periodo = año en que ocurrieron los nacimientos):
- `ocurridos`: nacimientos de ese año registrados hasta la fecha del reporte.
- `ocurridos_mismo_anio`: los que además se registraron ese mismo año.
Estatus P: aún no pasan dos años desde el nacimiento y el total va a subir (INEGI: en dos años se registra más
de 94 %).
"""

from __future__ import annotations

import re
from pathlib import Path

import polars as pl
from pypdf import PdfReader

TITULO = "a partir del año en que ocurrieron"
_NUMERO = re.compile(r"\d{1,3}(?: \d{3})*")


def leer_tabla(texto: str) -> dict[int, dict[int, int]]:
    """{año de ocurrencia: {año de registro: nacimientos}} a partir del texto de la página."""
    if TITULO not in texto:
        raise ValueError("ENR: no se encontró la tabla de año de ocurrencia y registro")
    # INEGI separa los miles con un espacio fino.
    texto = re.sub(r"[\u00a0\u2009\u202f]", " ", texto.split(TITULO, 1)[1])
    lineas = [ln.strip() for ln in texto.splitlines() if ln.strip()]
    encabezado = next((ln for ln in lineas if ln.lower().startswith("ocurrencia")), "")
    anios = [int(a) for a in re.findall(r"\b20\d{2}\b", encabezado)]
    if len(anios) < 3 or anios != list(range(anios[0], anios[-1] + 1)):
        raise ValueError(f"ENR: encabezado de años inesperado: {encabezado!r}")
    tabla: dict[int, dict[int, int]] = {}
    for ln in lineas:
        celdas = re.split(r" {2,}", ln)
        if not (re.fullmatch(r"20\d{2}", celdas[0]) and all(_NUMERO.fullmatch(c) for c in celdas[1:])
                and len(celdas) > 2) or int(celdas[0]) in tabla:
            continue
        ocurrencia, valores = int(celdas[0]), [int(c.replace(" ", "")) for c in celdas[1:]]
        registro = [a for a in anios if a >= ocurrencia]
        if len(valores) != len(registro) + 1:
            continue  # otra tabla o gráfica de la página
        if sum(valores[:-1]) != valores[-1]:
            raise ValueError(f"ENR: la fila {ocurrencia} suma {sum(valores[:-1])}, no {valores[-1]}")
        tabla[ocurrencia] = dict(zip(registro, valores[:-1], strict=True))
    if sorted(tabla) != anios:
        raise ValueError(f"ENR: se leyeron las filas {sorted(tabla)} y se esperaban {anios}")
    return tabla


def parse_inegi_enr(raw_dir: Path, dataset_id: str, vintage: str) -> tuple[pl.DataFrame, pl.DataFrame]:
    from observatorio.staging import GEO_SCHEMA, STAGING_SCHEMA

    archivos = sorted(raw_dir.glob("*.pdf"))
    if len(archivos) != 1:
        raise ValueError(f"ENR: se esperaba un reporte en PDF y hay {len(archivos)}")
    paginas = [p.extract_text(extraction_mode="layout") for p in PdfReader(archivos[0]).pages]
    tabla = leer_tabla(next((t for t in paginas if TITULO in t), ""))
    ultimo = max(tabla)
    filas = [{"dataset_id": dataset_id, "vintage_id": vintage, "source_series": serie, "source_geo": "MEX",
              "source_geo_name": "Estados Unidos Mexicanos", "source_period": str(anio),
              "value": float(valor), "source_obs_status": estatus}
             for anio, celdas in tabla.items()
             for serie, valor, estatus in (
                 ("ocurridos", sum(celdas.values()), "P" if ultimo - anio < 2 else ""),
                 ("ocurridos_mismo_anio", celdas[anio], ""))]
    geos = [{"source_geo": "MEX", "name": "Estados Unidos Mexicanos", "is_aggregate": False}]
    return pl.DataFrame(filas, schema=STAGING_SCHEMA), pl.DataFrame(geos, schema=GEO_SCHEMA)
