import unittest
from app.services.fase2.homologacion_ds13c import analyze
class Tests(unittest.TestCase):
    def test_independent(self):
        r=dict(id_archivo=1,linea_origen=2,fecha_contable='2026-11-30',nucta='299095302',cedestin='17.',debe='10',haber='0',observ='',observ2='',descon='MANUAL')
        a=analyze([r],[],'2026-11-30','10')
        for c in ('PCR','',None): self.assertEqual(a,analyze([dict(r,clacon=c)],[],'2026-11-30','10'))
        self.assertEqual(len(a['candidatos']),1)
        self.assertEqual(len(a['movimientos']),1)
        self.assertFalse(analyze([r,dict(r,linea_origen=3)],[],'2026-11-30','10')['candidatos'])
        self.assertFalse(analyze([r],[],'2026-12-01','10')['candidatos'])
        self.assertFalse(analyze([dict(r,descon='QA SINTETICO')],[],'2026-11-30','10')['candidatos'])
