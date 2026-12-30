# Despliegue en OKD

Esta carpeta es exclusiva para el clúster OKD (dev/QA/prod). Para pruebas
locales se sigue usando `docker-compose.yml` en la raíz del repo — no tiene
relación con lo de aquí.

Estructura tomada como referencia del proyecto `pqrs` (BBVA): una carpeta
`IaC/` separada del código de cada servicio, organizada por categoría
(`BD`, `bucket`, `backend`), con un `kustomization.yaml` por categoría y
manifiestos de un solo recurso por archivo, numerados en orden de aplicación
(`00-secret`/`00-configmap` → `01-pvc` → `02-deployment` → `03-service` →
`04-route`).

## Componentes

Cada uno es un pod independiente con su propio Deployment/Service, y se
llaman entre sí por el nombre del Service (DNS interno del clúster):

| Componente | Carpeta | Expone | Lo llaman |
|---|---|---|---|
| **front** | `frontend/co-frontend-concilia/` | `co-frontend-concilia:8080` (Route pública) | Usuario final |
| **back** | `backend/co-backend-concilia/` | `co-backend-concilia:8080` (solo interno, sin Route) | front (vía nginx `/api/`, `/health`) |
| **api de parseo** | `backend/co-api-parseo/` | `co-api-parseo:8081` | back |
| **postgres** | `BD/postgresql/` | `co-db-concilia:5432` | back (lectura/jornadas) y parseo (escritura de resultados) |
| **minio** | `bucket/` | `co-bucket-concilia:9000` (API) / `:9001` (consola) | back (sube el archivo original) y parseo (lo descarga para parsear) |

`backend/00-configmap.yaml` y `backend/00-secret-template.yaml` son
compartidos por `co-backend-concilia` y `co-api-parseo` (mismo `DATABASE_URL`,
`MINIO_*` y `PARSEO_API_URL`), por eso quedan al nivel de la categoría y no
duplicados en cada subcarpeta de servicio.

Flujo real de una carga: front → back (recibe el archivo) → back sube a
**minio** → back llama a **parseo** (`POST /parse` con la referencia de MinIO)
→ parseo descarga de minio, parsea, e inserta en **postgres** → parseo
responde a back → back responde a front.

## Autenticación Nauthilus (Secret `concilia-oidc`)

`co-backend-concilia` exige `OIDC_CLIENT_SECRET` para arrancar
(`AUTH_ENABLED=true` por defecto, ver `backend/00-configmap.yaml` para el
resto de variables no sensibles). Sin este Secret el pod queda en crash loop
(`AuthSettings()` revienta al importar `main.py`) y OpenShift nunca reemplaza
al pod/ReplicaSet anterior, así que el front sigue viendo el código viejo
aunque la imagen nueva ya esté publicada.

Crear el Secret en el namespace (no se versiona con valores reales):

```
oc create secret generic concilia-oidc \
  --from-literal=OIDC_CLIENT_ID='<client_id del client OIDC del ambiente>' \
  --from-literal=OIDC_CLIENT_SECRET='<secreto real del client OIDC>'
```

`OIDC_CLIENT_ID` cambia por ambiente (dev/QA/prod), por eso va en este Secret
y no en el ConfigMap ni en el código. Lo usan dos componentes:

- `co-backend-concilia` (vía `envFrom`): sin él no arranca.
- `co-frontend-concilia` (vía `secretKeyRef`): al arrancar el pod genera
  `config.js` con este valor más `OIDC_AUTH_ENDPOINT` y `OIDC_REDIRECT_URI`
  del ConfigMap `concilia-config` (script
  `co-frontend-concilia/docker-entrypoint.d/40-concilia-config.sh`). La imagen
  ya no trae el client_id, así que la misma imagen sirve para todos los
  ambientes. Sin la variable, el front muestra "La configuración de
  autenticación está incompleta." en vez de entrar con el client de otro
  ambiente.

`OIDC_CLIENT_SECRET` es el secreto real del client registrado en Nauthilus
para ese `client_id`. La sesión propia ya no usa una clave de firma: se
administra desde la tabla `CON_SESION_ACTIVA` en la base de datos (ver
`co-backend-concilia/README.md`), así que no hace falta ningún secreto
adicional para que las réplicas compartan sesión.

