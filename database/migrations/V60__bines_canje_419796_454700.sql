-- V60: dos BIN que aparecen en el CAET real del 10-12-2026 y no estaban en
-- el catalogo BINES_CANJE (el parser dejaba TIPO vacio y descartaba las
-- lineas). El tipo sale del cuadre real "Soportes Carga Masiva 10-12-2026":
--   419796 DEBITO : sus tx 02/06 (11.288.546 VL INTERC) completan exacto la
--                   fila 64 "017-CANJE RECIBIDO TARJETA DEBITO".
--   454700 CREDITO: sus tx 26 completan exacto la fila 57 "REVERSION VENTAS
--                   26 VLR. TOTAL" (140.493.210).
-- Idempotente.
INSERT INTO CON_PARAMETRO_BIN_RED (TIPO_CATALOGO,BIN_DESDE,BIN_HASTA,FRANQUICIA,TIPO_TARJETA)
SELECT 'BINES_CANJE', v.bin, v.bin, 'VISA', v.tipo
FROM (VALUES ('419796','DEBITO'), ('454700','CREDITO')) AS v(bin, tipo)
WHERE NOT EXISTS (SELECT 1 FROM CON_PARAMETRO_BIN_RED p
                  WHERE p.TIPO_CATALOGO='BINES_CANJE' AND p.BIN_DESDE=v.bin);
