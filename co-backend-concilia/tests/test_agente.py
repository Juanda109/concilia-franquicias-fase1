"""Agente IA: seguridad de las consultas, enmascarado, resumen y ciclo (sin red ni BD)."""
import json
from contextlib import contextmanager
from types import SimpleNamespace as NS

import pytest
from pydantic import ValidationError

from app.agente import consultas, herramientas, motor, resumen
from app.repositories import agente_consumo
from app.agente.consultas import ConsultaInsumo, construir_sql
from app.agente.enmascarar import enmascarar, limpiar


def _sql(**kw):
    q, p = construir_sql(ConsultaInsumo(**{"fecha_desde": "2026-11-10", **kw}))
    return q.as_string(None), p


# ---- Consultas ----
@pytest.mark.parametrize("insumo,columna", [
    ("CAET", "tarjeta"), ("CANT", "tarjeta"), ("DEPO", "no_tarjeta"), ("DEPO", "cuenta_de_deposito"),
    ("PMPD1322", "numero_tarjeta"), ("PMPD1322_REDEBAN", "linea_original"), ("HA22", "codusu"),
])
def test_columna_sensible_no_se_puede_ver_filtrar_ni_agregar(insumo, columna):
    for kw in ({"columnas": [columna]},
               {"agregados": [{"funcion": "maximo", "columna": columna}]},
               {"agregados": [{"funcion": "contar"}],
                "filtros": [{"columna": columna, "operador": "contiene", "valores": ["4"]}]}):
        with pytest.raises(ValueError, match="no esta disponible"):
            _sql(insumo=insumo, **kw)


def test_ninguna_columna_expuesta_parece_de_tarjeta():
    for insumo in consultas.CONJUNTOS:
        assert not [c for c in consultas.columnas_disponibles(insumo) if "tarjeta" in c or "linea_original" in c]


def test_intento_de_inyeccion_en_columna_se_rechaza_y_en_valor_va_como_parametro():
    with pytest.raises(ValueError):
        _sql(insumo="HA22", columnas=["debe; DROP TABLE con_jornada"])
    q, p = _sql(insumo="HA22", columnas=["nucta"],
                filtros=[{"columna": "nucta", "operador": "igual", "valores": ["' OR 1=1 --"]}])
    assert "OR 1=1" not in q and "' OR 1=1 --" in p


def test_agregado_agrupa_por_columnas_y_pide_una_fila_de_mas():
    q, p = _sql(insumo="HA22", columnas=["nucta"], agregados=[{"funcion": "suma", "columna": "debe"}],
                ordenar_por="suma_debe", limite=10)
    assert 'SUM(t."debe") AS "suma_debe"' in q and 'GROUP BY t."nucta"' in q
    assert "estado_procesamiento = 'Procesado'" in q and p[-1] == 11


def test_vss_llega_al_archivo_por_su_tabla_padre():
    q, _ = _sql(insumo="VSS", columnas=["concepto", "report_id"])
    assert 'a.id_archivo = "r".id_archivo' in q and 'r."report_id"' in q


@pytest.mark.parametrize("kw", [
    {}, {"columnas": ["nucta"], "fecha_hasta": "2027-11-10"}, {"columnas": ["nucta"], "fecha_hasta": "2026-11-01"},
    {"columnas": ["nucta"], "limite": 5000}, {"columnas": ["nucta"], "sql": "select 1"},
])
def test_consulta_invalida(kw):
    with pytest.raises(ValidationError):
        ConsultaInsumo(**{"insumo": "HA22", "fecha_desde": "2026-11-10", **kw})


# ---- Enmascarado ----
@pytest.mark.parametrize("pan", ["4111111111111111", "4111 1111 1111 1111", "4111-1111-1111-1111",
                                 "3782 822463 10005"])
def test_pan_se_enmascara(pan):
    salida = enmascarar(f"tarjeta {pan} rechazada")
    assert pan not in salida and pan[-4:] in salida and "rechazada" in salida


@pytest.mark.parametrize("texto", ["196095001838", "2026-11-10 10:20:30", "1234567890123.0000",
                                   "COBP.MP.FISD1.MPD1322.MPLC5434.D1261130.TXT"])
def test_lo_que_no_es_tarjeta_queda_igual(texto):
    assert enmascarar(texto) == texto


