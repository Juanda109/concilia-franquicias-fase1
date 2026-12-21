from app.repositories.database import connection
from app.repositories.parametrizacion_host import consultar_parametros
from app.services.fase2.monetario_parametrizado_v3 import calcular

def consultar(id_jornada):
    with connection() as conn:
        with conn.cursor() as cur:
            cur.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
            parametros=consultar_parametros(cur,id_jornada)
            cur.execute('''SELECT h.id_host_resultado,h.cuenta,h.tx_host,h.centro,h.valor_debe,h.valor_haber,h.valor_saldo
                FROM public.con_host_resultado h JOIN public.con_jornada j ON j.id_jornada=%s
                WHERE h.fecha_contable=j.fecha_contable AND EXISTS (
                    SELECT 1 FROM public.con_insumo_esperado i JOIN public.con_archivo_carga a ON a.id_archivo=i.id_archivo
                    WHERE i.id_jornada=j.id_jornada AND i.id_archivo=h.id_archivo AND i.tipo_insumo=h.tx_host
                    AND i.estado='PROCESADO' AND a.estado='PROCESADO' AND a.tipo_archivo=h.tx_host)
                AND EXISTS (SELECT 1 FROM public.con_parametro_host_cuenta p WHERE p.activo
                    AND p.cuenta=trim(h.cuenta) AND p.tx_host=h.tx_host AND p.fec_desde<=j.fecha_contable
                    AND (p.fec_hasta IS NULL OR j.fecha_contable<p.fec_hasta))''',(id_jornada,))
            keys=('id_host_resultado','cuenta','tx_host','centro','valor_debe','valor_haber','valor_saldo')
            filas=[dict(zip(keys,r)) for r in cur.fetchall()]
            cuentas=calcular(parametros,filas)
            from app.services.fase2.comparacion_parametrizada_v4 import consultar as consultar_cruces
            cruces=consultar_cruces(cur,id_jornada,cuentas)
    return dict(id_jornada=id_jornada,certificado=False,cuentas=cuentas,cruces_franquicia=cruces)
