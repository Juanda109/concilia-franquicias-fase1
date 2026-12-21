-- QA only. Initial version effective on explicit deployment date, not historical.
BEGIN;
CREATE TABLE public.con_parametro_host_cuenta (
 id_parametro bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 cuenta varchar(20) NOT NULL CHECK (cuenta ~ '^[0-9]+$'),
 tx_host varchar(4) NOT NULL CHECK (tx_host IN ('HA22','HA26','HA32')),
 centro varchar(4) NOT NULL CHECK (centro ~ '^[0-9]{4}$'),
 tipo_consulta text NOT NULL CHECK (tipo_consulta IN ('MOVIMIENTOS','REFERENCIA','SALDO')),
 dias_habiles_desde smallint CHECK (dias_habiles_desde >= 0),
 dias_habiles_hasta smallint CHECK (dias_habiles_hasta >= 0),
 requiere_referencia boolean,
 fec_desde date NOT NULL DEFAULT CURRENT_DATE,
 fec_hasta date CHECK (fec_hasta > fec_desde),
 activo boolean NOT NULL DEFAULT true,
 version_parametro integer NOT NULL DEFAULT 1 CHECK (version_parametro > 0),
 campo_monetario text CHECK (campo_monetario IN ('NETO','SALDO_INICIAL')),
 usuario_creacion text NOT NULL DEFAULT current_user,
 fecha_creacion timestamptz NOT NULL DEFAULT now(),
 UNIQUE(cuenta,tx_host,centro,version_parametro),
 CHECK (dias_habiles_desde >= dias_habiles_hasta)
);
-- Serialize changes to prevent overlapping active intervals without extensions.
CREATE FUNCTION public.fn_host_param_no_overlap() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 PERFORM pg_advisory_xact_lock(460021);
 IF NEW.activo AND EXISTS (SELECT 1 FROM public.con_parametro_host_cuenta p
 WHERE p.activo AND p.cuenta=NEW.cuenta AND p.tx_host=NEW.tx_host AND p.centro=NEW.centro
 AND p.id_parametro IS DISTINCT FROM NEW.id_parametro
 AND daterange(p.fec_desde,p.fec_hasta,'[)') && daterange(NEW.fec_desde,NEW.fec_hasta,'[)')) THEN
 RAISE EXCEPTION 'Vigencias Host superpuestas'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER tr_host_param_no_overlap BEFORE INSERT OR UPDATE ON public.con_parametro_host_cuenta
FOR EACH ROW EXECUTE FUNCTION public.fn_host_param_no_overlap();
INSERT INTO public.con_parametro_host_cuenta(cuenta,tx_host,centro,tipo_consulta,dias_habiles_desde,dias_habiles_hasta,requiere_referencia) VALUES
('259095341','HA22','0017','MOVIMIENTOS',1,1,NULL),
('299095109','HA32','0017','SALDO',1,1,NULL),
('299095240','HA32','0017','SALDO',1,1,NULL),
('299095241','HA32','0017','SALDO',1,1,NULL),
('299095302','HA32','0017','SALDO',1,1,NULL),
('299095302','HA22','0017','MOVIMIENTOS',1,1,NULL),
('299095303','HA32','0017','SALDO',1,1,NULL),
('299095408','HA32','0017','SALDO',1,1,NULL),
('299095409','HA32','0017','SALDO',1,1,NULL),
('299095508','HA22','0017','MOVIMIENTOS',1,1,NULL),
('299095837','HA32','0017','SALDO',1,1,NULL),
('299095866','HA32','0017','SALDO',1,1,NULL),
('299095867','HA32','0017','SALDO',1,1,NULL),
('299095868','HA32','0017','SALDO',1,1,NULL),
('299095870','HA26','0017','REFERENCIA',NULL,NULL,NULL),
('299095875','HA32','0017','SALDO',1,1,NULL),
('299095882','HA32','0017','SALDO',1,1,NULL),
('299095883','HA32','0017','SALDO',1,1,NULL),
('299095888','HA32','0017','SALDO',1,1,NULL),
('196095001215','HA26','0017','REFERENCIA',NULL,NULL,true),
('196095001828','HA32','0017','SALDO',1,1,NULL),
('196095001829','HA32','0017','SALDO',1,1,NULL),
('196095001830','HA26','0017','REFERENCIA',NULL,NULL,true),
('196095001831','HA22','0017','MOVIMIENTOS',1,1,NULL),
('196095001838','HA22','0017','MOVIMIENTOS',1,1,NULL),
('196095001838','HA32','0017','SALDO',1,1,NULL),
('196095001839','HA22','0017','MOVIMIENTOS',1,1,NULL),
('196095001845','HA32','0017','SALDO',1,1,NULL),
('196095001859','HA22','0017','MOVIMIENTOS',2,2,NULL),
('196095001919','HA26','0017','REFERENCIA',2,2,NULL),
('196095001918','HA26','0017','REFERENCIA',2,2,NULL);
DO $$ BEGIN IF (SELECT count(*) FROM public.con_parametro_host_cuenta) <> 31 THEN RAISE EXCEPTION 'Carga inicial incorrecta'; END IF; END $$;
COMMIT;
