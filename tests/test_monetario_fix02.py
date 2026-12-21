import hashlib
from pathlib import Path
import pytest
from app.services.fase2 import catalogo_redeban_versionado as c


def test_local_catalogo_sin_config(monkeypatch):
    for k in ('INC64_REGISTRO_CATALOGOS','INC64_PLANTILLA_REGLAS','INC64_PLANTILLA_REGLAS_SHA256'):
        monkeypatch.delenv(k, raising=False)
    assert c.resolver_catalogo(5160,'2026-11-30') is None
    r=c.resolver_catalogo(5160,'2026-11-30',local_integrado=True)
    assert r['cantidad_registros']==3244 and r['certificado'] is False


def test_catalogo_externo_no_normaliza(tmp_path):
    p=tmp_path/'externo.json'
    p.write_bytes(c.CATALOGO.read_bytes().replace(b'\r\n',b'\n').replace(b'\n',b'\r\n'))
    with pytest.raises(ValueError,match='Huella'):
        c.leer_catalogo_json(p)


def test_config_explicita_invalida_no_fallback(monkeypatch,tmp_path):
    monkeypatch.delenv('INC64_REGISTRO_CATALOGOS',raising=False)
    monkeypatch.setenv('INC64_PLANTILLA_REGLAS',str(tmp_path/'no.json'))
    with pytest.raises(ValueError,match='inexistente'):
        c.resolver_catalogo(5160,'2026-11-30',local_integrado=True)
