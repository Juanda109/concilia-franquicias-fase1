from carta_muestras_reg_fix01 import ruta_operativa
import os
from pathlib import Path
from datetime import date
from unittest.mock import Mock
import pytest
from app.services.fase2 import carta_persistencia_v4 as v4
from app.parsers import carta_monetaria as parser

@pytest.fixture(scope='module')
def muestra():
    return parser.extraer(Path(ruta_operativa()))

def test_snapshot_nuevo_y_reintento(monkeypatch,muestra):
    monkeypatch.setattr(parser,'extraer',lambda _: muestra)
    contenido,huella=v4.preparar(muestra)
    fecha=date(2026,11,23); sha=muestra['sha256']; corr='qa'
    for previo in (None,(7,fecha,sha,huella,contenido,corr)):
        cur=Mock(); cur.fetchone.side_effect=[('concilia_test',),('muestra.xlsx',sha,fecha,corr),previo]
        r=v4.persistir_en_transaccion(cur,1,7)
        assert r['registros']==len(muestra['registros']) and r['certificado'] is False
        assert r['idempotente']==bool(previo)
        assert sum('INSERT INTO' in str(c.args[0]) for c in cur.execute.call_args_list)==(0 if previo else 1)

def test_checksum(monkeypatch,muestra):
    monkeypatch.setattr(parser,'extraer',lambda _: muestra)
    cur=Mock(); cur.fetchone.side_effect=[('concilia_test',),('muestra.xlsx','0'*64,date(2026,11,23),'qa')]
    with pytest.raises(ValueError,match='Checksum'): v4.persistir_en_transaccion(cur,1,7)
    assert cur.execute.call_count==2

def test_base_no_autorizada():
    cur=Mock(); cur.fetchone.return_value=('produccion',)
    with pytest.raises(ValueError,match='Solo QA'): v4.persistir_en_transaccion(cur,1,7)
    assert cur.execute.call_count==1
