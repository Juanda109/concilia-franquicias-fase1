class ArchivoRepository:
 """En parseo solo se actualiza ESTADO_PROCESAMIENTO: la creación del archivo y
 ESTADO_RECEPCION son responsabilidad exclusiva de back."""
 def __init__(self,conn): self.conn=conn
 def update_procesamiento(self,id_archivo,value,motivo=None):
  self.conn.execute("UPDATE CON_ARCHIVO_CARGA SET ESTADO_PROCESAMIENTO=%s,MOTIVO_ESTADO=%s,FECHA_CAMBIO_ESTADO=CURRENT_TIMESTAMP WHERE ID_ARCHIVO=%s",(value,motivo,id_archivo))
 def set_total(self,id_archivo,total):
  self.conn.execute("UPDATE CON_ARCHIVO_CARGA SET TOTAL_REGISTROS=%s WHERE ID_ARCHIVO=%s",(total,id_archivo))
 def set_huella(self,id_archivo,sha256,version_parser):
  self.conn.execute("UPDATE CON_ARCHIVO_CARGA SET HASH_SHA256=%s,VERSION_PARSER=%s WHERE ID_ARCHIVO=%s",(sha256,version_parser,id_archivo))
 def buscar_duplicado(self,id_archivo,sha256):
  """Otra carga ya procesada del mismo insumo con el mismo contenido."""
  return self.conn.execute("""SELECT o.ID_ARCHIVO,j.FECHA_CONTABLE FROM CON_ARCHIVO_CARGA a
   JOIN CON_ARCHIVO_CARGA o ON o.ID_INSUMO=a.ID_INSUMO AND o.ID_ARCHIVO<>a.ID_ARCHIVO
   JOIN CON_JORNADA j ON j.ID_JORNADA=o.ID_JORNADA
   WHERE a.ID_ARCHIVO=%s AND o.HASH_SHA256=%s AND o.ESTADO_PROCESAMIENTO='Procesado'
   ORDER BY o.ID_ARCHIVO LIMIT 1""",(id_archivo,sha256)).fetchone()
 def set_progreso(self,id_archivo,procesados):
  self.conn.execute("UPDATE CON_ARCHIVO_CARGA SET REGISTROS_PROCESADOS=%s WHERE ID_ARCHIVO=%s",(procesados,id_archivo))
