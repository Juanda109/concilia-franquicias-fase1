BEGIN;
CREATE TABLE public.con_host_batch_parse_version (
 id_version BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 id_evidencia BIGINT NOT NULL REFERENCES public.con_host_batch_evidencia(id_evidencia),
 version_parser TEXT NOT NULL,
 estado TEXT NOT NULL,
 resultado JSONB,
 fecha_procesamiento TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
 UNIQUE(id_evidencia, version_parser)
);
INSERT INTO public.con_host_batch_parse_version (id_evidencia,version_parser,estado,resultado)
SELECT id_evidencia,'LEGACY_041',estado,resultado FROM public.con_host_batch_evidencia;
CREATE TABLE public.con_host_batch_asociacion (
 id_evidencia BIGINT PRIMARY KEY REFERENCES public.con_host_batch_evidencia(id_evidencia),
 id_jornada BIGINT NOT NULL REFERENCES public.con_jornada(id_jornada),
 criterio TEXT NOT NULL CHECK (criterio = 'FECHA_CANJE_CONFIRMADA'),
 fecha_referencia DATE NOT NULL,
 fec_registro TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
COMMIT;
