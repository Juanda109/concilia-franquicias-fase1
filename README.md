# Conciliación Franquicias — Fase 1 — paquete completo para Git

Este repositorio consolida los componentes vigentes de Fase 1 en una sola raíz para Git/despliegue.

## Baseline
- 12 archivos esperados/procesables.
- CAIT fuera de Fase 1.
- 21 tablas activas: 8 transversales + 13 de resultado.
- 9 mappings prioritarios: HA22, HA26, HA32, CAET, CANT, DEPO, Carta CEI 240A, PMD y VSS (el insumo MEP se retiró: no se usa).
- PMPD1322 y PMRD8000 siguen visibles, esperados y participantes de KPI; su parser detallado se desarrolla al final.
- Orquestación funcional: Control-M Local Colombia -> Hub Linux -> SFTP puerto 22 -> MinIO/OKD.

## Componentes incluidos
Solo quedan en el repo las carpetas de los pods que se despliegan en OKD (documentación, specs y referencias de diseño se sacaron aparte):
- `co-backend-concilia/`: FastAPI (control-plane), jornadas/archivos/estados, orquesta la subida a MinIO y la llamada a `co-api-parseo/`.
- `co-api-parseo/`: FastAPI (data-plane), descarga de MinIO, parsers, repositories de resultados y escritura directa a Postgres.
- `co-frontend-concilia/`: nginx + JS, UI de carga/seguimiento; construye la imagen que corre en OKD.
- Autenticación Nauthilus OIDC: el backend valida identidad y roles GIAM, crea una cookie de sesión firmada y protege `/api/v1`; el frontend inicia el login antes de consultar datos. La configuración de OKD está en `IaC/README.md`.
- `database/`: DDL consolidado de 21 tablas, DDL individuales, migración y seed de los 12 insumos (no se despliega como pod; se usa para el paso manual de inicialización de Postgres — ver `IaC/README.md`).
- `IaC/`: manifiestos OKD (kustomize) por componente — front, back, api de parseo, postgres, minio. Ver `IaC/README.md`.

## CronJobs
Control-M Local Colombia es el orquestador funcional. No se deben crear CronJobs OKD que dupliquen calendarización, disparadores, dependencias o reintentos. Un CronJob OKD solo aplica a una tarea técnica interna explícitamente justificada.

## Antes de producción
Deben suministrarse los valores corporativos/por ambiente pendientes: API Gateway, seguridad/headers, credenciales SFTP, rutas MinIO, jobs/calendarios Control-M y variables de despliegue. No se incluyen secretos reales en Git.
