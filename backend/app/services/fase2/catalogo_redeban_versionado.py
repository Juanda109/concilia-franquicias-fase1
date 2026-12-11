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


def resolver_catalogo(id_jornada, fecha_contable):
    """Respeta la prioridad del vinculo explicito y la alternativa global.

    INC64_PLANTILLA_REGLAS admite ahora un JSON autorizado. El modo Excel
    previo se conserva exclusivamente por compatibilidad y auditoria.
    Con un JSON global, un vinculo Excel no puede reactivar lectura Excel.
    """
    import os
    from app.services.fase2.vinculo_catalogo_inc64 import resolver_vinculo

    registro = os.getenv("INC64_REGISTRO_CATALOGOS")
    global_ = os.getenv("INC64_PLANTILLA_REGLAS")
    modo_json = bool(global_ and Path(global_).suffix.lower() == ".json")
    archivo = None
    if registro:
        archivo = (resolver_vinculo(id_jornada, fecha_contable, solo_json=True)
                   if modo_json else resolver_vinculo(id_jornada, fecha_contable))
    if archivo is None and modo_json:
        archivo = Path(global_)
    if archivo is None:
        from app.services.fase2.plantilla_reglas_redeban import resolver_plantilla_reglas
        archivo = resolver_plantilla_reglas(id_jornada, fecha_contable)
    if archivo is None:
        return None
    if Path(archivo).suffix.lower() == ".json":
        return leer_catalogo_json(archivo)
    if modo_json:
        raise ValueError("Vinculo Excel incompatible con modo JSON INC64")
    from app.services.fase2.catalogo_estructura_inc60 import leer_catalogo
    return leer_catalogo(archivo)
