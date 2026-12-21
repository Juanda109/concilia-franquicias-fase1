BEGIN;
ALTER TABLE public.con_host_batch_evidencia DROP CONSTRAINT con_host_batch_evidencia_estado_check, DROP CONSTRAINT con_host_batch_evidencia_check1;
ALTER TABLE public.con_host_batch_evidencia ADD CONSTRAINT con_host_batch_evidencia_estado_check CHECK (estado IN ('PARCIAL_SOLO_TOTALES','PENDIENTE_LAYOUT','ESTRUCTURA_INVALIDA','PARCIAL_LAYOUT_COBOL')), ADD CONSTRAINT con_host_batch_evidencia_check1 CHECK ((estado='PARCIAL_SOLO_TOTALES' AND resultado IS NOT NULL AND fecha_canje IS NOT NULL) OR (estado='PARCIAL_LAYOUT_COBOL' AND resultado IS NOT NULL AND reporte IN ('MPLS5434','MPLS5435')) OR (estado IN ('PENDIENTE_LAYOUT','ESTRUCTURA_INVALIDA') AND resultado IS NULL));
COMMIT;
