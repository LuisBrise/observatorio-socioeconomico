# Versiones crudas en tránsito

Versiones descargadas en una sesión de trabajo que aún deben pasar al release `raw-archive`. Existe porque
desde esas sesiones no se pueden adjuntar archivos binarios a un release.

- Nombre: `{fuente}__{dataset}__{vintage}.tar.gz`, el mismo que en el release.
- El flujo «Archivar versiones en tránsito» las sube al release cuando se integran aquí.
- `scripts/raw_archive.sh restore` también lee esta carpeta.
- Una vez archivadas en el release, los `.tar.gz` se borran de aquí.
- Antes de agregar una: comprobar que no contiene ningún token y que la licencia permite redistribuirla.
