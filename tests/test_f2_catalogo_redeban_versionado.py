"""Catalogo INC64 literal y aceptacion real sin lectura Excel de reglas."""
import hashlib
import json
import os
from collections import Counter
from datetime import date
from io import BytesIO
from pathlib import Path

import pytest
from app.services.fase2.catalogo_redeban_versionado import (
    CATALOGO, SHA256_CATALOGO, VERSION_FUENTE, leer_catalogo_json, resolver_catalogo,
)
from app.services.fase2.vinculo_catalogo_inc64 import resolver_vinculo

J=5160
F=date(2026,11,30)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def referencia_excel():
    p=os.getenv('INC64_PLANTILLA_REGLAS')
    if not p or not Path(p).is_file():
        pytest.fail('Referencia Excel QA no disponible')
    p=Path(p).resolve()
    assert sha(p.read_bytes())==VERSION_FUENTE
    return p


def registro(tmp_path,archivo,*,fecha=F,huella=None,jornada=J):
    p=tmp_path/'registro.json'
    p.write_text(json.dumps({'jornadas':{str(jornada):{
        'fecha_contable':fecha.isoformat(),'archivo':str(archivo),
        'sha256':huella if huella is not None else sha(archivo.read_bytes()),
    }}}),encoding='utf-8')
    return p


def test_catalogo_contrato_literal():
    c=leer_catalogo_json(CATALOGO.resolve());r=c['registros']
    assert sha(CATALOGO.read_bytes())==SHA256_CATALOGO
    assert c['version_catalogo']==VERSION_FUENTE and c['certificado'] is False
    assert c['cantidad_registros']==len(r)==3244
    assert c['codigos_distintos']==1300 and c['codigos_repetidos']==1048
    assert Counter(x['categoria'] for x in r)=={'A':1243,'B':1035,'C':966}
    assert len({x['fila_excel'] for x in r})==3244
    assert set(range(4,3252))-{x['fila_excel'] for x in r}=={1618,1619,2665,2666}
    assert all(x['version_catalogo']==VERSION_FUENTE for x in r)
    assert [x['fila_excel'] for x in r if x['fila_excel']>3245]==list(range(3246,3252))
    assert sum(isinstance(x[k],str) and x[k].startswith('=') for x in r for k in x if k.endswith('_formula'))==19371


def test_catalogo_paridad_completa_excel():
    from app.services.fase2.catalogo_estructura_inc60 import leer_catalogo
    c=leer_catalogo_json(CATALOGO.resolve())
    original=leer_catalogo(referencia_excel())
    # La copia local puede estar renombrada; el JSON conserva el nombre fuente Drive.
    original['archivo_origen']=c['archivo_origen']
    assert c==original
    for a,b in zip(c['registros'],original['registros'],strict=True):
        assert all(type(a[k]) is type(b[k]) for k in a)


def test_catalogo_lecturas_independientes():
    c=leer_catalogo_json(CATALOGO.resolve());c['registros'][0]['debito_formula']='alterada'
    assert leer_catalogo_json(CATALOGO.resolve())['registros'][0]['debito_formula']!='alterada'


@pytest.mark.parametrize('cambio',['formula','version','certificado','nulo','orden','espacio','truncado','recuento'])
def test_catalogo_rechaza_alteraciones(tmp_path,cambio):
    b=CATALOGO.read_bytes();c=json.loads(b)
    if cambio=='formula':c['registros'][0]['debito_formula']='=0'
    elif cambio=='version':c['version_catalogo']='a'*64
    elif cambio=='certificado':c['certificado']=True
    elif cambio=='nulo':c['registros'][0]['cuenta_contable']=None
    elif cambio=='orden':c['registros'].reverse()
    elif cambio=='recuento':c['cantidad_registros']-=1
    p=tmp_path/'catalogo.json'
    p.write_bytes(b+b' ' if cambio=='espacio' else b[:100] if cambio=='truncado' else json.dumps(c).encode())
    with pytest.raises(ValueError,match='Huella'):leer_catalogo_json(p)