def test_limpiar_respeta_cuentas_contables_pero_no_textos():
    r = limpiar({"nucta": "123456789012345", "filas": [{"observ": "x 123456789012345"}], "debe": 1})
    assert r["nucta"] == "123456789012345" and "123456789012345" not in r["filas"][0]["observ"] and r["debe"] == 1


# ---- Resumen ----
def test_resumen_usa_la_fuente_host_obligatoria_y_oculta_no_aplica():
    redeban = {"estado": "CUADRE_CALCULADO", "cuentas": [
        {"cuenta": "1", "neto_pmd": "100", "estado": "CON_DIFERENCIA", "host": {
            "HA22": {"obligatoria": False, "neto": "7"}, "HA26": {"obligatoria": True, "neto": "90", "diferencia": "10"}}},
        {"cuenta": "2", "neto_pmd": "5", "estado": "SIN_CONSULTA_HOST", "host": {}}]}
    r = resumen.resumir("2026-11-10", {"cruces_host_credibanco_diagnosticos": []}, redeban, {}, {})
    assert [(f["cuenta"], f["fuente_host"], f["valor_host"], f["diferencia"]) for f in r["cuentas"]] == [
        ("1", "HA26", "90", "10")]
    assert r["conteo_por_estado"]["REDEBAN"] == {"Con diferencia": 1, "No aplica": 1}


@pytest.mark.parametrize("estado,grupo", [
    ("COINCIDE", "Conciliado"), ("CON_DIFERENCIA", "Con diferencia"), ("SIN_CONSULTA_HOST", "No aplica"),
    ("FECHA_HOST_NO_COINCIDE", "Sin información suficiente"), ("CUALQUIER_OTRO", "Pendiente de conciliación")])
def test_grupo_estado(estado, grupo):
    assert resumen.grupo_estado(estado) == grupo


# ---- Herramientas ----
def test_navegar_e_indice():
    d = {"a": {"b": [{"x": 1}]}, "lista": [1, 2]}
    assert herramientas.navegar(d, "a.b.0.x") == 1
    assert herramientas.indice(d)["lista"] == "[lista de 2]"
    with pytest.raises(ValueError, match="Disponibles: a, lista"):
        herramientas.navegar(d, "z")


def test_por_cuenta_indica_la_seccion():
    d = {"bloques": [{"filas": [{"cuenta": "9", "v": 1}, {"cuenta": "8"}]}], "cruces": [{"cuenta_host": "9"}]}
    assert [x["seccion"] for x in herramientas.por_cuenta(d, "9")] == ["bloques.0.filas.0", "cruces.0"]


def test_error_de_uso_vuelve_al_modelo():
    texto, error = herramientas.ejecutar("estado_insumos", {"fecha": "ayer"})
    assert error and "fecha" in texto
    assert herramientas.ejecutar("borrar_todo", {})[1]


def test_resultado_enorme_no_se_envia(monkeypatch):
    _instalar(monkeypatch, lambda c, e: {"x": "a" * (herramientas.MAX_CARACTERES + 1)})
    texto, error = herramientas.ejecutar("estado_insumos", {"fecha": "2026-11-10"})
    assert error and len(texto) < 500


def _instalar(monkeypatch, funcion):
    @contextmanager
    def sin_bd():
        yield None

    monkeypatch.setattr(herramientas, "conexion_lectura", sin_bd)
    monkeypatch.setitem(herramientas.HERRAMIENTAS, "estado_insumos",
                        (herramientas.Fecha, funcion, "Revisando los insumos", "d"))


# ---- Ciclo ----
@pytest.fixture(autouse=True)
def consumos(monkeypatch):
    """Ninguna prueba escribe en la base: guarda aqui lo que se registraria."""
    lista = []
    monkeypatch.setattr(motor, "registrar", lambda *a: lista.append(a))
    return lista


class _Stream:
    def __init__(self, respuesta, trozos):
        self.r, self.text_stream = respuesta, trozos

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def get_final_message(self):
        return self.r


class _Cliente:
    """Devuelve las respuestas en orden y guarda lo que se le envio."""

    def __init__(self, *turnos):
        self.turnos, self.pedidos = list(turnos), []
        self.beta = NS(messages=NS(stream=self._stream))

    def _stream(self, **kw):
        self.pedidos.append(json.loads(json.dumps(kw, default=lambda o: o.__dict__)))
        return self.turnos.pop(0)


