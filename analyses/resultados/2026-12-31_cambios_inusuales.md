# Lista de cambios inusuales: calibración y retrospectiva

Generado por `analyses/2026-12-31_cambios_inusuales.py` con los vintages
`banxico_comercio@2026-12-30T031000Z`, `banxico_fiscal@2026-12-30T020804Z`, `banxico_remesas@2026-12-30T013126Z`, `banxico_sie@2026-12-30T010323Z`, `inegi_bie_coyuntura@2026-12-30T005953Z`, `inegi_enco@2026-12-30T194511Z`, `inegi_pib@2026-12-30T020805Z`, `sesnsp_victimas@2026-12-30T010954Z`, `shcp_deuda@2026-12-30T023803Z`.

## 1. ¿Cuántas falsas alarmas da?

[ANÁLISIS] 400 grupos de 19 series simuladas de 250 meses donde no pasa nada especial.
La tabla dice en qué proporción de los grupos la regla señala al menos una serie. Lo prometido es
10 % o menos; la simulación tiene un margen de unos 3 puntos.

| Versión | Serie que cada mes sube o baja al azar | Serie que vuelve despacio a lo habitual (0.97 al mes) | Caída del IGAE, abr 2020 |
|---|---|---|---|
| Ingenua: contar récords del pasado | 14 % | 26 % | — |
| Usada: distancia entre el promedio de las distancias habituales | 10 % | 9 % | 0.0005 |
| Descartada: distancia en las unidades de la serie | 8 % | 4 % | 0.1038 |
| Descartada: distancia entre la mediana de las distancias habituales | 8 % | 11 % | 0.0005 |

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

[ANÁLISIS] Aplicada mes a mes de ene 2015 a dic 2026, con los datos hasta cada mes, la regla señala
algo en 29 de 144 meses. Usa las cifras de hoy, ya revisadas, no las que se
conocían entonces.

| Indicador | Meses señalados |
|---|---|
| Inflación anual (%) | jun 2017 a ago 2017 |
| Confianza del consumidor | feb 2019 a mar 2019 |
| Confianza del consumidor | abr 2020 a jun 2020 |
| Actividad económica, IGAE | abr 2020 a jun 2020 |
| Tasa de desocupación (%) | jun 2020 |
| Balanza comercial (% del PIB) | sep 2020 a feb 2021 |
| Balanza comercial (% del PIB) | abr 2021 a may 2021 |
| Actividad económica, IGAE | abr 2021 a may 2021 |
| Inflación anual (%) | abr 2021 |
| Balanza comercial (% del PIB) | oct 2021 a ago 2022 |
| Costo de la deuda (% de ingresos) | nov 2021 |
| Inflación anual (%) | nov 2021 a dic 2021 |
| Importaciones | feb 2022 |
| Balanza petrolera (% del PIB) | mar 2024 |
| Balanza petrolera (% del PIB) | may 2024 |
