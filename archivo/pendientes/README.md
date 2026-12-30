# Versiones crudas en tránsito

Versiones descargadas en una sesión de trabajo que aún deben pasar al release `raw-archive`. Existe porque
desde esas sesiones no se pueden adjuntar archivos binarios a un release.

- Nombre: `{fuente}__{dataset}__{vintage}.tar.gz`, el mismo que en el release.
- Si la versión pesa más de unos megabytes, se deja solo su manifiesto, como
  `{fuente}__{dataset}__{vintage}.manifest.json`: el flujo descarga cada archivo de su dirección original y
  comprueba que su SHA-256 sea el registrado. Solo sirve para direcciones públicas y sin credenciales.
- El flujo «Archivar versiones en tránsito» las sube al release cuando se integran aquí.
- `scripts/raw_archive.sh restore` también lee esta carpeta.
- Una vez archivadas en el release, los `.tar.gz` y manifiestos se borran de aquí.
- Antes de agregar una: comprobar que no contiene ningún token y que la licencia permite redistribuirla.
