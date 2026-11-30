from app.parsers.ha22 import HA22Parser
from app.parsers.ha26 import HA26Parser
from app.parsers.ha32 import HA32Parser
from app.parsers.caet import CAETParser
from app.parsers.cant import CANTParser
from app.parsers.depo import DEPOParser
from app.parsers.carta_compensacion import CartaCompensacionParser
from app.parsers.pmd import PMDParser
from app.parsers.mep import MEPParser
from app.parsers.vss import VSSParser
from app.parsers.iss import ISSParser
from app.parsers.pmpd1322 import PMPD1322Parser, PMPD1322RedebanParser
from app.parsers.pmrd8000 import PMRD8000Parser
PARSERS={"HA22":HA22Parser(),"HA26":HA26Parser(),"HA32":HA32Parser(),"CAET":CAETParser(),"CANT":CANTParser(),
"DEPO":DEPOParser(),"CARTA_COMPENSACION":CartaCompensacionParser(),"PMD":PMDParser(),"MEP":MEPParser(),"VSS":VSSParser(),"ISS":ISSParser(),
"PMPD1322":PMPD1322Parser(),"PMPD1322_REDEBAN":PMPD1322RedebanParser(),"PMRD8000":PMRD8000Parser()}
def get_parser(tipo):
    if tipo not in PARSERS: raise KeyError(f"Parser no implementado todavía: {tipo}")
    return PARSERS[tipo]
