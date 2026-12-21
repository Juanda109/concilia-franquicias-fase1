BEGIN;
CREATE TABLE public.con_regla_cruce_host (
 id_regla bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 id_parametro bigint NOT NULL UNIQUE REFERENCES public.con_parametro_host_cuenta(id_parametro),
 franquicia text NOT NULL CHECK (franquicia IN ('VISA','REDEBAN','CREDIBANCO')),
 tipo_archivo text NOT NULL CHECK ((franquicia='VISA' AND tipo_archivo='VSS') OR (franquicia='REDEBAN' AND tipo_archivo IN ('PMD','MEP')) OR (franquicia='CREDIBANCO' AND tipo_archivo IN ('CAET','CANT','DEPO','CARTA_COMPENSACION'))),
 reporte_origen text NOT NULL, concepto text NOT NULL, cuenta_origen text NOT NULL,
 moneda text NOT NULL CHECK(moneda='COP'), signo smallint NOT NULL CHECK(signo IN (-1,1)),
 aprobada boolean NOT NULL DEFAULT false,
 evidencia_aprobacion text, CHECK(NOT aprobada OR length(trim(coalesce(evidencia_aprobacion,'')))>0)
);
COMMIT;
