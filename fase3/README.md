# RECONCILIATION-AI-360 — Fase 3 scaffold

Scaffold aislado para iniciar implementación de Fase 3 sin modificar la línea base F1/F2.

## Incluye
- Motor determinista mínimo: diferencias, tolerancias, balance cero y match exacto.
- Guard de agentes: bloqueo de escritura financiera y cambios críticos.
- Trazabilidad: eventos con hash SHA-256.
- Orquestador base seguro para integrar agentes y herramientas.
- Pruebas unitarias mínimas.

## No incluye
- Conexiones productivas a Host/MFT/correo.
- Modelos LLM reales.
- Persistencia PostgreSQL.
- Cambios a la rama existente.
- Certificación contable.

Todos esos puntos deben integrarse después de cerrar contratos, seguridad, datos y pruebas.

## Ejecucion reproducible

Windows PowerShell:

```powershell
.\scripts\run_recon360.ps1 -Action test
.\scripts\run_recon360.ps1 -Action check
.\scripts\run_recon360.ps1 -Action demo
```

Linux/macOS:

```bash
./scripts/run_recon360.sh test
./scripts/run_recon360.sh check
./scripts/run_recon360.sh demo
```

El script solo ejecuta el scaffold local, pruebas y demostracion determinista. No conecta sistemas productivos ni modifica F1/F2.
