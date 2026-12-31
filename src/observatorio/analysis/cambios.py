"""Detector de cambios inusuales (docs/diseno/08-marco-analitico.md §5).

Para cada serie: ¿su último cambio en 12 meses es grande comparado con los que suele tener?

Contar cuántos cambios del pasado fueron tan grandes no basta. Los cambios a 12 meses de meses vecinos
se parecen, así que un récord dice menos de lo que aparenta, y esa cuenta da más falsas alarmas de las que
promete (analyses/2026-12-31_cambios_inusuales.py). El procedimiento es:

1. Distancia: cuántas desviaciones habituales separan al último cambio de la mediana. Mediana y desviación
   habitual (promedio de las distancias a la mediana) salen de la historia anterior a los 12 meses evaluados,
   para que una sacudida nueva no agrande su propia vara de medir.
2. Se simulan muchas historias con la misma persistencia y las mismas sacudidas que la serie, y se cuenta en
   cuántas esa distancia es igual o mayor.
3. Se corrige por mirar muchas series a la vez (Benjamini–Hochberg).
"""

from __future__ import annotations

import zlib
from collections.abc import Callable, Sequence

import numpy as np
import polars as pl

from observatorio.transform.registry import transform

RESERVA = 12           # últimos cambios que no entran en la referencia: son los que se evalúan
MINIMO = 60 + RESERVA  # cambios mensuales seguidos: 60 de referencia, como en los percentiles
ORDEN = 2              # rezagos del modelo autorregresivo
SIMULACIONES = 10_000
TASA_FALSAS = 0.10     # Benjamini–Hochberg: proporción esperada de falsas alarmas entre lo señalado
RAIZ_MAXIMA = 0.995    # una serie sin retorno a lo habitual no tiene «cambio típico»
CALENTAMIENTO = 100


def _mes_anterior(periodo: str, meses: int = 1) -> str:
    total = int(periodo[:4]) * 12 + int(periodo[5:7]) - 1 - meses
    return f"{total // 12}-{total % 12 + 1:02d}"


def cambios_12m(valores: pl.DataFrame, relativo: bool, desde: str, ruptura: str | None = None
                ) -> dict[str, float]:
    """Cambios frente al mismo mes del año anterior, en la racha de meses seguidos que llega al último dato.

    Con una ruptura metodológica solo se usan cambios entre dos datos posteriores a ella.
    """
    datos = dict(valores.select("period", "value").iter_rows())
    inicio = max(desde, ruptura or desde)
    racha: dict[str, float] = {}
    mes = max(datos)
    while "Q" not in mes and mes in datos:
        previo = _mes_anterior(mes, 12)
        if previo < inicio or previo not in datos:
            break
        racha[mes] = (datos[mes] / datos[previo] - 1) * 100 if relativo else datos[mes] - datos[previo]
        mes = _mes_anterior(mes)
    return dict(reversed(racha.items()))


def _ajustar(x: np.ndarray, orden: int) -> tuple[np.ndarray, np.ndarray]:
    """Coeficientes autorregresivos y sacudidas (residuos centrados) de una serie."""
    y = x - x.mean()
    rezagos = np.column_stack([y[orden - k - 1:len(y) - k - 1] for k in range(orden)])
    coef, *_ = np.linalg.lstsq(rezagos, y[orden:], rcond=None)
    residuos = y[orden:] - rezagos @ coef
    companera = np.vstack([coef, np.eye(orden)[:-1]])
    raiz = np.abs(np.linalg.eigvals(companera)).max()
    if raiz > RAIZ_MAXIMA:
        coef = coef * (RAIZ_MAXIMA / raiz) ** np.arange(1, orden + 1)
    n = len(residuos)
    return coef, (residuos - residuos.mean()) * np.sqrt(n / (n - orden - 1))


def distancia(x: np.ndarray) -> np.ndarray:
    """Desviaciones habituales entre el último cambio y la mediana de la referencia."""
    referencia = x[..., :-RESERVA]
    mediana = np.median(referencia, axis=-1)
    habitual = np.abs(referencia - mediana[..., None]).mean(axis=-1)
    return np.abs(x[..., -1] - mediana) / habitual


def probabilidad(cambios: Sequence[float], semilla: int, simulaciones: int = SIMULACIONES,
                 orden: int = ORDEN, medida: Callable[[np.ndarray], np.ndarray] = distancia) -> float:
    """Proporción de historias simuladas cuyo último cambio se aleja de lo habitual tanto o más."""
    x = np.asarray(cambios, dtype=float)
    if np.ptp(x[:-RESERVA]) == 0:  # sin variación previa no hay con qué comparar
        return 1.0
    coef, sacudidas = _ajustar(x, orden)
    azar = np.random.default_rng(semilla)
    total = len(x) + CALENTAMIENTO
    choques = azar.choice(sacudidas, size=(total, simulaciones))
    sim = np.zeros((total + orden, simulaciones))
    for t in range(orden, total + orden):
        sim[t] = coef @ sim[t - orden:t][::-1] + choques[t - orden]
    return float((1 + (medida(sim[-len(x):].T) >= medida(x)).sum()) / (simulaciones + 1))


def benjamini_hochberg(probabilidades: Sequence[float], tasa: float = TASA_FALSAS) -> list[bool]:
    """Cuáles destacan si se acepta que, en promedio, hasta `tasa` de lo señalado sea falsa alarma."""
    p = np.asarray(probabilidades, dtype=float)
    orden = np.argsort(p, kind="stable")
    pasan = np.flatnonzero(p[orden] <= tasa * np.arange(1, len(p) + 1) / len(p))
    destaca = np.zeros(len(p), dtype=bool)
    if len(pasan):
        destaca[orden[:pasan[-1] + 1]] = True
    return destaca.tolist()


@transform("cambio_inusual", 1)
def cambio_inusual(cambios: dict[str, float], serie: str, simulaciones: int = SIMULACIONES) -> dict | None:
    """Último cambio de una serie frente a su historia, o None si la historia es corta.

    La semilla depende solo de `serie`: los mismos datos dan siempre el mismo resultado.
    """
    if len(cambios) < MINIMO:
        return None
    x = np.array(list(cambios.values()))
    referencia = x[:-RESERVA]
    bajo, habitual, alto = (float(v) for v in np.percentile(referencia, [5, 50, 95]))
    return {"cambio": float(x[-1]), "habitual": habitual, "bajo": bajo, "alto": alto,
            "desviacion": float(np.abs(referencia - habitual).mean()), "n": len(referencia),
            "desde": next(iter(cambios)), "periodo": next(reversed(cambios)),
            "hasta": list(cambios)[-RESERVA - 1],
            "p": probabilidad(x, zlib.crc32(serie.encode()), simulaciones)}
