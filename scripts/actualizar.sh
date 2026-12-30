#!/usr/bin/env bash
# Descarga, valida y (si está limpio) fija un dataset en la actualización semanal.
#   scripts/actualizar.sh <dataset>
# Si falla, lo anota en fallos.txt y termina sin error, para que las demás fuentes continúen; el
# último paso del flujo revisa ese archivo y marca la corrida como fallida.
# Solo la salida normal va a run.log (que se publica en el PR); los errores quedan en el registro.
set -uo pipefail
dataset=${1:?uso: actualizar.sh <dataset>}
if ! uv run obs run "$dataset" | tee -a run.log; then
  echo "$dataset: FALLÓ (ver el registro del flujo)" | tee -a run.log
  echo "$dataset" >> fallos.txt
  echo "::error title=Fuente sin actualizar::$dataset falló; el sitio conserva la última versión fijada"
fi
