# F3-INC028 — Enlaces de cuenta sin inferencia

Implementa `link_account_evidence(diagnostic, franchise=..., account=...)` sobre el informe diagnóstico ya leído. Únicamente reconoce cuentas explícitas `fields.account` o `fields.cuenta`; no interpreta importes, conceptos, BIN, referencias ni reglas funcionales. La presencia de una misma cuenta en franquicia y Host **no autoriza matching**.

Para VISA VSS-120, que carece de campo de cuenta, se devuelve `SIN_VINCULO_FRANQUICIA_ACREDITADO` aunque HA22 registre la cuenta y el importe coincida. La homologación documental requiere una fuente aprobada distinta; este incremento no la inventa.

No realiza SQL, IA ni escrituras. Para validar en el repositorio, configurar `PYTHONPATH=.;backend;tests;scripts;fase3`, ejecutar `python -m pytest fase3/tests/test_account_link_inc028.py -q` y luego `python -m pytest fase3 -q`.

Sin commit ni push. No modifica archivos existentes.
