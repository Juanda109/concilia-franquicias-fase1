# F3-INC025 — Orquestador IA multifuente

Reutiliza `agent_multisource_inc023.py` y `azure_openai_client_inc024.py` sin modificar sus contratos. Admite Credibanco, Redeban y Visa, con HA22/HA26/HA32 como evidencias de Host. CAIT permanece excluido.

## Instalación

Extraer el ZIP en la raíz `concilia-v1-integracion` sin sobrescribir archivos. Configurar `PYTHONPATH=.;backend;tests;scripts;fase3` en PowerShell y ejecutar:

```powershell
.\.venv\Scripts\python.exe -m pytest fase3/tests/test_agent_orchestrator_inc025.py -q --tb=short
.\.venv\Scripts\python.exe -m pytest fase3 -q --tb=short
```

## Restricciones

Por defecto no se invoca Azure OpenAI. Se requiere cliente inyectado, `allow_ai=True` y `external_data_approved=True` (indicadores técnicos; **no** sustituyen autorización corporativa). El contexto enviado contiene solo identificadores de jornada y referencias documentales mínimas, sin cuentas, conceptos ni importes. La salida generativa es texto no confiable; no determina conciliación, homologación, diferencias ni elegibilidad. No hay RAG ni persistencia de auditoría en este incremento. No registrar prompts/respuestas en logs. La auditoría en respuesta contiene tokens y costo estimado cuando la tarifa está configurada.

**Nota:** este módulo no está conectado a API FastAPI ni frontend. No se deben activar llamadas reales hasta contar con aprobación de despliegue, datos y acceso corporativo.
