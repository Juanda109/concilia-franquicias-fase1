# F3-INC014 — Cierre del diagnóstico histórico Host–CANT

**Proyecto:** Concilia V1 — Conciliación Franquicias
**Rama de referencia:** `feature/fase3-reconciliation-ai-360`
**Último commit comunicado:** `dcdad89` (F3-INC013)
**Estado de INC014:** Diagnóstico técnico cerrado; documentación preparada para revisión e incorporación local, sin commit ni push.
**Alcance:** Consultas de solo lectura sobre `concilia_test` y resultados del adaptador Host facilitados durante la investigación.
**Resultado:** `SIN_HOST_ELEGIBLE_EN_MUESTRAS_ANALIZADAS`.

## 1. Objetivo y límites

Determinar si las muestras históricas de CANT con TX `04`/`CREDITO`, TX `08`/`CREDITO` y TX `08`/`DEBITO` disponen de registros Host de las cuentas candidatas `299095301` y `299095302` elegibles para una futura conciliación. La cobertura de archivos, la presencia de movimientos, la elegibilidad técnica y la autorización funcional son controles distintos. No se efectuó matching monetario ni certificación.

## 2. Trazabilidad de archivos y jornadas

| Jornada | Fecha contable | CANT (archivo, versión) | HA22 | HA26 | HA32 | Observación |
|---|---|---|---|---|---|---|
| 1644 | 2026-07-03 | 1375, v1 VIGENTE | No asociado por la consulta de versionamiento | No asociado | No asociado | CANT con cobertura; sin archivos Host vinculados por la ruta examinada |
| 1377 | 2026-10-21 | 1254, v1 VIGENTE | 1136, v1 | 1141, v1 | 1142, v1 | Archivos Host presentes; sin cuentas objetivo en registros leídos |
| 5065 | 2026-11-05 | 4465, v1 VIGENTE | 4463, v1 | 4468, v1 | 4469, v1 | Tres movimientos Host objetivo, no elegibles |
| 5066 | 2026-11-06 | 4475, v1 VIGENTE | 4473, v1 | 4478, v1 | 4479, v1 | Tres movimientos Host objetivo, no elegibles |

Los nueve archivos Host de 1377, 5065 y 5066 figuraron con `estado_version=VIGENTE` y `estado_archivo=PROCESADO` en la consulta comunicada. Esto no equivale a elegibilidad de los movimientos.

## 3. Cobertura histórica CANT

La consulta histórica agrupada identificó las mismas cantidades para cada uno de los cuatro archivos CANT:

| TX | Tipo | Concepto observado en la muestra 1644 | Registros por archivo | Total en cuatro archivos |
|---|---|---|---:|---:|
| 04 | CREDITO | 017-CANJE RECIBIDO TARJETA CREDITO PAGOS | 63 | 252 |
| 08 | CREDITO | 017-ORIGINAL REEMBOLSOS CREDITO | 33 | 132 |
| 08 | DEBITO | 017-ORIGINAL REEMBOLSOS DEBITO | 51 | 204 |
| **Total** | | | **147** | **588** |

Los conceptos de la tabla fueron comprobados específicamente en el archivo 1375 de la jornada 1644; no se inspeccionaron por concepto los otros tres archivos. La repetición exacta de cantidades no demuestra independencia entre cargas.

### 3.1 Importes observados en CANT 1375, jornada 1644

| TX / Tipo | Cantidad | SUM(vl_interc) | SUM(vl_total) | IDs de detalle: mínimo–máximo |
|---|---:|---:|---:|---|
| 04 / CREDITO | 63 | 223136015.0000 | 223136015.0000 | 197–259 |
| 08 / CREDITO | 33 | 11746325.0000 | 11925235.0000 | 260–343 |
| 08 / DEBITO | 51 | 6540948.0000 | 6630805.0000 | 263–326 |
| **Total** | **147** | **241423288.0000** | **241692055.0000** | No aplicable |

Los intervalos mínimo–máximo **no son listados exhaustivos de identificadores** y pueden solaparse entre grupos; no se debe deducir de ellos duplicidad ni continuidad de los IDs. Los importes son agregados diagnósticos en las unidades almacenadas; esta consulta no acredita moneda, signo ni correspondencia contable Host.

## 4. Cobertura y elegibilidad Host

La lectura paginada de `ConciliaHostReadAdapter.read_host_normalized()` para HA22, HA26 y HA32 verificó las cuentas objetivo `299095301` y `299095302` en las jornadas 1377, 5065 y 5066.

| Jornada | Fuente | Archivo | Registros leídos | Cuenta objetivo encontrada | Línea | Debe | Haber | Normalizado | Elegible |
|---|---|---:|---:|---|---:|---:|---:|---:|---|
| 5065 | HA22 | 4463 | 29 | 299095302 | 6 | 1400.00 | 140.00 | 1260.00 | No |
| 5065 | HA26 | 4468 | 29 | 299095302 | 6 | 1400.00 | 140.00 | 1260.00 | No |
| 5065 | HA32 | 4469 | 29 | 299095302 | 6 | 1400.00 | 140.00 | 1260.00 | No |
| 5066 | HA22 | 4473 | 29 | 299095302 | 6 | 1400.00 | 140.00 | 1260.00 | No |
| 5066 | HA26 | 4478 | 29 | 299095302 | 6 | 1400.00 | 140.00 | 1260.00 | No |
| 5066 | HA32 | 4479 | 29 | 299095302 | 6 | 1400.00 | 140.00 | 1260.00 | No |
| 1377 | HA22 | 1136 | 8 | Ninguna | — | — | — | — | No evaluable |
| 1377 | HA26 | 1141 | 8 | Ninguna | — | — | — | — | No evaluable |
| 1377 | HA32 | 1142 | 8 | Ninguna | — | — | — | — | No evaluable |

