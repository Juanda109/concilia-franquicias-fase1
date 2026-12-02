-- V57: huella del archivo procesado (idea del "Host batch" de la rama
-- feature/fase1-host-batch-consolidacion, aplicada a todos los insumos).
-- co-api-parseo guarda el SHA-256 del archivo original (que sigue en MinIO,
-- nunca en la base) y la version del parser que lo proceso; con el hash se
-- avisa (diagnostico ARCHIVO_DUPLICADO, no bloquea) si el mismo contenido ya
-- se proceso en otra jornada. Aditiva e idempotente.
ALTER TABLE CON_ARCHIVO_CARGA ADD COLUMN IF NOT EXISTS HASH_SHA256 CHAR(64);
ALTER TABLE CON_ARCHIVO_CARGA ADD COLUMN IF NOT EXISTS VERSION_PARSER VARCHAR(60);
CREATE INDEX IF NOT EXISTS IX_CON_ARCHIVO_CARGA_INSUMO_HASH ON CON_ARCHIVO_CARGA(ID_INSUMO,HASH_SHA256);
