import hashlib
import pytest
from app.services.fase2.almacenamiento_monetario_fix03 import raiz_autorizada, leer_carta_original

def test_local_upload(tmp_path, monkeypatch):
    monkeypatch.delenv('CONCILIA_ARCHIVOS_ROOT', raising=False)
    monkeypatch.setenv('APP_ENV','local')
    monkeypatch.setenv('UPLOAD_DIR',str(tmp_path))
    assert raiz_autorizada()==str(tmp_path.resolve())
    f=tmp_path/'carta.bin'; f.write_bytes(b'abc')
    meta=dict(ruta_archivo=str(f),checksum_sha256=hashlib.sha256(b'abc').hexdigest())
    assert leer_carta_original(meta)==b'abc'
    meta['checksum_sha256']='0'*64
    with pytest.raises(ValueError): leer_carta_original(meta)

def test_explicit_root_and_escape(tmp_path,monkeypatch):
    root=tmp_path/'root';root.mkdir(); f=tmp_path/'outside';f.write_bytes(b'abc')
    monkeypatch.setenv('CONCILIA_ARCHIVOS_ROOT',str(root))
    monkeypatch.setenv('UPLOAD_DIR',str(tmp_path))
    with pytest.raises(PermissionError): leer_carta_original(dict(ruta_archivo=str(f),checksum_sha256=hashlib.sha256(b'abc').hexdigest()))

def test_no_fallback_production(tmp_path,monkeypatch):
    monkeypatch.delenv('CONCILIA_ARCHIVOS_ROOT',raising=False)
    monkeypatch.setenv('APP_ENV','production');monkeypatch.setenv('UPLOAD_DIR',str(tmp_path))
    assert raiz_autorizada() is None
