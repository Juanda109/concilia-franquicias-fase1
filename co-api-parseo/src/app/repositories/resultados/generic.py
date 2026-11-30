TABLES={'HA22': 'CON_HA22_RESULTADO', 'HA26': 'CON_HA26_RESULTADO', 'HA32': 'CON_HA32_RESULTADO', 'CAET': 'CON_CANJE_RESULTADO', 'CANT': 'CON_CANT_RESULTADO', 'DEPO': 'CON_DEPOSITO_RESULTADO', 'CARTA_COMPENSACION': 'CON_CARTA_COMP_RESULTADO', 'PMD': 'CON_PMD_RESULTADO', 'MEP': 'CON_MEP_RESULTADO', 'ISS': 'CON_ISS_RESULTADO',
 'PMPD1322_REDEBAN': 'CON_PMPD1322_CONSISTENCIA', 'PMRD8000': 'CON_PMRD8000_RESULTADO'}
# Insumos con tabla padre+detalle (ej. VSS: una pagina/reporte en
# CON_VSS_REPORTE, varias lineas de concepto en CON_VSS_DETALLE via FK).
# (tabla padre, tabla detalle, PK del padre, FK en el detalle, el detalle
# lleva ID_ARCHIVO propio)
REPORT_TABLES={'VSS': ('CON_VSS_REPORTE','CON_VSS_DETALLE','ID_VSS_REPORTE','ID_VSS_REPORTE',False),
 'PMPD1322': ('CON_PMPD1322_INCIDENCIA','CON_PMPD1322_OPERACION','ID_PMPD1322_INCIDENCIA','ID_INCIDENCIA',True)}
class ResultRepository:
 # nosec B608 (todo el archivo) - los nombres de tabla siempre salen de
 # TABLES/REPORT_TABLES (whitelist fija, con KeyError/return 0 si `tipo` no
 # esta ahi) y los nombres de columna salen de las keys que los parsers
 # propios definen en sus records (nunca de texto libre del archivo
 # cargado) - no hay entrada de usuario que llegue a interpolarse en SQL.
 def __init__(self,conn):self.conn=conn
 def insert_records(self,tipo,id_archivo,records,reportes=None,on_progress=None,progress_every=500):
  if tipo in REPORT_TABLES:
   return self._insert_reporte_detalle(tipo,id_archivo,records,reportes or [],on_progress,progress_every)
  table=TABLES.get(tipo)
  if not table:return 0
  self.conn.execute(f"DELETE FROM {table} WHERE ID_ARCHIVO=%s",(id_archivo,))  # nosec B608
  count=0
  for rec in records:
   data={k.upper():v for k,v in rec.items() if k!="numero_linea" and not k.startswith("_")}
   cols=["ID_ARCHIVO","NUMERO_LINEA"]+list(data)
   vals=[id_archivo,rec.get("numero_linea")]+list(data.values())
   placeholders=",".join(["%s"]*len(vals))
   self.conn.execute(f"INSERT INTO {table} ({','.join(cols)}) VALUES ({placeholders})",vals);count+=1  # nosec B608
   if on_progress and count%progress_every==0: on_progress(count)
  if on_progress: on_progress(count)
  return count

 def _insert_reporte_detalle(self,tipo,id_archivo,records,reportes,on_progress,progress_every):
  tabla_padre,tabla_hijo,pk_col,fk_col,hijo_con_archivo=REPORT_TABLES[tipo]
  self.conn.execute(f"DELETE FROM {tabla_hijo} WHERE {fk_col} IN (SELECT {pk_col} FROM {tabla_padre} WHERE ID_ARCHIVO=%s)",(id_archivo,))  # nosec B608
  self.conn.execute(f"DELETE FROM {tabla_padre} WHERE ID_ARCHIVO=%s",(id_archivo,))  # nosec B608
  id_por_key={}
  for rep in reportes:
   data={k.upper():v for k,v in rep.items() if k!="numero_linea" and not k.startswith("_")}
   cols=["ID_ARCHIVO","NUMERO_LINEA"]+list(data)
   vals=[id_archivo,rep.get("numero_linea")]+list(data.values())
   placeholders=",".join(["%s"]*len(vals))
   row=self.conn.execute(f"INSERT INTO {tabla_padre} ({','.join(cols)}) VALUES ({placeholders}) RETURNING {pk_col}",vals).fetchone()  # nosec B608
   id_por_key[rep["_key"]]=row[0]
  count=0
  for rec in records:
   data={k.upper():v for k,v in rec.items() if k!="numero_linea" and not k.startswith("_")}
   cols=[fk_col,"NUMERO_LINEA"]+list(data)
   vals=[id_por_key[rec["_report_key"]],rec.get("numero_linea")]+list(data.values())
   if hijo_con_archivo:
    cols=["ID_ARCHIVO"]+cols;vals=[id_archivo]+vals
   placeholders=",".join(["%s"]*len(vals))
   self.conn.execute(f"INSERT INTO {tabla_hijo} ({','.join(cols)}) VALUES ({placeholders})",vals);count+=1  # nosec B608
   if on_progress and count%progress_every==0: on_progress(count)
  if on_progress: on_progress(count)
  return count
