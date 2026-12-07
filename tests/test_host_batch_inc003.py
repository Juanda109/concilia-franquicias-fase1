from app.parsers.host_batch import parse_report

def test_multiline_signed(tmp_path):
    p=tmp_path/'HOST.MRLS7801.TXT'
    def monetary(prefix, vals):
        return prefix.ljust(38)+''.join(x.rjust(19) for x in vals)
    iva=' '*57+'0.00'.rjust(19)
    vals=['545,504,784.00','0.00','545,504,784.00','0.00','545,504,784.00']
    rows=['1 MRLS7801 PAGINA: 2',' CANJE ENVIADO DEL 02-07-2026','0A D Q U I R I E N T E V I S A',' ORIGINAL PAGOS',monetary(' '*35+'307',vals),iva,monetary('0 T O T A L',['-'+x if x!='0.00' else x for x in vals]),iva]
    p.write_bytes(b'\r\n'.join(x.ljust(133).encode() for x in rows))
    r=parse_report(p)
    assert r['detalles'][0]['cantidad']==307
    assert r['detalles'][0]['operaciones']=='545504784.00'
    assert r['totales'][0]['operaciones']=='-545504784.00'
    assert r['detalles'][0]['pagina']==2
    assert r['detalles'][0]['linea_iva']==6
    assert r['layout_detalle']=='TOTALES_Y_CONCEPTOS'
