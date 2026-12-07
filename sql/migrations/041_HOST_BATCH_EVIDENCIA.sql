BEGIN;
CREATE TABLE public.con_host_batch_evidencia (
 id_evidencia BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 reporte VARCHAR(16) NOT NULL,
 proceso VARCHAR(16) NOT NULL,
 nombre_archivo TEXT NOT NULL,
 sha256 CHAR(64) NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
 contenido BYTEA NOT NULL,
 estado VARCHAR(32) NOT NULL CHECK (estado IN ('PARCIAL_SOLO_TOTALES','PENDIENTE_LAYOUT','ESTRUCTURA_INVALIDA')),
 fecha_canje DATE,
 resultado JSONB,
 id_jornada BIGINT REFERENCES public.con_jornada(id_jornada),
 fec_registro TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
 UNIQUE (reporte, sha256),
 CHECK ((reporte = 'MRLS7801' AND proceso = 'PMRD8000') OR
        (reporte IN ('MPLS5434','MPLS5435') AND proceso = 'PMPD1322')),
 CHECK ((estado = 'PARCIAL_SOLO_TOTALES' AND resultado IS NOT NULL AND fecha_canje IS NOT NULL)
        OR (estado <> 'PARCIAL_SOLO_TOTALES' AND resultado IS NULL))
);
COMMIT;
