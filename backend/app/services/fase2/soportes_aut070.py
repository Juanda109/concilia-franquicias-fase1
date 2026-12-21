from pathlib import Path
from io import BytesIO
from datetime import date
from decimal import Decimal
from collections import Counter
from openpyxl import load_workbook
from openpyxl.comments import Comment

def generar(d):
    fecha=date.fromisoformat(str(d['fecha_contable']))
    w=load_workbook(Path(__file__).with_name('estructura_aut071.xlsx'))
    v,p,e=(w[n] for n in ('VISA','PMD','ESTRUCTURA'))
    v['E2']=fecha.strftime('%d%m%y');e['M2']=fecha.strftime('%d%m%y');e['N2']=fecha
    v['B1'].comment=Comment('QA: importes no homologados permanecen vacios. No apto para contabilizacion.','Concilia')
    niveles={}
    for a in d.get('evidencia_v12',{}).get('pmd_niveles',[]):
        niveles.setdefault(str(a['nivel']),[]).append(a)
    def valor(m):
        if m.get('estado')!='ENCONTRADO' or m.get('valor') is None:return None
        n=Decimal(str(m['valor']))
        if not n.is_finite():raise ValueError('Importe invalido')
        return n
    for r in range(4,p.max_row+1):
        nivel=p.cell(r,3).value
        candidatos=niveles.get(str(nivel),[])
        if len(candidatos)!=1:continue
        a=candidatos[0];m=a.get('medidas_validador',{}).get('medidas',{});n=a.get('neto_pmd_diagnostico',{})
        for col,item in [(5,n.get('debito',{})),(10,n.get('credito',{})),(8,m.get('debito_neto',{})),(13,m.get('credito_neto',{})),(14,m.get('total_pmd',{}))]:
            p.cell(r,col).value=valor(item)
        p.cell(r,15).value='QA - NO HOMOLOGADO'
    for r in range(4,v.max_row+1):
        cuenta=v.cell(r,2).value;concepto=v.cell(r,3).value
        if cuenta and concepto and str(cuenta).isdigit():
            pass
    for r in range(4,e.max_row+1):
        codigo=e.cell(r,6).value
        if codigo:
            e.cell(r,2).value="PENDIENTE HOMOLOGACION"
    b=BytesIO();w.save(b);w.close()
    return b.getvalue(),f'SOPORTES_CARGA_MASIVA_{fecha:%Y%m%d}.xlsx'
