from app.services.fase2.carta_aut04 import calcular_totales, controles, validar_extension
from app.services.fase2.carta_inc021 import FAVOR, CARGO
import pytest

def linea(b,c,i):
    a=list(' '*190); a[:34]=b; a[42:55]=str(abs(c)).rjust(13); a[55]='-' if c<0 else ' '; a[172:187]=str(abs(i)).rjust(15); a[187]='-' if i<0 else ' '; return ''.join(a)

def test_totales():
    r=calcular_totales([dict(linea_origen=1,texto_original=linea(FAVOR,-100,0)),dict(linea_origen=2,texto_original=linea(CARGO[1],0,200))]); assert r['reglas']['I40']['valor']=='-100'; assert r['reglas']['I90']['valor']=='200'; assert validar_extension(r)==r; assert controles(r)['J40']['valor'] is None

def test_ausencia():
    r=calcular_totales([]); assert all(x['valor'] is None for x in r['reglas'].values())

def test_layout():
    r=calcular_totales([dict(linea_origen=1,texto_original=FAVOR)]); assert r['reglas']['I40']['estado']=='PENDIENTE_LAYOUT_LITERAL'

def test_alteracion():
    r=calcular_totales([]); r['reglas']['I40']['formula']='=0';
    with pytest.raises(ValueError): validar_extension(r)
