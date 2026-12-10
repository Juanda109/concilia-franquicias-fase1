"""Cliente de MinIO sin servidor: se reemplaza el cliente por un doble."""
from app.clients import minio_client
from app.core.config import settings


class ClienteFalso:
    def __init__(self):
        self.eliminados = []

    def remove_object(self, bucket, key):
        self.eliminados.append((bucket, key))


def test_eliminar_borra_el_objeto_del_bucket(monkeypatch):
    falso = ClienteFalso()
    monkeypatch.setattr(minio_client, "_client", falso)
    minio_client.eliminar("2026-11-30/PMPD1322/1_archivo.TXT")
    assert falso.eliminados == [(settings.minio_bucket, "2026-11-30/PMPD1322/1_archivo.TXT")]