**Balance del universo revisado:** 6 registros de cuentas objetivo (todos `299095302`), 0 elegibles y 0 registros encontrados de `299095301`. La ausencia se refiere a las lecturas realizadas, no a toda la base ni a otros procesos.

Los registros HA22 de 5065 y 5066 presentan `reference=SIM-005` y `concept=SINTETICO NO CERTIFICADO`. Las tres fuentes repiten los importes mostrados; esto es indicio de datos de prueba y no demuestra que las fuentes deban compensarse entre sí. Los registros HA26 y HA32 no fueron acreditados como transacciones reales por esta revisión.

## 5. Matriz de reglas y decisiones pendientes

| Regla | Referencia | Cobertura CANT histórica | Evidencia técnica | Bloqueo funcional conservado | Decisión pendiente |
|---|---|---|---|---|---|
| F2-016-02 | G58, TX 04 CREDITO | Disponible | TOTALES B equivale a cantidad; en 1644 se observaron 63 operaciones y campos monetarios separados | `CONFLICTO_UNIDAD_OPERANDO` | Acreditar operando monetario sin reinterpretar B automáticamente |
| F2-016-05 | G60, TX 08 CREDITO | Disponible | TOTALES C asociado técnicamente a SUM(vl_interc); muestra 1644: 11746325.0000 | `PENDIENTE_HOMOLOGACION_MONETARIA` | Validar operando Host, agrupación, signo, moneda y tolerancia |
| F2-016-06 | G69, TX 08 DEBITO | Disponible | TOTALES C asociado técnicamente a SUM(vl_interc); muestra 1644: 6540948.0000 | `CONFLICTO_CUENTA_HOST` | Resolver 299095301 (catálogo de fórmula) frente a 299095302 (candidata de matriz) |

Las correspondencias entre referencias G58/G60/G69 y reglas F2-016-02/05/06 son asociaciones de trabajo documentadas, **no aprobaciones de negocio**. No se asignaron `host_field`, `sign_factor` ni `tolerance`, ni se habilitó ejecución.

## 6. Hallazgos, límites y riesgos

1. Las jornadas 5065, 5066 y 1377 tienen cobertura de archivos Host y CANT; solo 5065 y 5066 muestran movimientos de cuentas objetivo en las tres fuentes Host, y ninguno es elegible.
2. La jornada 1644 ofrece conceptos e importes CANT detallados, pero la consulta de versionamiento no encontró archivos Host asociados. No debe mezclarse su importe CANT con Host de otra fecha.
3. Los registros HA22 de 5065/5066 están etiquetados como sintéticos. Repetición de valores no significa coincidencia contable.
4. `estado_version=VIGENTE` y `estado_archivo=PROCESADO` son propiedades de archivos/versiones; no sustituyen `eligible_for_matching` ni la autorización operativa de reglas.
5. La consulta histórica contó grupos por archivo y TX/tipo; no auditó duplicidades entre cargas ni la autenticidad del origen documental.
6. El diagnóstico no permite concluir que **ninguna** jornada del proyecto tenga Host elegible. El resultado se restringe a las muestras y cuentas aquí inspeccionadas.

## 7. Criterios de cierre

| Criterio | Evidencia | Resultado |
|---|---|---|
| Identificar muestras CANT TX 04/08 | Cuatro archivos CANT, 12 grupos | Cumplido |
| Identificar archivos Host de las mismas jornadas | Nueve archivos Host en 1377/5065/5066; ninguno asociado a 1644 por ruta examinada | Cumplido dentro del alcance |
| Revisar HA22, HA26 y HA32 para las cuentas objetivo | Lecturas paginadas; seis movimientos encontrados, cero elegibles | Cumplido |
| Mantener separados cobertura, homologación y autorización | Contratos INC011–INC013 y resultados históricos | Cumplido como criterio diagnóstico |
| Acreditar conciliación monetaria | Sin pares Host elegibles y con brechas funcionales abiertas | **No cumplido; fuera del cierre diagnóstico** |

**Dictamen:** INC014 se cierra como diagnóstico técnico con estado `SIN_HOST_ELEGIBLE_EN_MUESTRAS_ANALIZADAS`. No se cierra como validación de conciliación monetaria ni se autoriza el motor operativo.

## 8. Traspaso a F3-INC015

- **Decisión funcional sobre G58:** identificar si existe un importe acreditado y su origen, sin reemplazar la cantidad original de TOTALES B.
- **Homologación de G60:** documentar el campo Host exacto, signo, tolerancia, agrupación y moneda con evidencia y aprobación correspondiente.
- **Resolución de G69:** determinar la cuenta correcta mediante evidencia de negocio; no sustituir `299095301` por `299095302` automáticamente.
- **Muestras para pruebas monetarias:** obtener movimientos Host elegibles de la misma jornada que CANT, sin utilizar datos sintéticos no certificados como evidencia contable.

**Responsables de aprobación:** pendientes de designación por el proyecto; no inferidos de los registros técnicos. Hasta contar con decisiones autorizadas, `executable=False` y `certified=False`.

## 9. Control de cambios

Documento preparado a partir de las salidas de PowerShell aportadas en la conversación. No se ejecutaron consultas nuevas para redactarlo. No se modificaron F1/F2, tablas PostgreSQL, reglas operativas ni repositorio Git. El archivo requiere revisión local antes de incorporarse a `fase3/docs/`.
