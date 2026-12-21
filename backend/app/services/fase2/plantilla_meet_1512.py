"""Evidencia del canje enviado, sin imputacion contable ni cambios Host."""
from decimal import Decimal, InvalidOperation
import re

# Correspondencias de concepto confirmadas en Meet y catalogo V13.
MAPA = ((6,'299095107','04'),(7,'196095001850','02'),
        (8,'196095001851','12'),(12,'196095001855','24'),
        (24,'196095001860','26'),(26,'196095001861','36'),
        (28,'299095833','22'),(10,'196095001853','32'),
        (11,'196095001854','14'),(13,'196095001856','34'),
        (None,'196095001859','16'))
CAMPOS = ('total_cargo','total_favor','total_neto')

def proyectar(registros, id_archivo=None):
    salida=[]
    for fila, cuenta, tx in MAPA:
        grupos={}
        for r in registros:
            hoja=re.sub(r'[^A-Z0-9]','',str(r.get('hoja_origen','')).upper())
            if hoja!='CAI160A' or r.get('es_control') is not False or r.get('bin')!='454100' or str(r.get('tx','')).zfill(2)!=tx or r.get('campo_monetario') not in CAMPOS:
                continue
            k=(r['hoja_origen'],r['linea_origen'])
            g=grupos.setdefault(k,{})
            campo=r['campo_monetario']
            if campo in g: raise ValueError('Evidencia Carta 160 duplicada')
            try: d=Decimal(str(r['importe']))
            except (InvalidOperation, ValueError): raise ValueError('Importe Carta 160 invalido')
            if not d.is_finite(): raise ValueError('Importe Carta 160 no finito')
            g[campo]=str(d)
        evidencias=[dict(hoja=k[0],linea=k[1],importes=v) for k,v in sorted(grupos.items())]
        # No sumar paginas ni escoger cargo/favor/neto sin homologacion.
        salida.append(dict(fila=fila,cuenta=cuenta,tx=tx,bin='454100',id_archivo=id_archivo,
            evidencias=evidencias,filas_candidatas=list(range(16,24)) if tx=='16' else [fila],estado='PENDIENTE_SELECCION_MONETARIA' if evidencias else 'SIN_EVIDENCIA',
            requiere_pmrd8000=tx in ('02','04'),certificado=False))
    return salida
