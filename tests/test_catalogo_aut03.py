import pytest
from app.services.fase2 import catalogo_redeban_versionado as c
from app.services.fase2 import plantilla_reglas_redeban as legacy
from test_f2_catalogo_redeban_versionado import registro, J, F

@pytest.fixture(autouse=True)
def clean(monkeypatch):
    for k in ('INC64_REGISTRO_CATALOGOS','INC64_PLANTILLA_REGLAS','INC64_PLANTILLA_REGLAS_SHA256'):
        monkeypatch.delenv(k, raising=False)
    def forbidden(*a, **kw):
        pytest.fail('Lectura de plantilla prohibida')
    monkeypatch.setattr(legacy,'resolver_plantilla_reglas',forbidden)

def test_integrado():
    assert c.resolver_catalogo(J,F,local_integrado=True)==c.leer_catalogo_json(c.CATALOGO.resolve())
    assert c.resolver_catalogo(J,F) is None

def test_global_excel(monkeypatch,tmp_path):
    monkeypatch.setenv('INC64_PLANTILLA_REGLAS',str(tmp_path/'no.xlsx'))
    with pytest.raises(ValueError,match='Excel'): c.resolver_catalogo(J,F)

def test_vinculo_excel(monkeypatch,tmp_path):
    p=registro(tmp_path,tmp_path/'no.xlsx',huella='a'*64)
    monkeypatch.setenv('INC64_REGISTRO_CATALOGOS',str(p))
    with pytest.raises(ValueError,match='Excel'): c.resolver_catalogo(J,F)

def test_hash_global(monkeypatch):
    monkeypatch.setenv('INC64_PLANTILLA_REGLAS',str(c.CATALOGO.resolve()))
    monkeypatch.setenv('INC64_PLANTILLA_REGLAS_SHA256','a'*64)
    with pytest.raises(ValueError,match='SHA256'): c.resolver_catalogo(J,F)
