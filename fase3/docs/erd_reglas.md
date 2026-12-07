# F3-INC004B.2 — ERD propuesto (no desplegado)

Fuente: contrato `RuleContract` (commit `cee044a`), DDL de propuesta `001_reglas_autorizacion.sql`; convenciones históricas de migración 039. Los nombres `recon_*` son nuevos y **no representan tablas existentes**.

```mermaid
erDiagram
 RECON_REGLA ||--o{ RECON_REGLA_VERSION : versiona
 RECON_REGLA_VERSION ||--o{ RECON_REGLA_APROBACION : recibe
 RECON_REGLA_VERSION ||--o{ RECON_REGLA_AUTORIZACION : autoriza
 RECON_REGLA_APROBACION ||--o{ RECON_REGLA_AUTORIZACION : respalda
 RECON_REGLA ||--o{ RECON_REGLA_AUDITORIA : registra
 RECON_REGLA_VERSION o|--o{ RECON_REGLA_AUDITORIA : documenta
 RECON_REGLA {
  bigint id_regla PK
  varchar codigo_regla UK
  varchar propietario_funcional
  varchar creado_por
  timestamptz fec_creacion
 }
 RECON_REGLA_VERSION {
  bigint id_version PK
  bigint id_regla FK
  int numero_version
  varchar estado_regla
  varchar fuente_host
  varchar fuente_franquicia
  numeric factor_signo
  numeric tolerancia
  char hash_contenido
  date vigente_desde
  date vigente_hasta
 }
 RECON_REGLA_APROBACION {
  bigint id_aprobacion PK
  bigint id_version FK
  varchar aprobador
  varchar decision
  varchar evidencia
  char evidencia_hash
  timestamptz fec_decision
 }
 RECON_REGLA_AUTORIZACION {
  bigint id_autorizacion PK
  bigint id_version FK
  bigint id_aprobacion FK
  varchar estado
  timestamptz fec_inicio
  timestamptz fec_revocacion
 }
 RECON_REGLA_AUDITORIA {
  bigint id_evento PK
  bigint id_regla FK
  bigint id_version FK
  varchar tipo_evento
  varchar actor
  char hash_evento
  timestamptz fec_evento
 }
```

**Cardinalidades:** cada versión pertenece a una regla; una versión puede tener varias decisiones y autorizaciones históricas, pero el índice parcial admite como máximo una autorización `ACTIVA` por versión. Una autorización referencia una aprobación de **esa misma versión** mediante FK compuesta. Cada evento pertenece a una regla y opcionalmente a una versión de la misma regla.

**Brechas:** no se impiden por SQL los solapamientos entre versiones diferentes de una regla; no se verifica identidad corporativa, autenticidad de aprobador, evidencia, integridad de cadena de eventos ni el estado `APROBADA` de la decisión al insertar una autorización. Estas validaciones quedan **PENDIENTES**; `matching_engine.py` continúa bloqueado.
