"""Detalle descriptivo: no modifica importes ni homologaciones del maestro."""


def construir_conceptos(filas, totales, depo, carta=None):
    salida = []
    vistos = set()

    def agregar(cuenta, concepto, cantidad, fuente, estado, referencia=None):
        if not cuenta or not concepto:
            return
        clave = (str(cuenta), concepto, fuente, estado, referencia)
        if clave in vistos:
            return
        vistos.add(clave)
        salida.append(dict(cuenta=str(cuenta), concepto=concepto,
                           cantidad_operaciones=cantidad, insumo=fuente,
                           estado_concepto=estado, referencia=referencia))

    for fila in filas:
        if fila['insumo'] != 'CAET/CANT':
            continue
        concepto = fila['concepto']
        claves = [concepto.strip()]
        for sufijo in (' PAGOS', ' REVERSIONES'):
            if claves[0].endswith(sufijo):
                claves.append(claves[0][:-len(sufijo)].strip())
        origen = next((t for t in totales if str(t.get('A') or '').strip() in claves), None)
        if origen is None:
            agregar(fila['cuenta'], concepto, None, 'CAET/CANT', 'CATALOGO_SIN_MOVIMIENTOS')
        else:
            fuente = '/'.join(origen.get('insumos') or []) or 'CAET/CANT'
            agregar(fila['cuenta'], origen['A'], origen.get('B'), fuente, 'ORIGEN_NO_HOMOLOGADO')

    grupos = {}
    for d in depo:
        cuenta = d.get('cuenta_host_candidata')
        concepto = d.get('concepto_persistido') or d.get('concepto')
        if not cuenta or not concepto or d.get('estado') == 'CONTROL_NO_TRANSACCIONAL':
            continue
        clave = (str(cuenta), concepto)
        grupos.setdefault(clave, []).append(d.get('cantidad'))
    for (cuenta, concepto), cantidades in grupos.items():
        cantidad = sum(cantidades) if all(type(c) is int for c in cantidades) else None
        agregar(cuenta, concepto, cantidad, 'DEPO', 'CUENTA_CANDIDATA_NO_HOMOLOGADA')

    for fila in (carta or {}).get('filas', []):
        for e in fila.get('evidencia', []):
            # La regla V5 solo aporta candidatos, no una asignacion aprobada.
            if not e.get('hoja_origen') or e.get('es_control'):
                continue
            agregar(fila.get('cuenta'), e.get('concepto'), None,
                    'CARTA_COMPENSACION', 'EVIDENCIA_CANDIDATA_NO_SUMAR',
                    str(fila.get('destino')))
    return salida
