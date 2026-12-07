# F3-INC031 - Diagnostico integrado por cuenta

Base Git esperada: `77e4acb`. Sin modificaciones a INC021/INC022, autenticacion, BD o frontend.

Se agrega `diagnose_account_journey(journey_id, franchise, account, sources, *, integrate=None, catalog_loader=None)` en `fase3/recon360/account_diagnosis_inc031.py`.

Reutiliza el catalogo INC030, lectura INC026, vinculacion INC028, clasificacion INC029 y orquestacion INC025 en modo IA deshabilitado. La lectura se realiza una sola vez. No asocia registros VSS sin campo de cuenta a una cuenta Host por igualdad de importe; no calcula diferencia ni certifica. La evidencia documental de una cuenta no acredita una regla de conciliacion.

Instalar solo los dos archivos nuevos del ZIP. Ejecutar:

```powershell
$env:PYTHONPATH = '.;backend;tests;scripts;fase3'
.\.venv\Scripts\python.exe -m pytest fase3/tests/test_account_diagnosis_inc031.py -q --tb=short
.\.venv\Scripts\python.exe -m pytest fase3 -q --tb=short
```

## Validacion real opcional de solo lectura

Con las variables DB_* ya cargadas en la misma terminal, usar la lista de archivos vigentes de la jornada 6961 que ya fue verificada. No incrustar credenciales en el script. Este ejemplo no realiza llamadas a Azure OpenAI:

```powershell
@'
from recon360.account_diagnosis_inc031 import diagnose_account_journey
sources = [('HA22',6174),('HA26',6175),('HA32',6176),('CAET',6170),('CANT',6183),('DEPO',6173),('CARTA_COMPENSACION',6172),('PMD',6177),('VSS',6180),('VISA_SS_INTERNATIONAL',6178)]
r = diagnose_account_journey(6961,'VISA','259095341',sources)
for k in ('catalog_status','direct_link_status','functional_status','evidence_count','agent_status','certified'):
    print(k, r[k])
'@ | .\.venv\Scripts\python.exe -
```

Esta validacion requiere que la jornada y archivos sigan vigentes en `concilia_test`; no se ejecuto en el entorno de construccion. `VISA_SS_INTERNATIONAL` es fuente tecnica adicional, no un undecimo insumo funcional. No se incluye MEP porque no figuraba en la lista real de esa jornada.
