"""F3-INC006: diagnostico completo de jornada, solo lectura."""

from collections import Counter
from hashlib import sha256
from pathlib import Path
import json

from recon360.reconciliation_service import ReconciliationService
from recon360.reconciliation_report import build_report


JORNADA = 6961
PAGE_SIZE = 100

ARCHIVOS = (
    ("HA22", 6174),
    ("HA26", 6175),
    ("HA32", 6176),
    ("CAET", 6170),
    ("CANT", 6183),
    ("DEPO", 6173),
    ("CARTA_COMPENSACION", 6172),
    ("PMD", 6177),
    ("VSS", 6180),
    ("VISA_SS_INTERNATIONAL", 6178),
)


def main():
    servicio = ReconciliationService()
    movimientos = []
    resumen = []
    identidades = set()

    for tipo, archivo in ARCHIVOS:
        offset = 0
        cantidad = 0
        versiones = set()

        while True:
            pagina = servicio.diagnose_file(
                journey_id=JORNADA,
                source_type=tipo,
                file_id=archivo,
                limit=PAGE_SIZE,
                offset=offset,
            )

            if len(pagina) > PAGE_SIZE:
                raise AssertionError("Pagina excede limite")

            if not pagina:
                break

            for registro in pagina:
                if registro.journey_id != JORNADA:
                    raise AssertionError("Jornada inconsistente")

                if registro.source_type != tipo:
                    raise AssertionError("Fuente inconsistente")

                if registro.file_id != archivo:
                    raise AssertionError("Archivo inconsistente")

                if registro.file_version <= 0:
                    raise AssertionError("Version invalida")

                if registro.source_line <= 0:
                    raise AssertionError("Linea invalida")

                if registro.certified:
                    raise AssertionError("Certificacion no permitida")

                if tipo == "CARTA_COMPENSACION":
                    detalle = registro.fields.get(
                        "id_carta_detalle"
                    )

                    if type(detalle) is not int or detalle <= 0:
                        raise AssertionError(
                            "ID fisico Carta invalido"
                        )

                    clave_detalle = ("DETALLE", detalle)
                else:
                    clave_detalle = (
                        "LINEA", registro.source_line
                    )

                identidad = (
                    registro.journey_id,
                    registro.source_type,
                    registro.file_id,
                    registro.file_version,
                    clave_detalle,
                )

                if identidad in identidades:
                    raise AssertionError(
                        f"Registro duplicado: {identidad}"
                    )

                identidades.add(identidad)
                versiones.add(registro.file_version)

            movimientos.extend(pagina)
            cantidad += len(pagina)
            offset += len(pagina)

            if len(pagina) < PAGE_SIZE:
                break

        if len(versiones) > 1:
            raise AssertionError(
                f"Multiples versiones vigentes: {tipo}"
            )

        resumen.append({
            "source_type": tipo,
            "file_id": archivo,
            "file_version": next(iter(versiones), None),
            "records": cantidad,
        })

        print(
            f"{tipo}: archivo={archivo}, "
            f"registros={cantidad}, "
            f"versiones={sorted(versiones)}"
        )

    informe = build_report(movimientos)

    if informe["certified"]:
        raise AssertionError("Informe certificado inesperado")

    if informe["total_records"] != len(identidades):
        raise AssertionError("Conteo inconsistente")

    estados = Counter(
        registro.status for registro in movimientos
    )

    if set(estados) != {"SIN_EVALUAR"}:
        raise AssertionError(
            f"Estados inesperados: {dict(estados)}"
        )

    documento = {
        "increment": "F3-INC006",
        "journey_id": JORNADA,
        "diagnostic_only": True,
        "certified": False,
        "sources": resumen,
        "status_counts": dict(sorted(estados.items())),
        "report": informe,
    }

    contenido = json.dumps(
        documento,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    ).encode("utf-8")

    digest = sha256(contenido).hexdigest()

    destino = Path("artifacts/recon360/inc006")
    destino.mkdir(parents=True, exist_ok=True)

    archivo = destino / f"jornada_{JORNADA}_diagnostico.json"
    temporal = destino / f"jornada_{JORNADA}_diagnostico.json.tmp"

    temporal.write_bytes(contenido)
    temporal.replace(archivo)

    print("\n=== RESULTADO F3-INC006 ===")
    print("Jornada:", JORNADA)
    print("Fuentes:", len(resumen))
    print("Registros:", informe["total_records"])
    print("Estados:", dict(estados))
    print("Certificado:", informe["certified"])
    print("SHA256:", digest)
    print("Evidencia:", archivo)
    print("SIN ESCRITURAS EN POSTGRESQL")


if __name__ == "__main__":
    main()