Tras crear o actualizar el Secret, forzar que el Deployment lo recoja
(un Secret nuevo no reinicia los pods que ya estaban corriendo):

```
oc rollout restart deployment/co-backend-concilia
oc rollout restart deployment/co-frontend-concilia
```

## MinIO / AIStor (Secrets `minio-secret` y `minio-license`)

`bucket/02-deployment.yaml` pasó de MinIO Community a **AIStor** (MinIO
comercial, requiere licencia). Ninguna de las dos credenciales se versiona
con valores reales — se crean directo en OKD, igual que `concilia-oidc`.

```
oc create secret generic minio-secret \
  --from-literal=MINIO_ROOT_USER='<usuario real>' \
  --from-literal=MINIO_ROOT_PASSWORD='<password real>'

oc create secret generic minio-license \
  --from-file=minio.license='<ruta al archivo .license/.jwt entregado por MinIO/AIStor>'
```

**Importante:** la contraseña y el JWT de licencia que se compartieron para
armar este cambio llegaron pegados en texto plano en una conversación (no en
un canal de secretos) — hay que tratarlos como comprometidos. No los uses
tal cual en los Secrets de arriba: generá una contraseña nueva, y si la
licencia de AIStor está atada a una cuenta/persona específica (el JWT
compartido traía un email embebido), pedí al equipo de MinIO/Subnet que
emita una licencia nueva o confirmá que esa sigue siendo válida para
reutilizarse antes de cargarla en el clúster.

Tras crear o actualizar cualquiera de los dos Secrets, igual que con
`concilia-oidc`:

```
oc rollout restart statefulset/minio
```

**Pendiente antes de aplicar `bucket/02-deployment.yaml`:** la imagen usa
`quay.io/minio/aistor/minio:latest` directo (confirmado que el pull sí
funciona para esta imagen puntual, a diferencia de `minio/minio` community) —
falta fijar un tag o digest concreto en vez de `:latest`. Si el pull llegara
a fallar por autenticación (no por timeout/DNS), puede necesitar un
`imagePullSecret` propio para quay.io en `imagePullSecrets` del StatefulSet.
Los PVCs de MinIO y PostgreSQL se reemplazaron por versiones más pequeñas
(`minio-data-v2` 10Gi, `postgresql-data-v2` 5Gi) y la CPU reservada bajó a
200m. Kubernetes no permite reducir un PVC, por eso cambian de nombre. Los
datos anteriores **no se migran**: el ambiente arranca en limpio. Ver
"Cambio de PVCs (arranque en limpio)" más abajo. Después `postgresql-data-v2`
se amplió a 20Gi: con 5Gi PostgreSQL dejaba de responder a la sonda de
liveness (probable disco lleno por las cargas diarias). Ampliar sí se puede
sin cambiar de nombre (`ceph-rbd` permite expandir el volumen).

## Cambio de PVCs (arranque en limpio)

```bash
# 1. Detener y aplicar. Los StatefulSets pasan a usar los PVCs -v2 (vacíos).
oc scale deployment/co-backend-concilia deployment/co-api-parseo --replicas=0
oc scale statefulset/postgresql statefulset/minio --replicas=0
oc delete job concilia-postgres-init --ignore-not-found   # un Job terminado no se vuelve a ejecutar
oc apply -k IaC
oc scale deployment/co-backend-concilia deployment/co-api-parseo --replicas=1

# 2. Verificar que el Job recreó las tablas y los seeds en la base nueva:
oc logs -f job/concilia-postgres-init        # debe terminar en "Listo."
```

3. Crear el bucket `concilia-fase1` en MinIO (consola por la Route de
   `bucket/04-route.yaml`, o `mc mb <alias>/concilia-fase1`). La aplicación
   no lo crea sola; sin él, las cargas de archivos fallan.

4. Borrar los PVCs viejos, que ya nadie usa. Antes, confirmar con
   `oc describe pvc <nombre>` que muestran `Used By: <none>`:

```bash
oc delete pvc postgresql-data minio-data-pvc
# y el PVC de 10G que estaba vacío, si tampoco lo usa nadie:
oc get pvc
oc delete pvc <nombre-del-pvc-vacio>
```