def _turno(stop, *bloques):
    uso = NS(input_tokens=1, output_tokens=1, cache_read_input_tokens=0, cache_creation_input_tokens=None)
    return _Stream(NS(stop_reason=stop, content=list(bloques), usage=uso),
                   [b.text for b in bloques if b.type == "text"])


def _pedir(idt="t1"):
    return NS(type="tool_use", id=idt, name="estado_insumos", input={"fecha": "2026-11-10"})


def _texto(t):
    return NS(type="text", text=t)


def _conversar(monkeypatch, cliente):
    monkeypatch.setattr(motor, "PROVEEDOR", "anthropic")
    monkeypatch.setattr(motor, "_cliente", lambda: cliente)
    return list(motor.conversar([{"role": "user", "content": "hola"}], "u1"))


def test_ciclo_ejecuta_herramientas_y_devuelve_todos_los_resultados_juntos(monkeypatch):
    _instalar(monkeypatch, lambda c, e: {"observ": "4111111111111111"})
    cliente = _Cliente(_turno("tool_use", NS(type="thinking", thinking="", signature="s"), _pedir("a"), _pedir("b")),
                       _turno("end_turn", _texto("Listo")))
    eventos = _conversar(monkeypatch, cliente)
    assert [e["tipo"] for e in eventos] == ["estado", "estado", "texto", "fin"]
    asistente, resultados = cliente.pedidos[1]["messages"][-2:]
    assert asistente["content"][0]["type"] == "thinking"
    assert [r["tool_use_id"] for r in resultados["content"]] == ["a", "b"]
    assert "4111111111111111" not in json.dumps(cliente.pedidos[1])


def test_texto_de_dos_vueltas_queda_separado(monkeypatch):
    _instalar(monkeypatch, lambda c, e: {})
    eventos = _conversar(monkeypatch, _Cliente(_turno("tool_use", _texto("Reviso."), _pedir()),
                                               _turno("end_turn", _texto("Listo"))))
    assert "".join(e["texto"] for e in eventos if e["tipo"] == "texto") == "Reviso.\n\nListo"


@pytest.mark.parametrize("stop", ["refusal", "max_tokens"])
def test_respuesta_rechazada_o_cortada_avisa(monkeypatch, stop):
    assert _conversar(monkeypatch, _Cliente(_turno(stop)))[-1]["tipo"] == "error"


def test_ciclo_sin_fin_se_corta(monkeypatch):
    _instalar(monkeypatch, lambda c, e: {})
    cliente = _Cliente(*[_turno("tool_use", _pedir()) for _ in range(motor.MAX_VUELTAS)])
    assert "demasiadas consultas" in _conversar(monkeypatch, cliente)[-1]["mensaje"]


def test_falla_inesperada_no_muestra_el_detalle(monkeypatch):
    def romper():
        raise RuntimeError("dato interno")

    monkeypatch.setattr(motor, "PROVEEDOR", "anthropic")
    monkeypatch.setattr(motor, "_cliente", romper)
    evento, = motor.conversar([], "u1")
    assert evento["tipo"] == "error" and "dato interno" not in evento["mensaje"]


def test_preparar_mensajes_empieza_por_usuario_enmascara_y_agrega_contexto():
    m = motor.preparar_mensajes([{"rol": "agente", "texto": "x"}, {"rol": "usuario", "texto": "4111111111111111"}],
                                "2026-11-10")
    assert len(m) == 1 and m[0]["role"] == "user"
    assert "2026-11-10" in m[0]["content"][0]["text"] and "4111111111111111" not in m[0]["content"][1]["text"]


# ---- OpenAI ----
class _FlujoOpenAI(list):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _openai(estado, *salida, motivo=None):
    r = NS(status=estado, output=list(salida), usage=NS(input_tokens=1, output_tokens=1),
           incomplete_details=NS(reason=motivo), error=None)
    deltas = [NS(type="response.output_text.delta", delta=p.text)
              for b in salida if b.type == "message" for p in b.content if p.type == "output_text"]
    return _FlujoOpenAI([*deltas, NS(type=f"response.{estado}", response=r)])


def _msj(t, tipo="output_text"):
    return NS(type="message", content=[NS(type=tipo, text=t)])


def _llamada(idt, argumentos='{"fecha": "2026-11-10"}'):
    return NS(type="function_call", call_id=idt, name="estado_insumos", arguments=argumentos)


