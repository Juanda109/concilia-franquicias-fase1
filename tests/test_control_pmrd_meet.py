from app.services.fase2.control_pmrd_meet import controlar
from app.services.fase2.plantilla_meet_1512 import proyectar


def test_nuevos_conceptos():
    r={x['tx']:x for x in proyectar([])}
    assert set(r)=={'02','04','12','14','16','22','24','26','32','34','36'}
    assert r['16']['filas_candidatas']==list(range(16,24))


def test_ausencia_y_ambiguedad():
    for e in ([],[{},{}]):
        r=controlar(proyectar([]),e,'2026-12-10')
        assert r['subtotal_107_022'] is None
        assert all(x['diferencia'] is None for x in r['controles'])


def test_control_con_evidencia():
    filas=[dict(tx='04',evidencias=[{}])]
    detalle=dict(grupo='EMISORTC',concepto='ORIGINAL PAGOS',cantidad=1,total='10',descuento='0',intercambio='10',linea_origen=2)
    e=dict(id_evidencia=1,version_parser='v1',estado='PROCESADO',resultado=dict(reporte='MRLS7801',fecha_canje='2026-12-10',detalles=[detalle],totales=[dict(grupo='EMISORTC',total='10',descuento='0',intercambio='10',iva='0')]))
    r=controlar(filas,[e],'2026-12-10')['controles'][0]
    assert r['estado']=='PENDIENTE_HOMOLOGACION' and r['diferencia'] is None
    assert controlar(filas,[e],'2026-12-11')['controles'][0]['estado']=='FECHA_O_ESTADO_NO_VALIDADO'
