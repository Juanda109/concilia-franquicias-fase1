"""Control de poblacion persistida y familia 880, sin Excel en produccion."""
from decimal import Decimal
import hashlib
import os
from pathlib import Path

import pytest

from app.services.fase2 import cierre_credibanco_v67 as cierre
from app.services.fase2 import reporte_credibanco_productivo as reporte

FECHA = '2026-11-30'
REGALO = '017-CANJE RECIBIDO TARJETA DEBITO REGALO'
DEBITO = '017-CANJE RECIBIDO TARJETA DEBITO'
PAGOS = '017-CANJE RECIBIDO TARJETA CREDITO PAGOS'


@pytest.fixture(autouse=True)
def aislar_catalogo_host(monkeypatch):
    # Esta suite prueba CAET/CANT, no la carga del CSV Host. Solo habilitar
    # las tres cuentas que el motor Visa independiente consulta.
    from app.services import catalogo_cuentas_host
    monkeypatch.setattr(catalogo_cuentas_host, 'cargar_cuentas_host',
                        lambda: {'259095341', '299095303', '299095888'})


def archivo(tipo, id_archivo, total):
    return dict(tipo_archivo=tipo, id_archivo=id_archivo, fecha_contable=FECHA,
                estado_archivo='PROCESADO', estado_insumo='PROCESADO',
                total_registros=total)


def grupo(**cambios):
    return dict(dict(id_archivo=1, tipo_archivo='CAET', fecha_contable=FECHA,
                     cuenta=PAGOS, cuenta_880='', cuentas_comisiones='', tx='04',
                     cod_error='00', cantidad=1, total_intercambio=Decimal('12.34'),
                     total_valor=Decimal('15.67'), nulos_total=0, nulos_interc=0,
                     total_comision=None, nulos_comision=1), **cambios)


def ejecutar(filas, archivos=None):
    return cierre.construir_cierre(jornada=dict(id_jornada=5160, fecha_contable=FECHA),
                                  archivos=archivos if archivos is not None else
                                  [archivo('CAET',1,1), archivo('CANT',2,1)],
                                  canje=filas, depo=[], carta=[], host=[])


def partida(informe, celda):
    cat = {'reglas': [r for r in reporte._cargar_catalogo()['reglas'] if r['fila']==int(celda[1:])]}
    return next(r for r in reporte.construir(informe, cat)['filas'] if r['fila_plantilla']==int(celda[1:]))


def test_conteo_declarado_completo():
    r = ejecutar([grupo(), grupo(id_archivo=2, tipo_archivo='CANT')])
    assert r['control_cobertura_canje']['completa'] is True
    assert partida(r,'G58')['valor_origen']=='24.68'


@pytest.mark.parametrize('declarados', [0,2,None,-1,True,'1'])
def test_archivo_procesado_no_prueba_cobertura(declarados):
    r = ejecutar([grupo(), grupo(id_archivo=2, tipo_archivo='CANT')],
                 [archivo('CAET',1,declarados), archivo('CANT',2,1)])
    f=partida(r,'G58')
    assert f['valor_origen'] is None and f['vl_total'] is None and f['vl_interc'] is None
    assert r['control_cobertura_canje']['completa'] is False
    assert any(p['codigo']=='CANJE_COBERTURA_REGISTROS_INCONSISTENTE' for p in r['pendientes'])
    assert f['cantidad_operaciones'] is None
    assert r['totales_diagnosticos'][0]['archivos']==[2]
    assert r['control_canje_carta']['L3_comisiones_canje']['valor'] is None


def test_archivo_sin_detalle_con_conteo_positivo_no_es_cero():
    r=ejecutar([grupo()])
    assert r['control_cobertura_canje']['completa'] is False
    assert partida(r,'G58')['valor_origen'] is None


def test_archivo_vacio_explicito_no_inventa_movimientos():
    r=ejecutar([grupo()], [archivo('CAET',1,1),archivo('CANT',2,0)])
    assert r['control_cobertura_canje']['completa'] is True
    assert partida(r,'G58')['valor_origen']=='12.34'
    assert partida(r,'G59')['valor_origen'] is None


