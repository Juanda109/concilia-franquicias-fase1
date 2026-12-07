# F3-INC029 — Evaluación conservadora de homologaciones

Base esperada: commit `3a34a79`. Añade dos archivos nuevos sin modificar Fase 2 ni otros incrementos.

El módulo `evaluate_functional_links` consume el diagnóstico de RECON360 y reglas normalizadas suministradas por un catálogo externo. No existe aún un adaptador verificado que compruebe la autenticidad de las aprobaciones: incluso `status=APROBADA` y `verified_by_authority=True` permanecen sin habilitar matching. Se requiere integrar el repositorio corporativo autorizado antes de promover estados operativos.

No equipara importes, no ejecuta Azure OpenAI, no escribe PostgreSQL y no cambia autenticación. La prueba de VISA utiliza datos sintéticos para verificar el contrato; no certifica la jornada 6961.

Validación: `python -m pytest fase3/tests/test_functional_link_inc029.py -q` y `python -m pytest fase3 -q`.
