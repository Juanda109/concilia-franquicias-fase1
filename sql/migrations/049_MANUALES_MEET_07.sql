BEGIN;
CREATE TABLE public.con_manual_meet_07 (
 id_jornada bigint NOT NULL REFERENCES public.con_jornada(id_jornada),
 revision integer NOT NULL CHECK(revision>0),
 fecha_contable date NOT NULL,
 datos jsonb NOT NULL CHECK(jsonb_typeof(datos)='object'),
 actor text NOT NULL,
 fecha_registro timestamptz NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY(id_jornada,revision)
);
COMMIT;
