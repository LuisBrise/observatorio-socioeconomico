# Revisión de versiones con advertencias · 2026-12-30

Entre octubre y diciembre de 2026 se acumularon versiones con advertencias que nadie revisó: el flujo semanal
las archivaba pero no avisaba, y las corridas con fuentes fallidas quedaban en verde (corregido; ver D-027).
Revisión: Claude (propuesta; confirmar). Las seis se fijaron.

## INEGI, defunciones por homicidio (`inegi_homicidios` 2026-11-16T194029Z)

- 2025 pasa de preliminar a definitivo: 27,989 → 29,488 (+5.4 %). Solo cambia 2025.
- La revisión es desigual entre entidades: Nuevo León 732 → 1,087 (+48 %), Yucatán 42 → 59, Campeche
  97 → 127, Veracruz 793 → 942. Las comparaciones entre entidades con cifras preliminares son frágiles.
- La brecha con el SESNSP en 2025 pasa de 15 % a 18.6 %, la mayor desde 2015 (DIS-003, abierta).

## SESNSP (`sesnsp_victimas` 2026-12-30T010954Z)

- Agrega octubre y noviembre de 2026.
- Homicidio doloso 2025: el Estado de México corrige 1,519 → 2,027 víctimas (+33 %), en dos pasos (1,762 en el
  corte de octubre y 2,027 en el de noviembre) y en todos los meses del año. Tlaxcala reclasifica unas pocas
  víctimas de 2018–2025 entre homicidio doloso de mujeres y feminicidio. En 2026 las correcciones son sobre
  todo de tentativas (hasta +12 % en enero).

### Efecto conjunto en la caída de 2025

| | 2024 | 2025 (octubre) | 2025 (diciembre) | Cambio 2024→2025 antes | ahora |
|---|---|---|---|---|---|
| INEGI, defunciones por homicidio | 33,550 | 27,989 (preliminar) | 29,488 (definitiva) | −16.6 % | −12.1 % |
| SESNSP, víctimas de homicidio doloso | 30,060 | 23,612 | 24,120 | −21.5 % | −19.8 % |

Las dos fuentes siguen mostrando una caída, pero menor que la que mostraban las primeras cifras, y difieren más
que antes en su tamaño.

## RNPDNO (`rnpdno` 2026-12-30T010951Z)

- Personas que siguen desaparecidas: 130,688 → 130,049 en diez semanas. El total de personas registradas con
  cualquier estatus sube de 412,782 a 417,958.
- Estado de México: los años 2018, 2019 y 2020 suben de 192, 83 y 401 a 942, 953 y 934, mientras sus
  registros sin año bajan de 3,058 a 500. Es asignación de año a registros existentes, no desapariciones
  nuevas: los valores anteriores de esos años estaban subestimados. Jalisco y Tamaulipas muestran lo mismo en
  menor escala.
- Las demás revisiones grandes son de 2026 (registros tardíos). El rezago de carga del Estado de México
  continúa (267 en 2026 frente a 1,463 en 2025): se mantiene la advertencia automática.

## CEPAL (`cepal_pobreza` 2026-12-30T010839Z)

- Datos nuevos de 2025 para 12 países, publicados con el Panorama Social 2026 (noviembre). México sin cambios
  (último dato: 2024).
- Revisiones en 6–7 países (Argentina, Brasil, Paraguay, Perú…): mediana de 0.5–0.7 % en pobreza y hasta
  2.5 % en pobreza extrema; las mayores (−13 % a +12 %) son de décimas de punto sobre niveles bajos.

## Banco Mundial WDI (`wb_wdi` 2026-12-21T190729Z)

- México: 2024 +0.1 % y 2025 +0.1 % en el PIB per cápita PPA. Las revisiones mayores (Guinea y República
  Centroafricana, +50 %) son las mismas que ya se vieron en el WEO de octubre.

## WID (`wid` 2026-12-07T225940Z)

- Cambió el nombre de las variables (`sptincj992` → `sptinc992j`), no el concepto.
- México: el 10 % superior cambia poco en 2002–2018 (menos de 1 %) y sube entre 1 y 2.3 % desde 2019 (60.2 % del ingreso en
  2022, antes 59.1 %); 2023 y 2024 dejan de ser imputados y se agrega 2025 (imputado).
- Ecuador es la mayor revisión (+12.5 puntos en 2016): WID sustituye la serie con el estudio de Nabernegg
  (2026), basado en microdatos fiscales. Argentina (+4.5 puntos en 2012) por datos de hogares revisados, y
  Costa Rica por la corrección de un error de código. Fuente: nota técnica WIL 2026/11.
- 15 países sin datos distributivos propios cambian en bloque porque se estiman con información regional.
- Atípicos nuevos: 10 (2 como valor real, 8 como dudosos).
