"""Parser de la API del SIE de Banxico (`sie_{id}.json`).

- Series mensuales: código del SIE tal cual, periodo `AAAAMmm`.
- Series diarias declaradas en `FIN_DE_MES`: se toma el último valor de cada mes, con el código
  `{id}.fin_de_mes`. Sirve para tasas de política, que son constantes entre decisiones. El mes en
  curso se marca "P" porque aún puede cambiar; el dato diario completo queda en el archivo crudo.
- Flujos acumulados desde enero (cuentas fiscales, `ACUMULADAS`): se convierten al flujo de cada mes,
  con el código `{id}.flujo_mensual`. Si falta el mes anterior, el flujo no se calcula.
- Cuentas fiscales y balanza comercial: se exige que los totales sean la suma de sus partes en todos los
  meses (`IDENTIDADES`).
- Se omiten las fechas sin dato ("N/E") y los ceros de las series de tipo de cambio: Banxico rellena
  con 0.0000 los meses anteriores al inicio del FIX (enero a octubre de 1991).
"""

from __future__ import annotations

import json
from calendar import monthrange
from pathlib import Path

import polars as pl

FIN_DE_MES = {"SF61745"}
CERO_ES_VACIO = {"SF17908"}
ACUMULADAS = {"SG1", "SG5", "SG8", "SG10", "SG41"}
# Total → (partes con su signo, tolerancia en la unidad de la fuente).
IDENTIDADES: dict[str, tuple[dict[str, int], float]] = {
    "SG41": ({"SG8": 1, "SG1": -1}, 1),          # balance = ingresos − gasto (millones de pesos)
    # Balanza comercial, en miles de dólares
    "SE28294": ({"SE36593": 1, "SE36595": -1}, 10),  # saldo = exportaciones − importaciones
    "SE36600": ({"SE32150": 1, "SE32189": -1}, 10),  # saldo petrolero
    "SE36593": ({"SE32150": 1, "SE35397": 1}, 10),   # exportaciones = petroleras + no petroleras
    "SE36595": ({"SE32189": 1, "SE35399": 1}, 10),   # importaciones = petroleras + no petroleras
    "SE35398": ({"SE44330": 1, "SE44331": 1}, 10),   # manufacturas = a EE.UU. + resto del mundo
}
# Se descargan solo para verificar los totales; quedan en el archivo crudo y no se publican como series.
SOLO_CONTROL = {"SE32150", "SE32189", "SE35397", "SE35399", "SE44331"}
SUFIJOS = (".fin_de_mes", ".flujo_mensual")  # agregados aquí al código de la fuente


def codigo_fuente(codigo: str) -> str:
    """Código de la serie en el SIE, sin los sufijos que agrega este parser."""
    for s in SUFIJOS:
        codigo = codigo.removesuffix(s)
    return codigo


def _desacumular(meses: dict[str, float]) -> dict[str, float]:
    """Acumulado desde enero → flujo del mes (periodos `AAAAMmm`)."""
    out = {}
    for p, v in meses.items():
        mes = int(p[5:])
        previo = 0.0 if mes == 1 else meses.get(f"{p[:5]}{mes - 1:02d}")
        if previo is not None:
            out[p] = v - previo
    return out


def _verificar_identidades(series: dict[str, dict[str, float]]) -> None:
    """Los totales que publica la fuente deben ser la suma de sus partes, en todos los meses comunes."""
    for total, (partes, tolerancia) in IDENTIDADES.items():
        if not {total, *partes} <= set(series):
            continue
        usadas = [series[total], *(series[p] for p in partes)]
        inicio = max(min(x) for x in usadas)  # algunas series empiezan antes que otras
        meses = {p for p in usadas[0] if p >= inicio}
        if any({p for p in x if p >= inicio} != meses for x in usadas):
            raise ValueError(f"{total}: el total y sus partes no cubren los mismos meses")
        suma = {p: sum(signo * series[c][p] for c, signo in partes.items()) for p in meses}
        malos = sorted(p for p in meses if abs(series[total][p] - suma[p]) > tolerancia)
        if malos:
            raise ValueError(f"{total}: el total no es la suma de sus partes en {len(malos)} meses "
                             f"({malos[0]}…)")


def parse_banxico_sie(raw_dir: Path, dataset_id: str, vintage: str) -> tuple[pl.DataFrame, pl.DataFrame]:
    from observatorio.staging import GEO_SCHEMA, STAGING_SCHEMA

    rows, valores = [], {}
    for path in sorted(raw_dir.glob("sie_*.json")):
        serie = json.loads(path.read_text(encoding="utf-8"))["bmx"]["series"][0]
        codigo, fin_de_mes = serie["idSerie"], serie["idSerie"] in FIN_DE_MES
        meses: dict[str, tuple[int, float]] = {}
        for obs in serie["datos"]:
            if obs["dato"] in ("N/E", ""):
                continue
            valor = float(obs["dato"].replace(",", ""))
            if valor == 0 and codigo in CERO_ES_VACIO:
                continue
            dia, mes, anio = (int(x) for x in obs["fecha"].split("/"))
            periodo = f"{anio}M{mes:02d}"
            if not fin_de_mes and periodo in meses:
                raise ValueError(f"{path.name}: más de un dato en {periodo}; la serie no es mensual")
            if periodo not in meses or dia > meses[periodo][0]:
                meses[periodo] = (dia, valor)
        valores[codigo] = {p: v for p, (_, v) in meses.items()}
        if codigo in SOLO_CONTROL:
            continue
        if codigo in ACUMULADAS:
            meses = {p: (1, v) for p, v in _desacumular(valores[codigo]).items()}
        sufijo = ".fin_de_mes" if fin_de_mes else ".flujo_mensual" if codigo in ACUMULADAS else ""
        for periodo, (dia, valor) in meses.items():
            abierto = fin_de_mes and dia < monthrange(int(periodo[:4]), int(periodo[5:]))[1]
            rows.append({"dataset_id": dataset_id, "vintage_id": vintage,
                         "source_series": codigo + sufijo,
                         "source_geo": "MEX", "source_geo_name": "México", "source_period": periodo,
                         "value": valor, "source_obs_status": "P" if abierto else ""})
    _verificar_identidades(valores)
    obs = pl.DataFrame(rows, schema=STAGING_SCHEMA)
    geos = pl.DataFrame([{"source_geo": "MEX", "name": "México", "is_aggregate": False}], schema=GEO_SCHEMA)
    return obs, geos
