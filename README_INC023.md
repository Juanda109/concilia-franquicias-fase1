# F3-INC023 — Contrato multifuente RECON360

Paquete incremental **sin cambios en archivos existentes**. Cobertura funcional: HA22, HA26, HA32, CAET, CANT, DEPO, CARTA_COMPENSACION, PMD, MEP, VSS. CAIT excluido. La fuente VISA_SS_INTERNATIONAL puede seguir como inventario técnico/documental de otra fase, pero no se incorpora a los diez insumos funcionales.

Este paquete **no es un agente IA operativo**. Construye un contrato trazable y un adaptador de transporte inyectable para futuras llamadas autorizadas a Azure OpenAI. No realiza llamadas de red, no usa API keys, no conecta a PostgreSQL, no aprueba reglas y no calcula diferencias contables.

Instalación: extraer el ZIP en la raíz del repositorio, verificando antes que los tres archivos de destino no existan. Ejecutar en PowerShell:

```powershell
$env:PYTHONPATH = '.;backend;tests;scripts;fase3'
.\.venv\Scripts\python.exe -m pytest fase3/tests/test_agent_multisource_inc023.py -q --tb=short
.\.venv\Scripts\python.exe -m pytest fase3 -q --tb=short
```

Antes de conectar la API: confirmar permisos para Concilia, credenciales nuevas gestionadas como secretos, despliegues de chat y embeddings, versiones de API, tarifas, límites de datos y auditoría persistente. La interfaz no debe mostrar texto generado por IA hasta recibir una respuesta real y validada. El acceso FastAPI sigue bajo responsabilidad del equipo de autenticación.