## Estado

Estructura lista (`kustomization.yaml` anidado por categoría,
Deployments/Services/Route de los componentes existentes, plantillas de
`Secret`), pero **sin namespace ni registry de imagen asignados todavía por
la plataforma**. Hasta tenerlos, todo lo que depende de esos datos queda
como variable `${VAR}` sin resolver.

`securityContext` en cada Deployment (`runAsNonRoot: true`, sin `runAsUser`
fijo, `allowPrivilegeEscalation: false`, `capabilities.drop: [ALL]`) sigue el
mismo patrón validado en `pqrs` para MinIO bajo la SCC `restricted` de OKD —
ya no es un riesgo sin confirmar, como se había dejado documentado
originalmente.

## Esquema de la base de datos (automático en cada despliegue)

La estructura de PostgreSQL la deja al día el initContainer `migrar-esquema`
del deployment `co-backend-concilia`, cada vez que se crea un pod: ambiente
nuevo, despliegue de una versión nueva o reinicio. Usa la misma imagen del
backend (`python -m app.core.migraciones /sql`) y los `.sql` del ConfigMap
`concilia-postgres-initdb` (`BD/postgresql/00-configmap-initdb.yaml`).

Qué hace, bajo un `pg_advisory_lock` para que las dos réplicas no migren a la vez:

1. Crea las tablas que falten (los `CREATE TABLE` del DDL consolidado).
2. Si `CON_INSUMO_ESPERADO` o los BINES de canje están vacíos, carga su seed.
3. Aplica en orden las migraciones `database/migrations/VNN__*.sql` que no estén
   en `CON_ESQUEMA_VERSION` y registra cada una con su SHA-256. En una base
   nueva las registra como `BASE`, porque el DDL consolidado ya las incluye.
4. Corre el DDL consolidado completo (índices).
5. Deja al usuario del Agente IA con `SELECT` solo sobre las tablas que lee el
   agente (ver la sección siguiente).

Si algo falla, el initContainer termina con error, el pod nuevo no arranca y
los pods anteriores siguen atendiendo. El motivo queda en
`oc logs <pod> -c migrar-esquema`.

### Al cambiar la base de datos

1. Crear `database/migrations/VNN__descripcion.sql` con el número siguiente.
   Debe ser **idempotente** (`IF NOT EXISTS`, `ON CONFLICT`, `WHERE NOT EXISTS`)
   y **compatible con la versión anterior** del backend, que sigue atendiendo
   durante el despliegue (agregar columnas o tablas, no renombrar ni borrar en
   el mismo paso).
2. Reflejar el cambio en `database/00_concilia_fase1_ddl_21_tablas.sql` (y en
   `database/ddl/`), para que un ambiente nuevo nazca igual.
3. Regenerar el ConfigMap desde la raíz del repositorio:

   ```bash
   python IaC/BD/postgresql/generar_configmap_initdb.py
   ```

   `python IaC/BD/postgresql/generar_configmap_initdb.py --check` falla si el
   ConfigMap no coincide con `database/` (lo corre el pipeline).
4. Construir la imagen del backend y subir la misma etiqueta en el contenedor
   `backend` y en el initContainer `migrar-esquema`.
5. Aplicar el ConfigMap antes que el deployment (`oc apply -k IaC/` aplica los dos).

Nunca editar una migración ya aplicada: el ejecutor no la vuelve a correr y
deja una advertencia en el log. Para corregirla, crear una migración nueva.

Verificar en el clúster:

```bash
oc logs deploy/co-backend-concilia -c migrar-esquema
oc exec deploy/co-db-concilia -- bash -c \
  'psql -U "$POSTGRESQL_USER" -d "$POSTGRESQL_DATABASE" -c "SELECT version, archivo, modo, fecha_aplicacion FROM con_esquema_version ORDER BY version"'
```

## Usuario de base de datos del Agente IA (solo lectura)

Las herramientas del Agente IA no usan el usuario del backend, que puede
escribir: se conectan con un usuario propio que la base solo deja leer
(hallazgo H-01 del informe de pruebas). Lo arman tres piezas:

