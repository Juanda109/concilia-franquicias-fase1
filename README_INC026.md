# F3-INC026 — puente de evidencias reales

El puente consume `integrate_journey()` existente. No consulta directamente SQL, no hace llamadas a Azure OpenAI y no cambia las reglas ni la autenticación. `ai_context` contiene solamente referencias a evidencias y conteos; los importes y campos libres no salen por defecto.

## Validación

```powershell
$env:PYTHONPATH = '.;backend;tests;scripts;fase3'
.\.venv\Scripts\python.exe -m pytest fase3/tests/test_real_evidence_inc026.py -q --tb=short
.\.venv\Scripts\python.exe -m pytest fase3 -q --tb=short
```

## Jornada 6961 (solo lectura)

```python
from recon360.real_evidence_inc026 import build_real_evidence_context
sources = [('HA22',6174),('HA26',6175),('HA32',6176),('CAET',6170),('CANT',6183),('DEPO',6173),('CARTA_COMPENSACION',6172),('PMD',6177),('VSS',6180),('VISA_SS_INTERNATIONAL',6178)]
result = build_real_evidence_context(6961, sources)
print(result['total_records'], result['source_counts'])
```

`VISA_SS_INTERNATIONAL` es una fuente técnica adicional, no un undécimo insumo funcional. MEP no está en la muestra de esta jornada. La disponibilidad de registros no implica homologación ni conciliación. Antes de enviar contexto a un modelo se requiere autorización y evaluación de protección de datos.
