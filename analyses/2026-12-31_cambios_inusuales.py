"""Análisis reproducible: ¿la lista de cambios inusuales da pocas falsas alarmas y qué habría señalado antes?

Uso: uv run python analyses/2026-12-31_cambios_inusuales.py   (minuto y medio con 4 procesadores)
Lee los vintages fijados en catalog/vintages.lock.yaml y escribe en analyses/resultados/ un informe (.md) y
las cifras que cita el tablero (.json). Sustenta D-040.

1. Calibración: series simuladas donde no pasa nada especial. ¿En cuántos casos la regla señala algo?
   Se compara con la regla ingenua (contar cuántos cambios del pasado fueron tan grandes).
   También se calibran dos versiones descartadas, que solo cambian la forma de medir la distancia.
2. Retrospectiva: la misma regla aplicada mes a mes con los datos hasta ese mes. Usa las cifras de hoy, ya
   revisadas, no las que se conocían entonces.
"""

from __future__ import annotations

import json
from concurrent.futures import ProcessPoolExecutor
from datetime import date
from multiprocessing import get_context
from zlib import crc32

import numpy as np
import polars as pl

from observatorio.analysis.cambios import (
    MINIMO,
    RESERVA,
    TASA_FALSAS,
    _mes_anterior,
    benjamini_hochberg,
    cambios_12m,
    distancia,
    probabilidad,
)
from observatorio.catalog import load_catalog
from observatorio.paths import default_paths
from observatorio.pipeline import load_current, read_lock
from observatorio.viz_data.d2 import VENTANA, _mes, series_cambios
from observatorio.viz_data.d2_cambios import RESULTADOS

N_SERIES, LARGO, REPETICIONES, SIM = 19, 250, 400, 600
DESDE = "2015-01"
NULOS = {"paseo": "cada mes sube o baja al azar",
         "persistente": "vuelve despacio a lo habitual (0.97 al mes)"}


def _en_unidades(x: np.ndarray) -> np.ndarray:
    return np.abs(x[..., -1] - np.median(x[..., :-RESERVA], axis=-1))


def _con_mediana(x: np.ndarray) -> np.ndarray:
    referencia = x[..., :-RESERVA]
    centro = np.median(referencia, axis=-1)
    return np.abs(x[..., -1] - centro) / np.median(np.abs(referencia - centro[..., None]), axis=-1)


VERSIONES = {
    "regla": ("Usada: distancia entre el promedio de las distancias habituales", distancia),
    "unidades": ("Descartada: distancia en las unidades de la serie", _en_unidades),
    "mediana": ("Descartada: distancia entre la mediana de las distancias habituales", _con_mediana),
}


def _nula(tipo: str, azar: np.random.Generator) -> np.ndarray:
    if tipo == "paseo":
        return np.convolve(azar.standard_t(5, size=LARGO + 11), np.ones(12), "valid")
    e, x = azar.standard_t(5, size=LARGO + 300), np.zeros(LARGO + 300)
    for t in range(1, len(x)):
        x[t] = 0.97 * x[t - 1] + e[t]
    return x[-LARGO:]


def _ingenua(x: np.ndarray) -> float:
    d = np.abs(x - np.median(x))
    return (1 + (d[:-1] >= d[-1]).sum()) / len(x)


def calibrar(args: tuple[str, str, int, int]) -> tuple[str, str, int, int, int]:
    """Grupos de series sin nada especial en que señalan algo la versión y la cuenta ingenua."""
    version, tipo, semilla, n = args
    azar, regla, ingenua = np.random.default_rng(semilla), 0, 0
    medida = VERSIONES[version][1]
    for _ in range(n):
        xs = [_nula(tipo, azar) for _ in range(N_SERIES)]
        regla += any(benjamini_hochberg([probabilidad(x, int(azar.integers(2**31)), SIM, medida=medida)
                                        for x in xs]))
        ingenua += any(benjamini_hochberg([_ingenua(x) for x in xs]))
    return version, tipo, n, regla, ingenua


def _series() -> list:
    paths = default_paths()
    cat = load_catalog(paths.catalog)
    return series_cambios(load_current(paths), cat, read_lock(paths))


def retrospectiva(meses: list[str]) -> list[tuple[str, str]]:
    senaladas = []
    series = _series()
    for mes in meses:
        ids, ps = [], []
        for s in series:
            datos = s.valores.filter(pl.col("period") <= mes)
            if datos.is_empty() or datos["period"].max() < _mes_anterior(mes, 3):
                continue
            ruptura = s.ruptura if s.ruptura and s.ruptura <= datos["period"].max() else None
            c = cambios_12m(datos, s.unidad == "%", VENTANA, ruptura)
            if len(c) >= MINIMO:
                ids.append(s.id)
                ps.append(probabilidad(list(c.values()), crc32(s.id.encode()), 2_000))
        senaladas += [(i, mes) for i, d in zip(ids, benjamini_hochberg(ps), strict=True) if d]
    return senaladas


def episodios(senaladas: list[tuple[str, str]], etiquetas: dict[str, str]) -> list[dict]:
    """Meses seguidos señalados en el mismo indicador, en orden de fecha."""
    out = []
    for i in etiquetas:
        for mes in sorted(m for s, m in senaladas if s == i):
            if out and out[-1]["id"] == i and out[-1]["hasta"] == _mes_anterior(mes):
                out[-1]["hasta"] = mes
            else:
                out.append({"id": i, "etiqueta": etiquetas[i], "desde": mes, "hasta": mes})
    return sorted(out, key=lambda e: (e["desde"], e["id"]))