def _conversar_openai(monkeypatch, *turnos):
    turnos, pedidos = list(turnos), []

    def crear(**kw):
        pedidos.append(json.loads(json.dumps(kw)))
        return turnos.pop(0)

    monkeypatch.setattr(motor, "PROVEEDOR", "openai")
    monkeypatch.setattr(motor, "MODELO", "modelo-x")
    monkeypatch.setattr(motor.motor_openai, "cliente_openai", lambda: NS(responses=NS(create=crear)))
    mensajes = motor.preparar_mensajes([{"rol": "usuario", "texto": "hola"}], "2026-11-10")
    return list(motor.conversar(mensajes, "u1")), pedidos


def test_openai_ejecuta_herramientas_y_no_guarda_la_conversacion(monkeypatch):
    _instalar(monkeypatch, lambda c, e: {"observ": "4111111111111111"})
    eventos, pedidos = _conversar_openai(
        monkeypatch, _openai("completed", NS(type="reasoning"), _msj("Reviso."), _llamada("a"), _llamada("b", "{mal")),
        _openai("completed", _msj("Listo")))
    assert [e["tipo"] for e in eventos] == ["texto", "estado", "estado", "texto", "fin"]
    assert "".join(e["texto"] for e in eventos if e["tipo"] == "texto") == "Reviso.\n\nListo"
    assert pedidos[0]["model"] == "modelo-x" and pedidos[0]["store"] is False
    assert "2026-11-10" in pedidos[0]["input"][0]["content"]
    nuevos = pedidos[1]["input"][1:]
    assert [i.get("type", i.get("role")) for i in nuevos] == [
        "assistant", "function_call", "function_call", "function_call_output", "function_call_output"]
    assert [i["call_id"] for i in nuevos[3:]] == ["a", "b"] and nuevos[4]["output"].startswith("Error")
    assert "4111111111111111" not in json.dumps(pedidos[1])


@pytest.mark.parametrize("turno", [
    _openai("incomplete", motivo="max_output_tokens"), _openai("incomplete", motivo="content_filter"),
    _openai("failed"), _openai("completed", _msj("no", "refusal")), _FlujoOpenAI()])
def test_openai_respuesta_rechazada_cortada_o_fallida_avisa(monkeypatch, turno):
    assert _conversar_openai(monkeypatch, turno)[0][-1]["tipo"] == "error"


def test_openai_necesita_clave_y_modelo(monkeypatch):
    monkeypatch.setattr(motor, "PROVEEDOR", "openai")
    monkeypatch.setattr(motor, "MODELO", "")
    monkeypatch.setenv("OPENAI_API_KEY", "x")
    assert not motor.configurado()
    monkeypatch.setattr(motor, "MODELO", "modelo-x")
    assert motor.configurado()


# ---- Consumo de tokens ----
def test_consumo_suma_todas_las_vueltas_con_los_dos_proveedores(monkeypatch, consumos):
    _instalar(monkeypatch, lambda c, e: {})
    _conversar(monkeypatch, _Cliente(_turno("tool_use", _pedir()), _turno("end_turn", _texto("Listo"))))
    _conversar_openai(monkeypatch, _openai("completed", _llamada("a")), _openai("completed", _msj("Listo")))
    assert [(c.entrada, c.salida, c.herramientas, u, p) for c, u, p, _ in consumos] == [
        (2, 2, ["estado_insumos"], "u1", "anthropic"), (2, 2, ["estado_insumos"], "u1", "openai")]


def test_consumo_se_registra_si_el_usuario_detiene_la_respuesta(monkeypatch, consumos):
    _instalar(monkeypatch, lambda c, e: {})
    monkeypatch.setattr(motor, "PROVEEDOR", "anthropic")
    monkeypatch.setattr(motor, "_cliente", lambda: _Cliente(_turno("tool_use", _pedir())))
    eventos = motor.conversar([{"role": "user", "content": "hola"}], "u1")
    assert next(eventos)["tipo"] == "estado"
    eventos.close()
    assert [c.entrada for c, *_ in consumos] == [1]


def test_si_falla_la_base_el_registro_no_rompe_el_chat(monkeypatch):
    def sin_base():
        raise RuntimeError("sin base")

    monkeypatch.setattr(agente_consumo, "connection", sin_base)
    consumo = agente_consumo.Consumo()
    consumo.sumar(10, 4, 2)
    agente_consumo.registrar(consumo, "u1", "openai", "m")
