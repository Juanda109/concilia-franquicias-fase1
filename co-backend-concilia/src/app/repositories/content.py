from psycopg import sql

TABLES={
 'HA22':'CON_HA22_RESULTADO','HA26':'CON_HA26_RESULTADO','HA32':'CON_HA32_RESULTADO',
 'CAET':'CON_CANJE_RESULTADO','CANT':'CON_CANT_RESULTADO','DEPO':'CON_DEPOSITO_RESULTADO',
 'CARTA_COMPENSACION':'CON_CARTA_COMP_RESULTADO','PMD':'CON_PMD_RESULTADO','MEP':'CON_MEP_RESULTADO',
 'ISS':'CON_ISS_RESULTADO','PMPD1322_REDEBAN':'CON_PMPD1322_CONSISTENCIA','PMRD8000':'CON_PMRD8000_RESULTADO'
}

HEADER_OVERRIDES={'NUMERO_LINEA':'Número Línea'}

def _tabla(table):
 """Nombre de tabla como identificador SQL (no texto interpolado). Solo
 llegan valores de TABLES; en minuscula porque se crearon sin comillas."""
 return sql.Identifier(table.lower())

def _label(col_upper):
 return HEADER_OVERRIDES.get(col_upper,col_upper.replace('_',' ').title())

def _headers(cols):
 """Columnas visibles para el frontend: se excluyen las internas de
 bookkeeping (cualquier ID_* -llave propia o foránea- y FECHA_CREACION),
 nunca columnas funcionales del parser. Postgres devuelve los nombres en
 minúscula (identificadores sin comillas); se exponen en MAYÚSCULA para
 conservar el nombre funcional/origen tal como lo escribe el parser."""
 visibles=[c for c in cols if c.upper()!='FECHA_CREACION' and not c.upper().startswith('ID_')]
 return visibles,[{'key':c.upper(),'label':_label(c.upper())} for c in visibles]

class ContentRepository:
    def __init__(self,conn): self.conn=conn
    @staticmethod
    def _rows(cur,cols,visibles):
        return [{c.upper():dict(zip(cols,row))[c] for c in visibles} for row in cur.fetchall()]
    def page(self,tipo,id_archivo,page=0,size=30):
        if tipo=='VSS':
            cur=self.conn.execute('''SELECT d.* FROM CON_VSS_DETALLE d JOIN CON_VSS_REPORTE r ON r.ID_VSS_REPORTE=d.ID_VSS_REPORTE WHERE r.ID_ARCHIVO=%s ORDER BY d.NUMERO_PAGINA,d.NUMERO_LINEA LIMIT %s OFFSET %s''',(id_archivo,size,page*size))
            all_cols=[c.name for c in cur.description]
            visibles,headers=_headers(all_cols)
            rows=self._rows(cur,all_cols,visibles)
            total=self.conn.execute('''SELECT COUNT(*) FROM CON_VSS_DETALLE d JOIN CON_VSS_REPORTE r ON r.ID_VSS_REPORTE=d.ID_VSS_REPORTE WHERE r.ID_ARCHIVO=%s''',(id_archivo,)).fetchone()[0]
            return rows,total,headers
        if tipo=='PMPD1322':
            # Incidencia (padre) + su operacion (detalle) en una sola fila.
            cur=self.conn.execute('''SELECT i.NUMERO_LINEA,i.OFICINA,i.NUMERO,i.NUMERO_REFERENCIA,i.CODIGO_INCIDENCIA,i.RAZON,
 i.NUMERO_TARJETA,o.FECHA_OPERACION,o.IMPORTE,o.CODIGO_MO,i.DESCRIPCION,o.NUMERO_PAGINA
 FROM CON_PMPD1322_INCIDENCIA i LEFT JOIN CON_PMPD1322_OPERACION o ON o.ID_INCIDENCIA=i.ID_PMPD1322_INCIDENCIA
 WHERE i.ID_ARCHIVO=%s ORDER BY i.NUMERO_LINEA,o.NUMERO_LINEA LIMIT %s OFFSET %s''',(id_archivo,size,page*size))
            all_cols=[c.name for c in cur.description]
            visibles,headers=_headers(all_cols)
            rows=self._rows(cur,all_cols,visibles)
            total=self.conn.execute('''SELECT COUNT(*) FROM CON_PMPD1322_INCIDENCIA i LEFT JOIN CON_PMPD1322_OPERACION o
 ON o.ID_INCIDENCIA=i.ID_PMPD1322_INCIDENCIA WHERE i.ID_ARCHIVO=%s''',(id_archivo,)).fetchone()[0]
            return rows,total,headers
        table=TABLES.get(tipo)
        if not table: raise KeyError(tipo)
        cur=self.conn.execute(sql.SQL('SELECT * FROM {} WHERE ID_ARCHIVO=%s ORDER BY NUMERO_LINEA NULLS LAST LIMIT %s OFFSET %s').format(_tabla(table)),(id_archivo,size,page*size))
        all_cols=[c.name for c in cur.description]
        visibles,headers=_headers(all_cols)
        rows=self._rows(cur,all_cols,visibles)
        total=self.conn.execute(sql.SQL('SELECT COUNT(*) FROM {} WHERE ID_ARCHIVO=%s').format(_tabla(table)),(id_archivo,)).fetchone()[0]
        return rows,total,headers
    def delete(self,tipo,id_archivo):
        if tipo=='VSS':
            self.conn.execute('''DELETE FROM CON_VSS_DETALLE WHERE ID_VSS_REPORTE IN
 (SELECT ID_VSS_REPORTE FROM CON_VSS_REPORTE WHERE ID_ARCHIVO=%s)''',(id_archivo,))
            self.conn.execute('DELETE FROM CON_VSS_REPORTE WHERE ID_ARCHIVO=%s',(id_archivo,))
            return
        if tipo=='PMPD1322':
            self.conn.execute('DELETE FROM CON_PMPD1322_OPERACION WHERE ID_ARCHIVO=%s',(id_archivo,))
            self.conn.execute('DELETE FROM CON_PMPD1322_INCIDENCIA WHERE ID_ARCHIVO=%s',(id_archivo,))
            return
        table=TABLES.get(tipo)
        # A diferencia de page(), un tipo sin tabla de resultado (insumo aun
        # sin parser ni tabla de resultado) no es un error aqui: no hay nada
        # que borrar, y ELIMINAR_ARCHIVO puede llegar a mostrarse para
        # cualquier insumo que se haya intentado cargar.
        if not table: return
        self.conn.execute(sql.SQL('DELETE FROM {} WHERE ID_ARCHIVO=%s').format(_tabla(table)),(id_archivo,))