@pytest.mark.parametrize('ruta',[Path('catalogo.json'),Path('catalogo.xlsx')])
def test_catalogo_rechaza_ruta_relativa(ruta):
    with pytest.raises(ValueError,match='Ruta'):leer_catalogo_json(ruta)


def test_catalogo_rechaza_inexistente(tmp_path):
    with pytest.raises(ValueError,match='inexistente'):leer_catalogo_json(tmp_path/'catalogo.json')


def test_catalogo_global_json(monkeypatch):
    monkeypatch.delenv('INC64_REGISTRO_CATALOGOS',raising=False)
    monkeypatch.setenv('INC64_PLANTILLA_REGLAS',str(CATALOGO.resolve()))
    assert resolver_catalogo(J,F)==leer_catalogo_json(CATALOGO.resolve())


def test_catalogo_vinculo_explicito(monkeypatch,tmp_path):
    p=registro(tmp_path,CATALOGO.resolve())
    monkeypatch.delenv('INC64_PLANTILLA_REGLAS',raising=False)
    monkeypatch.setenv('INC64_REGISTRO_CATALOGOS',str(p))
    assert resolver_vinculo(J,F)==CATALOGO.resolve()
    assert resolver_catalogo(J,F)==leer_catalogo_json(CATALOGO.resolve())


def test_catalogo_vinculo_fecha_distinta(monkeypatch,tmp_path):
    p=registro(tmp_path,CATALOGO.resolve(),fecha=date(2026,11,9))
    monkeypatch.setenv('INC64_REGISTRO_CATALOGOS',str(p))
    with pytest.raises(ValueError,match='Fecha'):resolver_catalogo(J,F)


def test_catalogo_vinculo_hash_distinto(monkeypatch,tmp_path):
    p=registro(tmp_path,CATALOGO.resolve(),huella='a'*64)
    monkeypatch.setenv('INC64_REGISTRO_CATALOGOS',str(p))
    with pytest.raises(ValueError,match='Huella'):resolver_catalogo(J,F)


def test_catalogo_vinculo_hash_correcto_no_autoriza_otro_json(monkeypatch,tmp_path):
    c=tmp_path/'otro.json';c.write_bytes(CATALOGO.read_bytes()+b' ')
    p=registro(tmp_path,c)
    monkeypatch.setenv('INC64_REGISTRO_CATALOGOS',str(p))
    with pytest.raises(ValueError,match='no autorizada'):resolver_catalogo(J,F)


def test_catalogo_global_fallback_json(monkeypatch,tmp_path):
    p=registro(tmp_path,CATALOGO.resolve(),jornada=5159)
    monkeypatch.setenv('INC64_REGISTRO_CATALOGOS',str(p))
    monkeypatch.setenv('INC64_PLANTILLA_REGLAS',str(CATALOGO.resolve()))
    assert resolver_catalogo(J,F)==leer_catalogo_json(CATALOGO.resolve())


def test_catalogo_modo_json_no_lee_excel_vinculado(monkeypatch,tmp_path):
    # La ruta Excel no existe: el rechazo debe ocurrir antes de leer sus bytes.
    p=registro(tmp_path,tmp_path/'reglas.xlsx',huella='a'*64)
    monkeypatch.setenv('INC64_REGISTRO_CATALOGOS',str(p))
    monkeypatch.setenv('INC64_PLANTILLA_REGLAS',str(CATALOGO.resolve()))
    with pytest.raises(ValueError,match='Vinculo Excel incompatible'):resolver_catalogo(J,F)


def test_catalogo_json_invalido_no_fallback(monkeypatch,tmp_path):
    monkeypatch.delenv('INC64_REGISTRO_CATALOGOS',raising=False)
    monkeypatch.setenv('INC64_PLANTILLA_REGLAS',str(tmp_path/'ausente.json'))
    with pytest.raises(ValueError,match='inexistente'):resolver_catalogo(J,F)