@pytest.mark.parametrize('cambios',[{'fecha_contable':None},{'fecha_contable':'2026-11-29'},{'tipo_archivo':'CANT'},{'cantidad':0},{'cantidad':True}])
def test_no_publica_archivo_parcial_al_rechazar_una_fila(cambios):
    r=ejecutar([grupo(),grupo(**cambios),grupo(id_archivo=2,tipo_archivo='CANT')],
               [archivo('CAET',1,2),archivo('CANT',2,1)])
    assert any(p['codigo']=='CANJE_FILA_INCONSISTENTE' for p in r['pendientes'])
    f=partida(r,'G58')
    assert f['valor_origen'] is None and f['vl_total'] is None and f['vl_interc'] is None
    assert f['cantidad_operaciones'] is None
    assert r['totales_diagnosticos'][0]['archivos']==[2]


def test_regalo_familia_independiente_no_duplica_principal():
    r=ejecutar([grupo(cuenta=DEBITO, cuenta_880=REGALO, tx='02'),
                grupo(id_archivo=2,tipo_archivo='CANT')])
    assert sum(x['B'] for x in r['totales_diagnosticos'])==2
    a=r['totales_diagnosticos_cuenta_880'][0]
    assert (a['A'],a['B'],a['C'],a['D'],a['archivos'])==(REGALO,1,'12.34','15.67',[1])
    f=partida(r,'F84')
    assert f['proyeccion_inc021']['evidencia_cuenta_880']['valor_base']=='15.67'
    assert f['valor_origen'] is None and f['cantidad_operaciones'] is None
    assert f['proyeccion_inc021']['valor_proyectado'] is None
    assert f['certificable'] is False
    assert partida(r,'G85')['proyeccion_inc021']['evidencia_cuenta_880']['valor_base'] is None


def test_regalo_nulo_no_se_completa_con_principal():
    r=ejecutar([grupo(cuenta=DEBITO,cuenta_880=REGALO,tx='02'),
                grupo(id_archivo=2,tipo_archivo='CANT',cuenta_880=REGALO,cuenta=DEBITO,
                      tx='06',total_valor=None,nulos_total=1)])
    assert r['totales_diagnosticos_cuenta_880'][0]['D'] is None
    f=partida(r,'F84')
    assert f['proyeccion_inc021']['evidencia_cuenta_880']['valor_base'] is None
    assert f['valor_origen'] is None


def test_cobertura_cuenta_registros_sin_concepto_no_suma_familias():
    r=ejecutar([grupo(), grupo(cuenta='',cuenta_880='',cuentas_comisiones=''),
                grupo(id_archivo=2,tipo_archivo='CANT',cuenta=DEBITO,cuenta_880=REGALO)],
               [archivo('CAET',1,2),archivo('CANT',2,1)])
    assert r['control_cobertura_canje']['completa'] is True
    assert sum(a['registros_validos'] for a in r['control_cobertura_canje']['archivos'])==3
    assert sum(x['B'] for x in r['totales_diagnosticos'])==2
    assert sum(x['B'] for x in r['totales_diagnosticos_cuenta_880'])==1


def test_reporte_legacy_sin_control_no_acredita_cobertura():
    r=ejecutar([grupo(),grupo(id_archivo=2,tipo_archivo='CANT')]);r.pop('control_cobertura_canje',None)
    f=partida(r,'G58')
    assert f['valor_origen'] is None and f['vl_interc'] is None
    assert f['proyeccion_inc021']['valor_base']=='24.68'


def test_comisiones_l3_no_publica_sumatoria_de_archivo_incompleto():
    concepto=sorted(cierre.COMISIONES_L3)[0]
    a=grupo(cuentas_comisiones=concepto,tx='02',total_comision=Decimal('7450'),nulos_comision=0)
    b=dict(a,id_archivo=2,tipo_archivo='CANT')
    valido=ejecutar([a,b])
    assert valido['control_canje_carta']['L3_comisiones_canje']['valor']=='14900'
    incompleto=ejecutar([a,b],[archivo('CAET',1,2),archivo('CANT',2,1)])
    assert incompleto['control_canje_carta']['L3_comisiones_canje']['valor'] is None
    assert incompleto['control_canje_carta']['L8_diferencia']['l8'] is None


