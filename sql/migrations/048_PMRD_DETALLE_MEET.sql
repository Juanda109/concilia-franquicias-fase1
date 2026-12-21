BEGIN;
DO $$ DECLARE c record; n integer:=0; BEGIN
 FOR c IN SELECT conname FROM pg_constraint WHERE conrelid='public.con_host_batch_evidencia'::regclass AND contype='c' AND pg_get_constraintdef(oid) LIKE '%MRLS7801%' AND pg_get_constraintdef(oid) LIKE '%PMPD1322%' LOOP
 EXECUTE format('ALTER TABLE public.con_host_batch_evidencia DROP CONSTRAINT %I',c.conname); n:=n+1;
 END LOOP;
 IF n<>1 THEN RAISE EXCEPTION 'Restriccion de reportes inesperada'; END IF;
END $$;
ALTER TABLE public.con_host_batch_evidencia ADD CONSTRAINT con_batch_reporte_proceso_048 CHECK ((reporte IN ('MRLS7801','MRLS7802') AND proceso='PMRD8000') OR (reporte IN ('MPLS5434','MPLS5435') AND proceso='PMPD1322'));
COMMIT;
