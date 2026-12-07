# F3-INC030 — Catálogo documental de homologaciones

Base esperada: `3c194b7`. Integra en solo lectura `cargar_homologaciones()` de Fase 2.

- Exige exactamente 29 cuentas y estado `PENDIENTE_VALIDACION_MONETARIA`.
- Separa relaciones múltiples por franquicia; AMEX se conserva solo como etiqueta documental.
- No crea reglas aprobadas, no calcula importes, no activa matching ni llama a Azure OpenAI.
- No cambia base de datos, autenticación, frontend ni archivos INC021/INC022.
- La matriz CSV identifica relaciones documentadas; no acredita por sí sola autorización operativa.

Instalación: extraer ZIP en la raíz del repositorio sin sobrescribir archivos existentes.

Pruebas:

```powershell
$env:PYTHONPATH = '.;backend;tests;scripts;fase3'
.\.venv\Scripts\python.exe -m pytest fase3/tests/test_catalog_homologation_inc030.py -q --tb=short
.\.venv\Scripts\python.exe -m pytest fase3 -q --tb=short
```

Consulta documental real (sin datos monetarios):

```powershell
@'
from recon360.catalog_homologation_inc030 import build_documentary_catalog, find_account
r = build_documentary_catalog()
print('Cuentas:', r['total_accounts'])
print('Membresias:', r['franchise_memberships'])
print('VISA 259095341:', find_account('259095341', 'VISA')['status'])
'@ | .\.venv\Scripts\python.exe -
```

No ejecutar commit ni push hasta validar en el repositorio local.
