# F3-INC024 — Cliente Azure OpenAI RECON360

## Alcance

Cliente compartido para Credibanco, Redeban y Visa. Reutiliza `azure_openai_contract_inc023.py`; no modifica INC021/INC022, API ni autenticación. El transporte de red está **deshabilitado por defecto**. Las pruebas utilizan transporte inyectado, sin conexiones externas.

## Configuración

- `RECON360_AZURE_ENDPOINT`: endpoint corporativo autorizado, HTTPS.
- `RECON360_AZURE_CHAT_DEPLOYMENT`: despliegue conversacional autorizado para Concilia.
- `RECON360_AZURE_CHAT_API_VERSION`: versión compatible con ese despliegue.
- `RECON360_AZURE_EMBED_DEPLOYMENT`: despliegue de embeddings autorizado.
- `RECON360_AZURE_EMBED_API_VERSION`: versión compatible con embeddings.
- Credencial: suministrada por gestor de secretos aprobado. **No copiar la API Key del correo**.

`settings_from_env()` no lee credenciales. Para activar transporte real, el servicio de integración deberá obtener la clave de un gestor autorizado y crear `Recon360AzureClient(settings, enable_network=True, api_key=...)` únicamente tras aprobación de plataforma, seguridad y datos.

## Auditoría

Cada respuesta incluye `audit` con despliegue, propósito, tokens de entrada/salida y costo estimado o `TARIFA_NO_CONFIGURADA`. Las tarifas USD por millón de tokens se inyectan mediante `rates={'chat': ('entrada','salida'), 'embeddings': ('entrada','salida')}`. No se presupone precio. **No hay persistencia**: el consumidor debe registrar las métricas en el mecanismo corporativo autorizado antes de habilitar producción.

## Límites

- El enmascaramiento de correos y secuencias numéricas largas es una barrera adicional, **no un DLP suficiente**. Requiere clasificación de datos y revisión corporativa antes de enviar información real.
- Los resultados generados por el modelo no certifican conciliación ni autorizan escrituras.
- No implementa todavía RAG, validación de citas, agente autónomo ni endpoint por cuenta.
- Las pruebas simuladas no demuestran disponibilidad de los despliegues corporativos.
- No registrar ni mostrar prompts, respuestas ni claves en logs de auditoría.

## Instalación y pruebas

Extraer el ZIP en la raíz del repositorio, tras verificar que los archivos de destino no existen. Ejecutar:

```powershell
$env:PYTHONPATH = '.;backend;tests;scripts;fase3'
.\.venv\Scripts\python.exe -m pytest fase3/tests/test_azure_openai_client_inc024.py -q --tb=short
.\.venv\Scripts\python.exe -m pytest fase3 -q --tb=short
```

No hacer commit/push hasta validar localmente.
