"""INC64: catalogo de reglas versionado, sin lectura Excel en modo JSON.
La version del contrato sigue siendo el SHA-256 del Excel fuente; el SHA-256
independiente del JSON protege la serializacion exacta de las reglas INC60.
"""
import hashlib
import json
from pathlib import Path

CATALOGO = Path(__file__).with_name("catalogo_redeban_inc64_v1.json")
VERSION_FUENTE = "808b6022b3f5e62b00b7db765a45e59e38973c68321821614c7ba0e2d71920a0"
SHA256_CATALOGO = "71f4dfb2448df3a126aa64684862fa326a463bed48a3bb1df948cd00ec27680b"
# Incorporar nuevas versiones solo tras extraccion y revision explicitas.
VERSIONES = {SHA256_CATALOGO: VERSION_FUENTE}


def leer_catalogo_json(ruta):
    archivo = Path(ruta)
    if not archivo.is_absolute() or archivo.suffix.lower() != ".json":
        raise ValueError("Ruta catalogo JSON INC64 invalida")
    if not archivo.is_file():
        raise ValueError("Catalogo JSON INC64 inexistente")
    datos = archivo.read_bytes()
    # Solo el catalogo distribuido admite la conversion Git CRLF.
    # La huella autorizada sigue siendo la del contenido LF exacto.
    if archivo.resolve() == CATALOGO.resolve():
        datos = datos.replace(b"\r\n", b"\n")
    huella = hashlib.sha256(datos).hexdigest()
    version = VERSIONES.get(huella)
    if version is None:
        raise ValueError("Huella catalogo JSON INC64 no autorizada")
    catalogo = json.loads(datos)
    if (not isinstance(catalogo, dict) or catalogo.get("version_catalogo") != version
            or catalogo.get("certificado") is not False
            or not isinstance(catalogo.get("registros"), list)
            or catalogo.get("cantidad_registros") != len(catalogo["registros"])):
        raise ValueError("Contrato catalogo JSON INC64 invalido")
    # Cada lectura entrega un objeto independiente. No normalizar codigos,
    # cuentas, literales, tipos ni formulas: son el contrato de INC60.
    return catalogo


def resolver_catalogo(id_jornada, fecha_contable, *, local_integrado=False):
    """Operacion exclusivamente JSON; configuraciones antiguas fallan explicitamente."""
    import os
    from app.services.fase2.vinculo_catalogo_inc64 import resolver_vinculo

    registro = os.getenv("INC64_REGISTRO_CATALOGOS")
    global_ = os.getenv("INC64_PLANTILLA_REGLAS")
    huella = os.getenv("INC64_PLANTILLA_REGLAS_SHA256")
    if global_ and Path(global_).suffix.lower() != ".json":
        raise ValueError("Configuracion Excel INC64 incompatible: migrar a JSON autorizado")
    if huella and not global_:
        raise ValueError("SHA256 INC64 sin ruta de catalogo")
    archivo = resolver_vinculo(id_jornada, fecha_contable, solo_json=True) if registro else None
    if archivo is not None:
        return leer_catalogo_json(archivo)
    if global_:
        archivo = Path(global_)
        catalogo = leer_catalogo_json(archivo)
        if huella and hashlib.sha256(archivo.read_bytes()).hexdigest() != huella.lower():
            raise ValueError("SHA256 de catalogo global INC64 no coincide")
        return catalogo
    if local_integrado and not registro:
        return leer_catalogo_json(CATALOGO.resolve())
    return None