def main() -> None:
    paths = default_paths()
    series = _series()
    hasta = max(s.valores["period"].max() for s in series if "Q" not in s.valores["period"].max())
    meses = [m for a in range(int(DESDE[:4]), int(hasta[:4]) + 1) for k in range(1, 13)
             if DESDE <= (m := f"{a}-{k:02d}") <= hasta]
    # Procesos nuevos («spawn»): Polars se bloquea si se duplica un proceso que ya lo usó.
    with ProcessPoolExecutor(4, mp_context=get_context("spawn")) as grupo:
        tareas = [(v, t, 10 * i + j, REPETICIONES // 4)
                  for v in VERSIONES for i, t in enumerate(NULOS) for j in range(4)]
        partes = list(grupo.map(calibrar, tareas))
        senaladas = [x for r in grupo.map(retrospectiva, [meses[i::4] for i in range(4)]) for x in r]
    calibracion: dict[str, dict[str, float]] = {v: {} for v in ("ingenua", *VERSIONES)}
    for t in NULOS:
        for v in VERSIONES:
            propias = [p for p in partes if p[:2] == (v, t)]
            n = sum(p[2] for p in propias)
            calibracion[v][t] = round(sum(p[3] for p in propias) / n, 3)
            if v == "regla":
                calibracion["ingenua"][t] = round(sum(p[4] for p in propias) / n, 3)
    igae = next(s for s in series if s.id == "igae_sa")
    abril = list(cambios_12m(igae.valores.filter(pl.col("period") <= "2020-04"), True, VENTANA).values())
    prueba = {v: round(probabilidad(abril, 1, 10_000, medida=m), 4) for v, (_, m) in VERSIONES.items()}
    eps = episodios(senaladas, {s.id: s.etiqueta for s in series})
    for e in eps:
        e["texto"] = _mes(e["desde"]) + ("" if e["desde"] == e["hasta"] else f" a {_mes(e['hasta'])}")
    retro = {"desde": DESDE, "hasta": hasta, "desde_texto": _mes(DESDE), "hasta_texto": _mes(hasta),
             "meses": len(meses),
             "con_alguno": len({m for _, m in senaladas}), "episodios": eps}
    lock = read_lock(paths)
    usados = sorted({x.split(":", 1)[0] for s in series for x in s.series})
    vintages = {d: lock[d]["vintage"] for d in usados}
    destino = paths.root / RESULTADOS
    salida = {"generado": date.today().isoformat(), "vintages": vintages, "calibracion": calibracion,
              "igae_2020_04": prueba, "retro": retro}
    destino.write_text(json.dumps(salida, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    def pct(v: float) -> str:
        return f"{v * 100:.0f} %"

    columnas = " | ".join(f"Serie que {texto}" for texto in NULOS.values())
    filas = "\n".join(f"| {nombre} | " + " | ".join(pct(calibracion[v][t]) for t in NULOS)
                      + f" | {prueba.get(v, '—')} |"
                      for v, nombre in {"ingenua": "Ingenua: contar récords del pasado",
                                        **{v: n for v, (n, _) in VERSIONES.items()}}.items())
    lista = "\n".join(f"| {e['etiqueta']} | {e['texto']} |" for e in eps)
    destino.with_suffix(".md").write_text(f"""# Lista de cambios inusuales: calibración y retrospectiva

Generado por `analyses/2026-12-31_cambios_inusuales.py` con los vintages
{', '.join(f'`{d}@{v}`' for d, v in vintages.items())}.

## 1. ¿Cuántas falsas alarmas da?

[ANÁLISIS] {REPETICIONES} grupos de {N_SERIES} series simuladas de {LARGO} meses donde no pasa nada especial.
La tabla dice en qué proporción de los grupos la regla señala al menos una serie. Lo prometido es
{pct(TASA_FALSAS)} o menos; la simulación tiene un margen de unos 3 puntos.

| Versión | {columnas} | Caída del IGAE, abr 2020 |
|---|---|---|---|
{filas}

La regla ingenua cuenta cuántos cambios del pasado fueron tan grandes como el último. Falla porque los cambios
a 12 meses de meses vecinos se parecen: un récord es más frecuente de lo que esa cuenta supone.

La última columna es la proporción de historias simuladas que se alejan tanto como la caída real de la
actividad en abril de 2020; mientras más baja, más claramente destaca. Medir en las unidades de la serie da
pocas falsas alarmas, pero no señala esa caída. Usar la mediana de las distancias rinde parecido; se descartó
porque vale cero, y no sirve para dividir, si una serie pasa más de la mitad del tiempo sin moverse.

**La elección se hizo viendo ese caso.** Por eso, que la regla señale 2020 en la retrospectiva no es una
prueba independiente de que funcione. Las tasas de falsas alarmas sí lo son: salen de series simuladas.

Límites: las series simuladas son independientes entre sí y las reales no lo son. La regla supone que cada
serie vuelve a lo habitual; en una serie con tendencia muy larga daría más falsas alarmas.

## 2. ¿Qué habría señalado antes?

[ANÁLISIS] Aplicada mes a mes de {_mes(DESDE)} a {_mes(hasta)}, con los datos hasta cada mes, la regla señala
algo en {retro['con_alguno']} de {retro['meses']} meses. Usa las cifras de hoy, ya revisadas, no las que se
conocían entonces.

| Indicador | Meses señalados |
|---|---|
{lista}
""", encoding="utf-8")


if __name__ == "__main__":
    main()