- `BD/postgresql/04-configmap-start.yaml`: script que PostgreSQL ejecuta en
  cada arranque. Crea o corrige el usuario: sin superusuario, sin crear bases
  ni roles, con `default_transaction_read_only`, `statement_timeout` de 25 s y
  hasta 10 conexiones.
- El initContainer `migrar-esquema` le quita todo permiso sobre las tablas y le
  da `SELECT` solo sobre la lista `TABLAS_LECTURA` de
  `co-backend-concilia/src/app/agente/acceso_bd.py`. Se recalcula en cada
  despliegue. Las sesiones, el consumo del agente y el control de versiones del
  esquema quedan fuera.
- El contenedor `backend` arma la conexión del agente con `AGENTE_DB_USER` y
  `AGENTE_DB_PASSWORD` sobre el mismo servidor y base de `DATABASE_URL`.

Para activarlo en un ambiente, agregar las dos claves al Secret
`postgresql-secret` (no se versionan valores reales; la clave se genera aparte y
no se pega en chats ni tickets):

```bash
oc patch secret postgresql-secret --type merge -p \
  '{"stringData":{"AGENTE_DB_USER":"concilia_agente","AGENTE_DB_PASSWORD":"<clave generada>"}}'
oc apply -k IaC/                            # ConfigMap del script y deployments
oc rollout restart deploy/postgresql         # crea el usuario
oc rollout restart deploy/co-backend-concilia   # otorga permisos y usa el usuario
```

Mientras esas claves no existan, PostgreSQL y el backend arrancan igual, pero
el agente responde que no puede consultar: nunca vuelve a usar el usuario del
backend. Solo con `APP_ENV=local` (docker-compose) usa `DATABASE_URL`.

Para rotar la clave: cambiarla en el Secret y reiniciar los dos deployments.

Verificar:

```bash
oc logs deploy/postgresql | grep usuario-agente
oc logs deploy/co-backend-concilia -c migrar-esquema | grep agente
```

Si una herramienta nueva del agente lee otra tabla, agregarla a
`TABLAS_LECTURA`; sin eso la base la rechaza con permiso denegado.

## Variables pendientes de resolver

| Variable | Dónde se usa | Valor hoy |
|---|---|---|
| `OKD_NAMESPACE` | `kustomization.yaml` (namespace de todos los recursos) | Pendiente — lo asigna la plataforma |
| `IMAGE_CONCILIA_BACKEND` | `backend/co-backend-concilia/01-deployment.yaml` | Pendiente — registry Quay corporativo (`quay.apps.work.ocp.co.igrupobbva/<organización>`) |
| `IMAGE_CONCILIA_PARSEO` | `backend/co-api-parseo/01-deployment.yaml` | Pendiente — mismo registry que el backend |
| `IMAGE_CONCILIA_FRONTEND` | `frontend/co-frontend-concilia/01-deployment.yaml` | Pendiente — mismo registry que el backend |
| `DATABASE_URL` | `backend/00-secret-template.yaml` | Se construye con las credenciales de abajo: `postgresql://<POSTGRES_USER>:<POSTGRES_PASSWORD>@co-db-concilia:5432/<POSTGRES_DB>` |
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | `BD/postgresql/00-secret-template.yaml` | Pendiente — definir credenciales del ambiente |
| `MINIO_ENDPOINT` | `backend/00-configmap.yaml` | `co-bucket-concilia:9000` si se usa el MinIO de este repo (`bucket/`); endpoint real si es un MinIO corporativo externo |
| `MINIO_BUCKET` | `backend/00-configmap.yaml` | Sugerido: `concilia-fase1` |
| `MINIO_SECURE` | `backend/00-configmap.yaml` | `"false"` en HTTP interno del clúster; `"true"` si el Service de MinIO exige TLS |
| `MINIO_ACCESS_KEY`, `MINIO_SECRET_KEY` | `backend/00-secret-template.yaml` | Deben coincidir con `bucket/00-secret-template.yaml` (mismas credenciales, back/parseo como cliente) |
| `SFTP_USERNAME`, `SFTP_PASSWORD` | `backend/00-secret-template.yaml` | No bloqueante: la ingesta SFTP aún no está implementada en el código |

