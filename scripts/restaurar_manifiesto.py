"""Reconstruye una versión cruda a partir de su manifiesto: descarga cada archivo de su dirección original y
comprueba su SHA-256. Solo usa la biblioteca estándar (se ejecuta en GitHub Actions sin instalar nada).

    python3 scripts/restaurar_manifiesto.py archivo/pendientes/x.manifest.json data/raw
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
import urllib.request
from pathlib import Path


def restaurar(manifiesto: Path, raw: Path) -> Path:
    texto = manifiesto.read_text(encoding="utf-8")
    m = json.loads(texto)
    destino = raw / m["source_id"] / m["dataset_id"] / m["vintage"]
    if destino.exists():
        return destino
    tmp = destino.with_name(destino.name + ".partial")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    for f in m["files"]:
        if not f["url"].startswith("https://") or Path(f["name"]).name != f["name"]:
            raise ValueError(f"{f['name']}: dirección o nombre no admitidos")
        pedido = urllib.request.Request(f["url"], headers={"User-Agent": "cliente-datos-abiertos"})
        with urllib.request.urlopen(pedido, timeout=300) as r:
            contenido = r.read()
        if (sha := hashlib.sha256(contenido).hexdigest()) != f["sha256"]:
            raise ValueError(f"{f['name']}: SHA-256 {sha}, se esperaba {f['sha256']} (la fuente cambió)")
        (tmp / f["name"]).write_bytes(contenido)
    (tmp / "_manifest.json").write_text(texto, encoding="utf-8")
    tmp.rename(destino)
    return destino


if __name__ == "__main__":
    print("restaurado:", restaurar(Path(sys.argv[1]), Path(sys.argv[2])))