@pytest.mark.parametrize('jornada,estado',[(5160,'DIAGNOSTICO_NO_CERTIFICADO'),(5159,'HOST_SIN_DETALLE_HISTORICO')])
def test_qa_inc64_json_paridad_api_exportacion(monkeypatch,jornada,estado):
    if os.getenv('CONCILIA_REDEBAN_CATALOGO_QA')!='1':
        pytest.skip('Activar CONCILIA_REDEBAN_CATALOGO_QA=1')
    from fastapi.testclient import TestClient
    from app.main import app
    from app.repositories.database import connection
    from app.services.fase2 import catalogo_estructura_inc60, plantilla_reglas_redeban
    from app.services.fase2.reporte_pmd_inc59 import consultar
    from openpyxl import load_workbook
    from test_f2_redeban_maestra_inc68 import comprobar_hojas
    assert os.getenv('DB_NAME')=='concilia_test'
    with connection() as conn,conn.cursor() as cur:
        cur.execute('SET TRANSACTION READ ONLY');cur.execute('SELECT current_database()')
        assert cur.fetchone()[0]=='concilia_test'
    excel=referencia_excel()
    monkeypatch.delenv('INC64_REGISTRO_CATALOGOS',raising=False)
    with TestClient(app,client=('127.0.0.1',50000)) as cliente:
        ruta=f'/api/v1/jornadas/{jornada}'
        anterior=consultar(jornada)
        assert anterior['diagnostico_redeban_inc64']['version_catalogo']==VERSION_FUENTE
        assert anterior['diagnostico_redeban_inc64']['cantidad_filas']==3244
        r=cliente.get(ruta+'/conciliacion-v11');assert r.status_code==200,r.text[:1000]
        base=r.json()
        # Deshabilitar los puntos de entrada Excel y cualquier lectura de bytes
        # del archivo fuente durante las consultas y la exportacion JSON.
        def prohibido(*args,**kwargs):
            raise AssertionError('Lectura de reglas Excel en modo JSON')
        monkeypatch.setattr(catalogo_estructura_inc60,'leer_catalogo',prohibido)
        monkeypatch.setattr(plantilla_reglas_redeban,'resolver_plantilla_reglas',prohibido)
        abrir=Path.open
        def sin_excel(self,*args,**kwargs):
            if self.resolve()==excel:prohibido()
            return abrir(self,*args,**kwargs)
        monkeypatch.setattr(Path,'open',sin_excel)
        monkeypatch.setenv('INC64_PLANTILLA_REGLAS',str(CATALOGO.resolve()))
        nuevo=consultar(jornada)
        for k in ('diagnostico_pmd_inc59','diagnostico_redeban_inc64','diagnostico_alcance_inc66'):
            assert nuevo[k]==anterior[k],k
        r=cliente.get(ruta+'/conciliacion-v11');assert r.status_code==200,r.text[:1000]
        data=r.json();modelo=data['plantilla_fix05'];m=modelo['redeban_inc68']
        assert data['evidencia_v12']==base['evidencia_v12']
        assert modelo==base['plantilla_fix05']
        assert len(modelo['resumen'])==29 and len(modelo['partidas'])==43
        assert m['estado']==estado and m['diferencias_calculadas']==0
        assert data['certificado'] is modelo['certificado'] is m['certificado'] is False
        x=cliente.get(ruta+'/plantilla-maestra.xlsx');assert x.status_code==200,x.text[:1000] if x.status_code!=200 else ''
        w=load_workbook(BytesIO(x.content));comprobar_hojas(w,m)
        assert w['REDEBAN INC64'].max_row==len(modelo['redeban'])+1
        w.close()
        print('PARIDAD INC64 JSON:',jornada,estado,'3244 reglas; sin lectura Excel de reglas')