## Construir y publicar las imágenes

`co-backend-concilia/` y `co-api-parseo/` tienen un único **`Containerfile`** (no `Dockerfile`), multi-stage (`builder` + `runtime`): imagen base del Artifactory corporativo, usuario no root de UID fijo (`appuser`, 10001), instala con **`uv` + `pyproject.toml`/`uv.lock`** (la plataforma no permite instalar vía `pip`/`requirements.txt`). El código de cada servicio vive bajo `src/` (`src/app/...`), no en la raíz.

**Autenticación contra Artifactory**: el `Containerfile` **no recibe credenciales por build-arg**. `uv sync --frozen` espera que exista un `~/.netrc` con las credenciales de Artifactory — en el pipeline real (Kaniko, vía GitHub Actions + `platform/reusable-workflows`, como en `co-concilia-iac`) ese archivo se monta automáticamente. Esto significa que **`podman build`/`docker build` manual, por fuera del pipeline, no puede autenticar** salvo que generes tú mismo un `~/.netrc` y lo montes al build (`podman build -v ~/.netrc:/root/.netrc ...`, o el mecanismo de secret mount equivalente). Por eso, mientras no tengas eso resuelto, la vía real para construir estas imágenes es el pipeline, no tu terminal.

`uv.lock` **sí se versiona** en git en ambas carpetas (a diferencia de `pqrs`, que lo ignora) — lo exige `uv sync --frozen`: falla si el lock no existe o no coincide con `pyproject.toml`. Si agregas/cambias una dependencia, hay que correr `uv lock` de nuevo y commitear el archivo actualizado.

```bash
# Con ~/.netrc ya armado con las credenciales de Artifactory:
podman login quay.apps.work.ocp.co.igrupobbva
podman build -f co-backend-concilia/Containerfile \
  -v ~/.netrc:/root/.netrc:ro \
  -t quay.apps.work.ocp.co.igrupobbva/ccrcs-genai/co-backend-concilia:v2 co-backend-concilia/
podman push quay.apps.work.ocp.co.igrupobbva/ccrcs-genai/co-backend-concilia:v2
# repetir con co-api-parseo/Containerfile para co-api-parseo
```

`co-frontend-concilia/` sigue con `Dockerfile` (no `Containerfile`): es nginx + estáticos, no depende de paquetes Python ni de Artifactory, y en `pqrs` su equivalente (`co_pqrs_front_test`) también usa `Dockerfile` normal.

## Cómo se aplica (cuando haya namespace/registry)

```bash
# 1. Definir las variables del ambiente (dev/qa/prod), no versionarlas
export OKD_NAMESPACE=...
export IMAGE_CONCILIA_BACKEND=...
export IMAGE_CONCILIA_PARSEO=...
export IMAGE_CONCILIA_FRONTEND=...
export POSTGRES_USER=concilia
export POSTGRES_PASSWORD=...
export POSTGRES_DB=concilia
export DATABASE_URL="postgresql://${POSTGRES_USER}:${POSTGRES_PASSWORD}@co-db-concilia:5432/${POSTGRES_DB}"
export MINIO_ENDPOINT=co-bucket-concilia:9000
export MINIO_BUCKET=concilia-fase1
export MINIO_SECURE=false
export MINIO_ACCESS_KEY=concilia
export MINIO_SECRET_KEY=...
export SFTP_USERNAME=...
export SFTP_PASSWORD=...

# 2. Crear el ConfigMap del DDL/seed (paso 0, no forma parte del kustomization)
oc create configmap concilia-postgres-initdb \
  --from-file=database/00_concilia_fase1_ddl_21_tablas.sql \
  --from-file=database/22_seed_insumos_esperados.sql \
  --from-file=database/23_seed_bines_canje.sql

# 3. Construir con kustomize y resolver el resto de variables con envsubst
kubectl kustomize IaC | envsubst | oc apply -f -
```

## Verificación local (sin clúster)

`kubectl kustomize` valida que los manifiestos son válidos como YAML/kustomize,
sin necesitar un clúster real ni resolver las variables:

```bash
kubectl kustomize IaC > /dev/null && echo OK
```
