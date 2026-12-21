"""Read effective configuration; never fall back to a static catalogue."""

def consultar_parametros(cur, id_jornada):
    if type(id_jornada) is not int or id_jornada <= 0:
        raise ValueError('Jornada invalida')
    cur.execute('''SELECT p.id_parametro,p.cuenta,p.tx_host,p.centro,p.campo_monetario,
                          p.version_parametro,p.tipo_consulta,p.dias_habiles_desde,
                          p.dias_habiles_hasta,p.requiere_referencia
                   FROM public.con_parametro_host_cuenta p
                   JOIN public.con_jornada j ON j.id_jornada=%s
                   WHERE p.activo AND p.fec_desde<=j.fecha_contable
                     AND (p.fec_hasta IS NULL OR j.fecha_contable<p.fec_hasta)
                   ORDER BY p.cuenta,p.tx_host,p.centro''',(id_jornada,))
    keys=('id_parametro','cuenta','tx_host','centro','campo_monetario','version_parametro','tipo_consulta','dias_habiles_desde','dias_habiles_hasta','requiere_referencia')
    return [dict(zip(keys,row)) for row in cur.fetchall()]
