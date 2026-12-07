# F3-INC027 — Puente de evidencias a RECON360

Se añade `agent_evidence_bridge_inc027.py`, que reutiliza INC026 e INC025.

**Alcance:** referencias de movimientos reales por jornada, selección explícita de referencias para una cuenta y salida diagnóstica no certificada. No infiere la relación cuenta-movimiento: las referencias seleccionadas deben ser acreditadas por un componente autorizado aguas arriba. Por ahora **no hay tal comprobación dentro de INC027**, por lo que se bloquea toda activación de IA incluso con referencias suministradas. Una referencia explícita es selección, no homologación.

No ejecuta escrituras, no modifica la autenticación ni el frontend, no realiza llamadas externas y no altera INC021/INC022. Las pruebas emplean un adaptador simulado; no acreditan lectura real de la jornada 6961.

Instalación: extraer el ZIP en la raíz del repositorio, comprobando que los dos archivos no existan. Ejecutar:

```powershell
$env:PYTHONPATH = '.;backend;tests;scripts;fase3'
.\.venv\Scripts\python.exe -m pytest fase3/tests/test_agent_evidence_bridge_inc027.py -q
.\.venv\Scripts\python.exe -m pytest fase3 -q
```

Para habilitar IA en el futuro se necesita un repositorio que acredite la vinculación de cada evidencia con la cuenta y una autorización explícita de transferencia de datos al proveedor.
