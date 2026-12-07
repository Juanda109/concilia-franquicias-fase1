# F3-INC004B.2 — Matriz de trazabilidad y brechas

Estado: **PROPUESTO**. Fuente: `RuleContract` commit `cee044a`; migración 039 (convenciones), migraciones 033/040 (patrones de triggers); SQL y ERD del presente paquete. Ninguna prueba contra PostgreSQL ha sido ejecutada.

| Control | Entidad / mecanismo SQL | Validación pendiente | Estado |
|---|---|---|---|
| RC-F3-001 código único | `recon_regla.codigo_regla UNIQUE` | inserción duplicada en DB aislada | Declarado |
| RC-F3-002 versión única | `uq_recon_regla_version` | duplicidad y concurrencia | Declarado |
| RC-F3-003 signo ±1 | `CHECK factor_signo IN (-1,1)` | valores inválidos | Declarado |
| RC-F3-004 tolerancia >=0 | `CHECK tolerancia >= 0` | precisión y escala monetaria | Declarado |
| RC-F3-005 vigencia coherente | `ck_recon_vigencia` | solapamiento entre versiones | Parcial |
| RC-F3-006 evidencia | `ck_recon_evidencia` y decisión | autenticidad de documento/identidad | Parcial |
| RC-F3-007 segregación | `creado_por` / `aprobador` | validación corporativa transaccional | Pendiente |
| RC-F3-008 autorización respaldada | FK compuesta aprobación-versión | comprobar decisión APROBADA, revocación y vigencia | Parcial |
| RC-F3-009 una activa por versión | índice `uq_recon_autorizacion_activa_version` | conflicto entre versiones y periodos | Parcial |
| RC-F3-010 historial protegido | triggers UPDATE/DELETE de versiones, aprobaciones y auditoría | roles, TRUNCATE, operaciones privilegiadas, revocación auditable | Parcial |

## Gates de aceptación

1. `test_rule_schema.py`: inspección estática de presencia de entidades, claves y controles. No demuestra semántica PostgreSQL.
2. PostgreSQL aislado: aplicar y revertir DDL con usuario limitado; comprobar FK, índices, triggers, concurrencia, transiciones y revocación. **No ejecutado**.
3. Seguridad: aprobar matriz de roles, autenticación corporativa, segregación y evidencia externa. **Pendiente**.
4. Reconciliación: no modificar `matching_engine.py`; permanece bloqueado el consumo de reglas APROBADAS hasta cerrar los gates.

## Riesgos abiertos

- DDL no desplegado ni auditado; nombres propuestos.
- `RuleContract` incluye `approved_by` y `approval_evidence` en su hash, mientras la propuesta física los separa; requiere especificación de canonicalización.
- No existe un mecanismo confiable implementado de autorización efectiva ni revocación auditable.
- Una aprobación almacenada no es evidencia autenticada ni una certificación contable.


## Actualizacion F3-INC004B.3

| Control | Actualizacion | Estado |
|---|---|---|
| RC-F3-004 | Tolerancia NUMERIC sin escala fija | Declarado; prueba DB pendiente |
| RC-F3-007 | Trigger comprueba creador y aprobador | Parcial; identidad no autenticada |
| RC-F3-008 | Trigger exige decision APROBADA | Bloqueo total provisional |
| RC-F3-010 | Triggers protegen historicos | Validacion DB pendiente |

### Restricciones pendientes

El trigger de autorizacion rechaza todas las inserciones
y actualizaciones, incluso cuando la decision es APROBADA.

No existe aun un flujo operativo de revocacion autorizado.

Las pruebas F3-INC004B.3 son estaticas; no demuestran
comportamiento real de PostgreSQL.
