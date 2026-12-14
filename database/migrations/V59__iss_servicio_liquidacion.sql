-- V59: CON_ISS_RESULTADO guarda el servicio de liquidacion de cada fila.
-- El PDF International SS real del 10-12-2026 trae, ademas de
-- "Settlement Service: INTERNATIONAL SETTLEMENT (1)" (USD), la seccion
-- "Settlement Service: COLOMBIA VCSS NNSS (134) - Currency: COP". Sin esta
-- columna no se distingue una fila de la otra (la conciliacion VISA compara
-- solo el servicio internacional contra el VSS). Idempotente.
ALTER TABLE CON_ISS_RESULTADO ADD COLUMN IF NOT EXISTS SERVICIO_LIQUIDACION VARCHAR(200);
ALTER TABLE CON_ISS_RESULTADO ADD COLUMN IF NOT EXISTS SERVICIO_CODIGO VARCHAR(20);
