import unittest
from app.services.fase2.homologacion_ds13d import analizar
class Tests(unittest.TestCase):
    def test_match(self):
        m=dict(nucta='1',observ='PAGO COMISION',debe='10',haber='2',neto='8',id_archivo=1,linea_origen=2,estado='PENDIENTE_CLASIFICACION')
        p=dict(cuenta='1',concepto='Pago comisión',fila=5)
        for clacon in ('PCR','',None):
            self.assertEqual(analizar([dict(m,clacon=clacon)],[p])['partidas'][0]['neto'],'8')
        self.assertFalse(analizar([m],[p,p])['partidas'])
        self.assertFalse(analizar([m,m],[p])['partidas'])
        self.assertFalse(analizar([dict(m,observ='')],[p])['partidas'])
        self.assertFalse(analizar([m],[dict(p,cuenta='2')])['partidas'])