def test_visa_origen_bloqueado_si_canje_no_cubre_poblacion():
    from app.services.fase2.visa_cuentas_origen_v7 import VALE
    a=grupo(cuenta=VALE,tx='06')
    r=ejecutar([a,grupo(id_archivo=2,tipo_archivo='CANT')],
               [archivo('CAET',1,2),archivo('CANT',2,1)])
    visa=next(x for x in r['visa_cuentas_origen_v7'] if x['cuenta']=='259095341')
    assert visa['valor_origen'] is None and visa['estado']=='FUENTE_INCOMPLETA_O_INCONSISTENTE'


def test_regalo_no_se_proyecta_desde_familia_principal():
    r=ejecutar([grupo(cuenta=REGALO,cuenta_880='',tx='02'),grupo(id_archivo=2,tipo_archivo='CANT')])
    f=partida(r,'F84')
    assert f['valor_origen'] is None and f['cantidad_operaciones'] is None
    assert f['proyeccion_inc021']['evidencia_cuenta_880']['valor_base'] is None


def test_familias_mutuamente_exclusivas():
    with pytest.raises(ValueError,match='una sola familia'):
        cierre.construir_totales_diagnosticos_canje([],por_comision=True,por_cuenta_880=True)


def test_sql_lee_conteo_y_familia_mismo_snapshot():
    import inspect
    from app.services.fase2 import cierre_credibanco_pg_v67 as pg
    s=inspect.getsource(pg.ejecutar)
    assert 'REPEATABLE READ READ ONLY' in s
    assert 'a.total_registros' in s
    assert s.count('d.cuenta_880')>=2


def test_reconstruccion_desde_parte_original():
    """Compara valores de parte almacenados con pivot; no recalcula plano/VBA."""
    ruta=os.getenv('CONCILIA_CANJE_ESTRUCTURA_QA')
    if not ruta:
        pytest.skip('Configurar estructura Canje original')
    from openpyxl import load_workbook
    ruta=Path(ruta)
    assert hashlib.sha256(ruta.read_bytes()).hexdigest()=='a45e27b76860013cbee9dc242ceb279ac6d6212afcd124c7c7a6ae6320bc33f8'
    w=load_workbook(ruta,read_only=True,data_only=True,keep_links=False)
    try:
        s=w['parte'];s.reset_dimensions();rows=s.iter_rows(values_only=True)
        cab=next(rows);assert cab[17:20]==('cuenta','cuentas comisiones','TII RECIBIDA EMISOR VISA OP REVER VENTAS')
        grupos=[]; controles=0
        for r in rows:
            if not r or not any(x is not None for x in r):continue
            if len(r)>15 and str(r[15]).casefold()=='totales':controles+=1;continue
            if len(r)<22 or not r[0] or not r[17]:continue
            grupos.append(grupo(cuenta=r[17],cuentas_comisiones=r[18] or '',cuenta_880=r[21] or '',
                                tx=str(r[0]).zfill(2),cod_error=str(r[12]).zfill(2),
                                total_intercambio=Decimal(str(r[8])),total_valor=Decimal(str(r[6])),
                                total_comision=Decimal(str(r[16])) if r[16] is not None else None,
                                nulos_comision=int(r[16] is None)))
        tot=cierre.construir_totales_diagnosticos_canje(grupos)
        s=w['TOTALES'];s.reset_dimensions(); pivot={r[0]:r[1:4] for r in s.iter_rows(values_only=True) if r and isinstance(r[0],str) and r[0].startswith('017-')}
        assert len(grupos)==40 and controles==17
        assert len(tot)==len(pivot)==4
        assert {r['A']:(r['B'],Decimal(r['C']),Decimal(r['D'])) for r in tot}=={k:(v[0],Decimal(str(v[1])),Decimal(str(v[2]))) for k,v in pivot.items()}
        assert sum(Decimal(r['C']) for r in tot)==Decimal('6179055')
        assert sum(Decimal(r['D']) for r in tot)==Decimal('6180135')
        assert cierre.construir_totales_diagnosticos_canje(grupos,por_cuenta_880=True)==[]
    finally:
        w.close()
