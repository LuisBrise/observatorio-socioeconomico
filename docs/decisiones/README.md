# Registro de decisiones

Las decisiones de arquitectura se documentan aquí como registros breves (formato ADR).
Estado: **Propuesta** → **Aceptada** / **Rechazada** / **Sustituida por D-xxx**.

| ID | Decisión | Estado | Referencia |
|---|---|---|---|
| D-001 | Toda afirmación publicada lleva su nivel epistémico (DATO / ANÁLISIS / INTERPRETACIÓN; las opiniones solo se publican atribuidas a un actor). | Aceptada (2026-10-03) | [Principios editoriales](../principios-editoriales.md) |
| D-002 | Modelo de catálogo concepto → indicador → serie, con facetas. | Aceptada (2026-10-03) | [03 · Taxonomía](../diseno/03-taxonomia.md) |
| D-003 | Python + Polars + DuckDB + Parquet como base de datos y procesamiento; R como complemento opcional. | Aceptada (2026-10-03) | [04 · Stack](../diseno/04-stack.md) |
| D-004 | Quarto como capa de publicación; Observable Plot/D3 en módulos JS portables. | Aceptada (2026-10-03) | [04 · Stack](../diseno/04-stack.md) |
| D-005 | Datos crudos inmutables por *vintage*, archivados como assets inmutables de un release de GitHub (ver D-011); `vintages.lock.yaml` en git. | Aceptada (2026-10-03) | [06 · Pipeline](../diseno/06-pipeline-y-validacion.md) |
| D-006 | No construir un índice compuesto de "cómo va México"; panel multidimensional. | Aceptada (2026-10-03) | [09 · Dashboards](../diseno/09-dashboards-iniciales.md) |
| D-007 | Agregados regionales como distribución + cobertura explícita; grupos de comparación definidos por regla y versionados. | Aceptada (2026-10-03) | [08 · Marco analítico](../diseno/08-marco-analitico.md) |
| D-008 | Orquestación ligera (CLI + `make` + GitHub Actions), con ruta de migración a Dagster. | Aceptada (2026-10-03) | [04 · Stack](../diseno/04-stack.md) |
| D-009 | Vocabulario de prospectiva: proyección / pronóstico / escenario / riesgo, con codificación visual distinta. | Aceptada (2026-10-03) | [Principios editoriales](../principios-editoriales.md) |
| D-010 | Linaje a nivel de indicador con registro propio (no dbt). | Aceptada (2026-10-03) | [04 · Stack](../diseno/04-stack.md) |
| D-011 | **Costo cero y sin ingresos.** Sin servicios de pago ni dominio propio; sitio en GitHub Pages; archivo crudo en un release de GitHub; instantáneas citables opcionales en Zenodo. El proyecto no se monetiza, como salvaguarda de imparcialidad. | Aceptada (2026-10-03) | [04 · Stack](../diseno/04-stack.md) |
| D-012 | Grupo `G.CONTRASTE` (China, Vietnam, Polonia, Chequia, Grecia, Portugal, Rusia, Suecia, Finlandia): países distintos de México, fuera del foco habitual; uso ocasional, nunca como pares. | Aceptada (2026-10-03) | [08 · Marco analítico](../diseno/08-marco-analitico.md) |
| D-013 | `Makefile` en lugar de `just` (viene instalado en Ubuntu). | Aceptada (2026-10-03) | [Makefile](../../Makefile) |
| D-014 | Referentes editoriales y visuales de distintas posturas políticas + prueba de simetría antes de publicar. | Aceptada (2026-10-03) | [Principios editoriales](../principios-editoriales.md) |
| D-016 | Verificación entre fuentes **independientes**: cada serie declara su `origen`; las discrepancias por encima de la tolerancia bloquean la validación cruzada hasta documentarse (`catalog/discrepancies/`). Mismo origen no cuenta como verificación. | Aceptada (2026-10-03) | [05 · Fuentes §6](../diseno/05-fuentes.md) |
| D-017 | Revisión de atípicos con cuatro resoluciones: `valor_real`, `dudoso`, `ruptura_metodologica`, `error_fuente`. Un `valor_real` (suceso documentado) se hereda entre series del mismo indicador; `dudoso` y `ruptura` no, y se advierten en las gráficas. Los pronósticos no se revisan como atípicos. | Aceptada (2026-10-03) | [06 · Pipeline §7](../diseno/06-pipeline-y-validacion.md) |
| D-018 | Proyecciones probabilísticas como series con `variante` (mediana, límites 80 % y 95 %): los límites no se validan como datos (sus colas extremas se informan) ni se comparan como fuentes alternativas. Empalme estimación→proyección en el último año estimado por la fuente (WPP 2024: 2023), no en el último año publicado por quien la redistribuye. Precisión limitada (valores truncados) se reporta como tramo, no como punto. | Aceptada (2026-10-03) | [Pipeline](../../src/observatorio/viz_data/d1.py) |
| D-019 | Pobreza y desigualdad por encuestas: las series separan qué se mide (línea o Gini), **ingreso vs consumo** y **cobertura nacional vs urbana**, porque no son comparables entre sí. Los cambios de periodo comparable de la fuente se marcan como ruptura (B): las líneas se cortan y las comparaciones que los cruzan se señalan. Los atípicos ignoran rupturas y bases menores a un piso por indicador. | Aceptada (2026-10-05) | [Parser PIP](../../src/observatorio/staging/wb_pip.py) |
| D-020 | Definiciones de pobreza en paralelo: la medición oficial de México (multidimensional y por ingresos) y las líneas internacionales se muestran como medidas **distintas**, en paneles con la misma escala y en el periodo común, sin elegir ni promediar. Los intervalos de confianza oficiales se guardan como series con variante (inferior/superior 95 %). | Aceptada (2026-10-06) | [D1](../../src/observatorio/viz_data/d1.py) |
| D-021 | Fuentes de distinto concepto que iluminan el mismo fenómeno (encuestas vs cuentas distributivas de WID) se muestran **juntas pero como indicadores distintos**, nunca como verificación una de otra; la brecha se interpreta como subcaptación + diferencia de concepto. Valores imputados por la fuente (WID `data_quality` ≤ 1) se marcan `I`, se dibujan punteados y no entran al control de atípicos. Descargas masivas muy grandes se leen parcialmente (HTTP Range) guardando los miembros originales. | Aceptada (2026-10-06) | [Conector WID](../../src/observatorio/ingestion/connectors/wid.py) |
| D-022 | Rupturas documentadas por el observatorio: cuando una fuente no anota un cambio de comparabilidad conocido (p. ej., CEPAL en México 2014→2016), el catálogo registra la ruptura con `geo` y `evidencia`, y la armonización la aplica (B) con un aviso en la validación. | Aceptada (2026-10-06) | [Armonización](../../src/observatorio/harmonize/core.py) |
| D-023 | Independencia verificada con datos, no supuesta: antes de tratar dos series como fuentes distintas se comprueba si una reproduce a la otra (UNODC para México = defunciones de INEGI ÷ población de la ONU, idénticas en 2010–2023). Si coinciden, se empalman como **una sola medición** (la gráfica falla si dejan de coincidir) y se busca la verificación en una fuente de otro tipo (SESNSP). Las cifras preliminares se marcan `P` y se dibujan con punto hueco y tramo punteado. | Aceptada (2026-10-06) | [D4](../../src/observatorio/viz_data/d4.py) |
| D-024 | Registros vivos (RNPDNO) como **instantáneas**: cada descarga es un vintage con su fecha de consulta y se conservan todas, para poder estudiar cómo cambian las cifras de un mismo año. Se presentan por año de desaparición con el estatus actual (sigue desaparecida / localizada con o sin vida), nunca como "desapariciones por año"; el año en curso y el anterior se marcan preliminares; los registros sin año se informan aparte. | Aceptada (2026-10-06) | [D4](../../src/observatorio/viz_data/d4.py) |
| D-025 | Geografías subnacionales: entidades federativas con código ISO 3166-2 (`MX-AGU`…), tipo `entidad_federativa`; las fuentes mexicanas usan la clave INEGI de dos dígitos ("00" = nacional), traducida en `catalog/geographies/equivalencias.yaml`. Las asociaciones entre entidades se reportan con su intervalo y sin línea de ajuste; una correlación entre entidades no se interpreta como causalidad. | Aceptada (2026-10-06) | [Entidades](../../catalog/geographies/entidades_mx.csv) |
| D-031 | Déficit amplio (RFSP) y deuda amplia (SHRFSP) directo de los datos abiertos de Hacienda, junto al balance presupuestario, porque las medidas difieren y ninguna basta sola. La deuda se divide entre el PIB observado de cuatro trimestres (Hacienda usa el estimado del año). El servidor de Hacienda envía un certificado intermedio equivocado: se agregan los intermedios oficiales de Let's Encrypt y la verificación TLS se mantiene completa. | Aceptada (2026-12-30) | [conector](../../src/observatorio/ingestion/connectors/shcp.py), [dataset](../../catalog/datasets/shcp_deuda.yaml) |
| D-032 | Procedencia: si la fuente publica todas sus series en los mismos archivos, la gráfica lista todos los de esa versión y lo dice (antes la lista quedaba vacía). Las descargas se identifican con un *User-Agent* genérico, sin el nombre del proyecto ni de su autor. | Aceptada (2026-12-30) | [common.py](../../src/observatorio/viz_data/common.py), [http.py](../../src/observatorio/ingestion/http.py) |
| D-030 | Finanzas públicas en D2 con el balance presupuestario, los ingresos tributarios y el gasto neto como suma de 12 meses en % del PIB, y el costo financiero como % de los ingresos. Cifras de Hacienda vía Banxico, que publica acumulados desde enero: se convierten a flujos mensuales y se exige que ingresos − gasto = balance en todos los meses. El PIB es el promedio de los últimos cuatro trimestres terminados (no el estimado anual que usa Hacienda), por lo que los porcentajes pueden diferir unas décimas de los oficiales dentro del año. | Aceptada (2026-12-30) | [D2](../../src/observatorio/viz_data/d2.py), [dataset](../../catalog/datasets/banxico_fiscal.yaml) |
| D-029 | Remesas en D2 de dos formas: dólares corrientes y pesos constantes (FIX del mes, INPC), ambas como suma de 12 meses por su estacionalidad. Motivo: pueden moverse en sentido contrario (a octubre de 2026, +1.9 % en dólares y −11.3 % en poder de compra), y mostrar solo una daría una lectura parcial. La tarjeta incluye también el último mes, porque la suma de 12 meses tarda en reflejar un giro. | Aceptada (2026-12-30) | [D2](../../src/observatorio/viz_data/d2.py), [dataset](../../catalog/datasets/banxico_remesas.yaml) |
| D-027 | La actualización semanal continúa si una fuente falla, pero la corrida termina marcada como fallida y nombra las fuentes; las versiones pendientes de revisión aparecen como avisos. Motivo: entre octubre y diciembre de 2026 el flujo quedó en verde con el BIE, WID y SESNSP fallando, y seis revisiones quedaron sin atender. | Aceptada (2026-12-30) | [Flujo](../../.github/workflows/update-data.yml), [revisión](../../analyses/resultados/2026-12-30_revision_vintages.md) |
| D-028 | Series diarias de tasas de política: se usa el valor vigente al último día de cada mes; el mes en curso se marca preliminar (P) y su cambio al cerrar no cuenta como revisión. El tipo de cambio usa el promedio mensual que publica Banxico, no un cálculo propio. | Aceptada (2026-12-30) | [Parser](../../src/observatorio/staging/banxico_sie.py) |
| D-026 | D2 · Pulso: tarjetas de contexto histórico sin índice compuesto ni semáforo. Percentil del último dato en su propia historia (desde 2005 o el inicio de la serie), en color neutral; no se muestra para series con tendencia (índices de nivel) ni cuando hay una ruptura metodológica en la ventana. El cambio en 12 meses se compara con la mediana histórica de ese cambio. Los tokens de API nunca se guardan: el conector registra la URL con un marcador y el archivo crudo rechaza manifiestos que contengan un token. | Aceptada (2026-10-19) | [D2](../../src/observatorio/viz_data/d2.py) |
| D-015 | Foco visual (México) en violeta y comparador en ocre: colores no asociados a partidos mexicanos; paleta validada para daltonismo y contraste en modo claro y oscuro. | Aceptada (2026-10-03) | [Tokens](../../site/styles/tokens.css) |

## Plantilla

```markdown
# D-xxx · Título

- Estado: Propuesta | Aceptada | Rechazada | Sustituida por D-yyy
- Fecha: AAAA-MM-DD

## Contexto
¿Qué problema o tensión motiva la decisión?

## Decisión
¿Qué decidimos?

## Alternativas consideradas
¿Qué otras opciones evaluamos y por qué no las elegimos?

## Consecuencias
¿Qué se vuelve más fácil, qué se vuelve más difícil, qué tendremos que vigilar?
```
