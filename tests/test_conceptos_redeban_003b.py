from app.services.fase2.conceptos_redeban import conceptos_pmd


def fila(**kw):
    return dict(dict(NIVEL='1.1', PRODUCTO_SERVICIO='Servicio literal', id_archivo=1, numero_linea=2, DEBITO_CANTIDAD=0, CREDITO_CANTIDAD=7), **kw)


def regla(**kw):
    return dict(dict(codigo_operacion='1.1', cuenta_contable='123', centro_costos='0017', nombre_operacion='Catalogo', fila_excel=4), **kw)


def test_literal_y_cantidades_separadas():
    a,p=conceptos_pmd([fila()], [regla()])
    assert not p and a[0]['concepto']=='Servicio literal'
    assert a[0]['cantidad_debito']==0 and a[0]['cantidad_credito']==7
    assert a[0]['cantidad_operaciones'] is None and not a[0]['certificado']


def test_sin_catalogo():
    a,p=conceptos_pmd([fila()])
    assert not a and p[0]['cuenta'] is None


def test_ambiguo():
    a,p=conceptos_pmd([fila()], [regla(), regla(cuenta_contable='456')])
    assert len(p)==1 and all(x['cantidad_credito'] is None for x in a)


def test_control_y_ausencia():
    a,p=conceptos_pmd([fila(ES_CONTROL=True)], [regla()])
    assert not p and a[0]['concepto']=='Catalogo' and a[0]['cantidad_debito'] is None


def test_nivel_duplicado():
    a,p=conceptos_pmd([fila(), fila(numero_linea=3)], [regla()])
    assert len(p)==2 and a[0]['estado_concepto']=='CORRESPONDENCIA_AMBIGUA'
