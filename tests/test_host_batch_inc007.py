from app.parsers.host_batch import parse_report
import pytest
from decimal import Decimal

@pytest.mark.parametrize('report,counts,values,date', [('MPLS5434',['         1','         2','         3'],['8290.00','8290.00','11715.00'],'01-12-2026'),('MPLS5435',['0000001   ','0000002   '],['12900.00','479683.00'],'00-00-0000')])
def test_print_control(tmp_path,report,counts,values,date):
    rows=[]
    for i,(count,value) in enumerate(zip(counts,values),1):
        rows.extend(['1'+('FECHA: '+date).ljust(132),' '+(report+' PAGINA: '+str(i)).ljust(132)])
        row=count+' '*5+('0'*12).ljust(23)+' '*3+'05'.ljust(4)+' '*4+'DE BAJA'.ljust(9)+' '*3+'0'*19+' '*9+'2026-11-25'+' '*7+format(Decimal(value),',.2f').rjust(17)+' '*3+'62'+' '*4
        rows.extend(['0'+row,'0'+(' '*15+'COMERCIO QA'.ljust(25)+' '*92)])
    p=tmp_path/(report+'.TXT');p.write_bytes(('\r\n'.join(rows)+'\r\n').encode())
    result=parse_report(p)
    assert [x['importe'] for x in result['detalles']]==values
    assert result['fecha_reporte']==('2026-12-01' if report=='MPLS5434' else None)
    assert result['fecha_canje'] is None
