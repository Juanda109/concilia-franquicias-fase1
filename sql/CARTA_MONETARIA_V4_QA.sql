BEGIN;
SET LOCAL lock_timeout='5s';
DO $$ BEGIN IF current_database() <> 'concilia_test' THEN RAISE EXCEPTION 'Solo QA'; END IF; END $$;
CREATE TABLE public.con_carta_monetaria_snapshot (
 id_archivo bigint NOT NULL REFERENCES public.con_archivo_carga(id_archivo),
 id_jornada bigint NOT NULL REFERENCES public.con_jornada(id_jornada),
 fecha_contable date NOT NULL, checksum_archivo char(64) NOT NULL,
 version_parser text NOT NULL, correlation_id varchar(64) NOT NULL,
 contenido jsonb NOT NULL, huella char(64) NOT NULL,
 certificado boolean NOT NULL DEFAULT false CHECK (NOT certificado),
 PRIMARY KEY(id_archivo,version_parser)
);
COMMIT;
