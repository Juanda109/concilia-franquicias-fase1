BEGIN;
ALTER TABLE public.con_host_batch_asociacion DROP CONSTRAINT con_host_batch_asociacion_criterio_check;
ALTER TABLE public.con_host_batch_asociacion ADD CONSTRAINT con_host_batch_asociacion_criterio_check CHECK (criterio IN ('FECHA_CANJE_CONFIRMADA','SELECCION_MANUAL'));
COMMIT;
