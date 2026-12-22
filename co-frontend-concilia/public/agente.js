// ---- Agente IA: chat sobre los insumos y la conciliación ----
// Usa API, el, esc, apiFetch y jornadaActual de app.js. La conversación vive
// solo en esta página: no se guarda y se pierde al recargar.
const CHAT_EJEMPLOS = [
  '¿Qué insumos faltan o tienen error en esta jornada?',
  '¿Qué cuentas tienen diferencia y por cuánto?',
  '¿Cómo funciona la conciliación de Redeban?',
];
const CHAT_MAX_MENSAJES = 20; // los más recientes que se mandan al backend
const CHAT_ERRORES = {
  AGENTE_NO_CONFIGURADO: 'El Agente IA no está configurado en este ambiente: falta la credencial del modelo.',
  AGENTE_OCUPADO: 'El agente está atendiendo otras preguntas. Intenta de nuevo en un momento.',
  PREGUNTA_DEMASIADO_LARGA: 'La pregunta supera los 4.000 caracteres.',
};

let chatHistorial = []; // [{rol: 'usuario'|'agente', texto}]
let chatControl = null; // AbortController de la respuesta en curso

// --- Markdown mínimo. Siempre se escapa primero: nada del modelo llega como HTML. ---
function mdLinea(texto) {
  return esc(texto)
    .replace(/`([^`]+)`/g, '<code>$1</code>')
    .replace(/\*\*(.+?)\*\*/g, '<b>$1</b>');
}

function mdTabla(filas) {
  const celdas = (f) => f.trim().replace(/^\||\|$/g, '').split('|').map((c) => c.trim());
  const alineacion = celdas(filas[1]).map((c) => c.endsWith(':'));
  const fila = (f, etiqueta) => `<tr>${celdas(f).map((c, i) => `<${etiqueta}${alineacion[i] ? ' class="num"' : ''}>${mdLinea(c)}</${etiqueta}>`).join('')}</tr>`;
  return `<div class="chatTabla"><table><thead>${fila(filas[0], 'th')}</thead><tbody>${filas.slice(2).map((f) => fila(f, 'td')).join('')}</tbody></table></div>`;
}

function mdHtml(texto) {
  const lineas = texto.split('\n');
  const html = [];
  let i = 0;
  const tomar = (re) => { const t = []; while (i < lineas.length && re.test(lineas[i])) t.push(lineas[i++]); return t; };
  while (i < lineas.length) {
    const l = lineas[i];
    if (!l.trim()) { i += 1; continue; }
    if (/^\s*```/.test(l)) {
      i += 1;
      const codigo = [];
      while (i < lineas.length && !/^\s*```/.test(lineas[i])) codigo.push(lineas[i++]);
      i += 1;
      html.push(`<pre>${esc(codigo.join('\n'))}</pre>`);
    } else if (/^\s*\|/.test(l) && /^\s*\|[\s:|-]+$/.test(lineas[i + 1] || '')) {
      html.push(mdTabla(tomar(/^\s*\|/)));
    } else if (/^#{1,6}\s/.test(l)) {
      html.push(`<h4>${mdLinea(l.replace(/^#+\s*/, ''))}</h4>`);
      i += 1;
    } else if (/^\s*[-*]\s+/.test(l)) {
      html.push(`<ul>${tomar(/^\s*[-*]\s+/).map((x) => `<li>${mdLinea(x.replace(/^\s*[-*]\s+/, ''))}</li>`).join('')}</ul>`);
    } else if (/^\s*\d+[.)]\s+/.test(l)) {
      html.push(`<ol start="${parseInt(l, 10)}">${tomar(/^\s*\d+[.)]\s+/).map((x) => `<li>${mdLinea(x.replace(/^\s*\d+[.)]\s+/, ''))}</li>`).join('')}</ol>`);
    } else {
      const parrafo = [l];
      i += 1;
      while (i < lineas.length && lineas[i].trim() && !/^\s*(\||[-*]\s|\d+[.)]\s|#{1,6}\s|```)/.test(lineas[i])) parrafo.push(lineas[i++]);
      html.push(`<p>${parrafo.map(mdLinea).join('<br>')}</p>`);
    }
  }
  return html.join('');
}

// --- Pantalla ---
function chatBurbuja(clase, texto) {
  el('chatMensajes').querySelector('.chatVacio')?.remove();
  const div = document.createElement('div');
  div.className = `chatMsg ${clase}`;
  if (clase === 'agente') div.innerHTML = mdHtml(texto);
  else div.textContent = texto;
  el('chatMensajes').append(div);
  chatAlFinal(true);
  return div;
}

// Solo sigue el texto si el usuario ya estaba abajo: no le quita lo que lee.
function chatAlFinal(forzar) {
  const caja = el('chatMensajes');
  if (forzar || caja.scrollHeight - caja.scrollTop - caja.clientHeight < 90) caja.scrollTop = caja.scrollHeight;
}

function chatPintarVacio() {
  el('chatMensajes').innerHTML = `<div class="chatVacio"><b>¿Qué quieres revisar?</b>${CHAT_EJEMPLOS
    .map((p) => `<button type="button" class="btn chatEjemplo">${esc(p)}</button>`).join('')}</div>`;
}

function entrarAlAgente() {
  if (!chatHistorial.length && !chatControl) {
    chatPintarVacio();
    void chatRevisarConfiguracion();
  }
  el('chatTexto').focus();
}

async function chatRevisarConfiguracion() {
  try {
    const r = await apiFetch(`${API}/agente/estado`);
    if (r.ok && !(await r.json()).configurado) el('chatEstado').textContent = CHAT_ERRORES.AGENTE_NO_CONFIGURADO;
  } catch { /* sin backend: el error sale al preguntar */ }
}

function nuevaConversacion() {
  chatControl?.abort();
  chatHistorial = [];
  el('chatEstado').textContent = '';
  chatPintarVacio();
}

// --- Conversación ---
async function chatMensajeDeError(r) {
  try {
    const { detail } = await r.json();
    if (CHAT_ERRORES[detail]) return CHAT_ERRORES[detail];
  } catch { /* sin cuerpo JSON */ }
  return `No se pudo consultar al agente (HTTP ${r.status}).`;
}

async function chatLeerEventos(r, alRecibir) {
  const lector = r.body.getReader();
  const decodificador = new TextDecoder();
  let pendiente = '';
  for (;;) {
    const { done, value } = await lector.read();
    if (done) return;
    pendiente += decodificador.decode(value, { stream: true });
    const lineas = pendiente.split('\n');
    pendiente = lineas.pop();
    for (const l of lineas) if (l) alRecibir(JSON.parse(l));
  }
}

// Una consulta a POST /agente/chat (NDJSON). La comparten el chat de "Agente IA"
// y el agente integral de Conciliación; cada uno pinta la respuesta a su manera.
async function consultarAgente(historial, fechaContable, signal, al) {
  let respuesta = '';
  let error = null;
  let terminado = false;
  try {
    const r = await apiFetch(`${API}/agente/chat`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ mensajes: historial.slice(-CHAT_MAX_MENSAJES), fechaContable }),
      signal,
    });
    if (!r.ok) {
      error = await chatMensajeDeError(r);
    } else {
      await chatLeerEventos(r, (ev) => {
        if (ev.tipo === 'texto') {
          respuesta += ev.texto;
          al.texto(respuesta);
        } else if (ev.tipo === 'estado') {
          al.estado(ev.texto);
        } else if (ev.tipo === 'error') {
          error = ev.mensaje;
        } else if (ev.tipo === 'fin') {
          terminado = true;
        }
      });
      if (!terminado && !error) error = 'La respuesta se interrumpió. Intenta de nuevo.';
    }
  } catch {
    if (!signal.aborted) error = 'Se perdió la conexión con el agente. Intenta de nuevo.';
  }
  return { respuesta, error };
}

async function preguntarAgente(pregunta) {
  const texto = pregunta.trim();
  if (!texto) return;
  if (chatControl) { toast('Espera a que el agente termine de responder.', true); return; }
  const control = new AbortController();
  chatControl = control;
  el('chatEnviar').hidden = true;
  el('chatDetener').hidden = false;
  const historial = chatHistorial; // "Nueva conversación" cambia el arreglo: esta respuesta ya no cuenta
  historial.push({ rol: 'usuario', texto });
  chatBurbuja('usuario', texto);
  el('chatEstado').textContent = 'Pensando…';

  let burbuja = null;
  const { respuesta, error } = await consultarAgente(historial, jornadaActual?.fechaContable ?? null, control.signal, {
    texto: (acumulado) => {
      burbuja ??= chatBurbuja('agente', '');
      burbuja.innerHTML = mdHtml(acumulado);
      el('chatEstado').textContent = '';
      chatAlFinal(false);
    },
    estado: (t) => { el('chatEstado').textContent = t; },
  });
  if (chatControl === control) chatControl = null;
  if (!chatControl) {
    el('chatEnviar').hidden = false;
    el('chatDetener').hidden = true;
  }
  if (!el('consumoPanel').hidden) void consumoCargar();
  if (historial !== chatHistorial) return;
  el('chatEstado').textContent = control.signal.aborted ? 'Respuesta detenida.' : '';
  if (error) chatBurbuja('error', error);
  // Una pregunta sin respuesta no se reenvía en los turnos siguientes.
  if (respuesta) historial.push({ rol: 'agente', texto: respuesta });
  else historial.pop();
}

function chatEnviarFormulario() {
  const caja = el('chatTexto');
  if (chatControl || !caja.value.trim()) return;
  const texto = caja.value;
  caja.value = '';
  void preguntarAgente(texto);
}

// --- Consumo de tokens ---
const nTokens = (v) => Number(v).toLocaleString('es-CO');
const fechaCorta = (iso) => `${iso.slice(8, 10)}/${iso.slice(5, 7)}`;
let consumoPedido = 0; // solo se pinta la última solicitud

function consumoHtml(d) {
  const t = d.total;
  if (!t.respuestas) return '<p class="muted">No hay consumo registrado en este periodo.</p>';
  const tarjeta = (titulo, valor, nota) => `<div class="kpi"><small>${titulo}</small><strong>${nTokens(valor)}</strong><span class="muted">${nota}</span></div>`;
  const maximo = Math.max(...d.porDia.map((x) => x.total));
  const filas = (lista, nombre) => lista.map((x) => `<tr><td>${esc(nombre(x))}</td>${['respuestas', 'entrada', 'cache', 'salida', 'total']
    .map((k) => `<td class="num">${nTokens(x[k])}</td>`).join('')}</tr>`).join('');
  const tabla = (titulo, cuerpo) => `<div class="consumoTabla"><table><thead><tr><th>${titulo}</th><th class="num">Respuestas</th><th class="num">Entrada</th><th class="num">De ella, en caché</th><th class="num">Salida</th><th class="num">Total</th></tr></thead><tbody>${cuerpo}</tbody></table></div>`;
  const grafico = d.porDia.length < 2 ? '' : `
    <h4>Tokens por día</h4>
    <div class="consumoGrafico"><span class="consumoMax">${nTokens(maximo)}</span>
      <div class="consumoBarras">${d.porDia.map((x) => {
    const texto = `${fechaCorta(x.fecha)}: ${nTokens(x.total)} tokens, ${nTokens(x.respuestas)} respuestas`;
    return `<div class="consumoDia" data-texto="${esc(texto)}"><i style="height:${x.total ? Math.max(2, (x.total / maximo) * 100) : 0}%"></i></div>`;
  }).join('')}</div>
      <div class="consumoEje"><span>${fechaCorta(d.porDia[0].fecha)}</span><span id="consumoLectura"></span><span>${fechaCorta(d.porDia.at(-1).fecha)}</span></div>
    </div>`;
  return `<div class="kpis">
      ${tarjeta('Total de tokens', t.total, 'entrada + salida')}
      ${tarjeta('Entrada', t.entrada, `${nTokens(t.cache)} en caché`)}
      ${tarjeta('Salida', t.salida, 'lo que escribe el modelo')}
      ${tarjeta('Respuestas', t.respuestas, `${nTokens(Math.round(t.total / t.respuestas))} tokens en promedio`)}
    </div>${grafico}
    <h4>Por modelo</h4>${tabla('Modelo', filas(d.porModelo, (x) => x.modelo))}
    ${d.porDia.length < 2 ? '' : `<details><summary>Ver la tabla por día</summary>${tabla('Día', filas(d.porDia.filter((x) => x.respuestas).reverse(), (x) => x.fecha.split('-').reverse().join('/')))}</details>`}
    <p class="chatNota">Incluye a todos los usuarios. Una respuesta detenida puede contar menos tokens de los que cobra el proveedor.</p>`;
}

async function consumoCargar() {
  const pedido = ++consumoPedido;
  const abierto = el('consumoContenido').querySelector('details')?.open;
  let html;
  try {
    const r = await apiFetch(`${API}/agente/consumo?dias=${el('consumoDias').value}`);
    if (r.ok) html = consumoHtml(await r.json());
    else {
      const { detail } = await r.json().catch(() => ({}));
      html = `<p class="muted">${detail === 'CONSUMO_SIN_TABLA'
        ? 'Aún no se guarda el consumo en este ambiente: falta aplicar la migración V62 en la base de datos.'
        : `No se pudo consultar el consumo (HTTP ${r.status}).`}</p>`;
    }
  } catch {
    html = '<p class="muted">No se pudo consultar el consumo. Revisa la conexión.</p>';
  }
  if (pedido !== consumoPedido) return;
  el('consumoContenido').innerHTML = html;
  const detalle = el('consumoContenido').querySelector('details');
  if (detalle && abierto) detalle.open = true;
}

el('consumoAbrir').addEventListener('click', () => {
  const panel = el('consumoPanel');
  panel.hidden = !panel.hidden;
  el('consumoAbrir').setAttribute('aria-expanded', String(!panel.hidden));
  el('consumoAbrir').textContent = panel.hidden ? 'Ver consumo de tokens' : 'Ocultar consumo';
  if (!panel.hidden) void consumoCargar();
});
el('consumoDias').addEventListener('change', () => void consumoCargar());
el('consumoContenido').addEventListener('mouseover', (e) => {
  const lectura = el('consumoLectura');
  if (lectura) lectura.textContent = e.target.closest('.consumoDia')?.dataset.texto ?? '';
});

el('chatForm').addEventListener('submit', (e) => { e.preventDefault(); chatEnviarFormulario(); });
el('chatTexto').addEventListener('keydown', (e) => {
  if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); chatEnviarFormulario(); }
});
el('chatDetener').addEventListener('click', () => chatControl?.abort());
el('chatNueva').addEventListener('click', nuevaConversacion);
el('chatMensajes').addEventListener('click', (e) => {
  const ejemplo = e.target.closest('.chatEjemplo');
  if (ejemplo) void preguntarAgente(ejemplo.textContent);
});
el('logoutButton').addEventListener('click', nuevaConversacion);

// ---- Agente integral de conciliación (vista Plantilla Maestra) ----
// Panel de la rama feature/concilia-exportacion-unificada ("Asistencia para la
// conciliación"), conectado al mismo agente de /agente/chat: un modelo real con
// herramientas de solo lectura. Se le pasa el alcance elegido con las partidas
// que el analista ve en pantalla; el agente puede consultar Host e insumos por su
// cuenta. No hay modo sintético: la rama lo resolvía con datos ficticios.
// La conversación y la revisión del analista viven solo en esta página.
const INTEGRAL_PREGUNTAS = {
  jornada: ['¿Por qué no cuadra la conciliación?', '¿Qué cuentas presentan diferencias?', '¿Qué evidencias faltan?', '¿Qué debo revisar para cerrar la jornada?'],
  bloque: ['¿Qué explica el total de este canje?', '¿Qué filas no tienen fuente o faltan por digitar?', '¿Qué cuentas presentan diferencias?'],
  cuenta: ['¿Por qué cuadra o no esta cuenta?', '¿Qué movimientos Host y franquicia sustentan el saldo?', '¿Qué reglas y evidencias faltan?'],
  concepto: ['¿Cómo se calculó este concepto?', '¿Qué registros sustentan el importe?'],
};
const INTEGRAL_MAX_CONTEXTO = 3900; // el backend acepta hasta 4.000 caracteres en la pregunta
const INTEGRAL_MAX_PARTIDAS = 60;

const integral = { jornada: null, alcance: 'jornada', filtro: '', mensajes: [], historial: [], control: null, abierto: false };

function integralReiniciarSiCambioJornada() {
  if (integral.jornada === idJornadaConciliacion) return;
  integral.control?.abort();
  Object.assign(integral, { jornada: idJornadaConciliacion, mensajes: [], historial: [], control: null });
}

function integralOpcionesBloque() {
  return segmentosPlantilla(filasPlantillaActual).filter((s) => s.tipo === 'bloque')
    .map((s, i) => `<option value="${esc(s.t.clave)}"${integral.filtro === s.t.clave ? ' selected' : ''}>${String(i + 1).padStart(2, '0')} · ${esc(tituloBloquePlantilla(s.t))}</option>`).join('');
}

function integralPanelHtml() {
  integralReiniciarSiCambioJornada();
  const a = integral.alcance;
  const filtro = a === 'bloque'
    ? `<select id="integralFiltroBloque" class="select" onchange="integralCambiarFiltro(this.value)">${integralOpcionesBloque()}</select>`
    : `<input id="integralFiltro" class="search" maxlength="100" autocomplete="off" ${a === 'jornada' ? 'disabled' : ''}
        placeholder="${a === 'cuenta' ? 'Ej. 299095302' : a === 'concepto' ? 'Ej. devolucion ventas' : 'Toda la jornada'}"
        value="${a === 'jornada' ? '' : esc(integral.filtro)}" oninput="integralCambiarFiltro(this.value)">`;
  return `<details class="iaPanel" id="conciliaIntegral"${integral.abierto ? ' open' : ''} ontoggle="integral.abierto=this.open">
    <summary class="iaPanelHead"><span class="iaMarca" aria-hidden="true">✦</span>
      <span><span class="iaKicker">Asistencia para la conciliación</span><span class="iaTitulo">Agente integral de conciliación</span></span></summary>
    <div class="iaPanelBody">
      <div class="iaControles">
        <label class="campoFiltro"><span>Alcance</span><select id="integralAlcance" class="select" onchange="integralCambiarAlcance(this.value)">
          ${[['jornada', 'Jornada completa'], ['bloque', 'Bloque de plantilla'], ['cuenta', 'Cuenta'], ['concepto', 'Concepto']]
    .map(([v, t]) => `<option value="${v}"${a === v ? ' selected' : ''}>${t}</option>`).join('')}
        </select></label>
        <label class="campoFiltro"><span>Filtro</span>${filtro}</label>
      </div>
      <div class="iaConversacion">
        <div id="integralLog" class="iaLog" role="log" aria-live="polite">${integralLogHtml()}</div>
        <div class="iaSugerencias" id="integralSugerencias">${(INTEGRAL_PREGUNTAS[a] || []).map((q) => `<button type="button" class="btn" onclick="integralPreguntar(this.textContent)">${esc(q)}</button>`).join('')}</div>
        <form class="iaForm" onsubmit="event.preventDefault(); integralEnviar()">
          <input id="integralPregunta" class="search" maxlength="500" autocomplete="off" placeholder="Pregunta sobre la conciliación…" aria-label="Pregunta sobre la conciliación">
          <button type="submit" class="btn primary" id="integralEnviarBtn"${integral.control ? ' hidden' : ''}>Enviar</button>
          <button type="button" class="btn" id="integralDetenerBtn" onclick="integral.control?.abort()"${integral.control ? '' : ' hidden'}>Detener</button>
          <button type="button" class="btn" onclick="integralNueva()">Nueva conversación</button>
        </form>
        <div id="integralEstado" class="chatEstado" role="status" aria-live="polite"></div>
      </div>
      <p class="iaMeta">Usa el Agente IA con los datos de la jornada ${esc(fechaConciliacion || '—')}: consulta, pero no modifica, no certifica ni contabiliza. Puede equivocarse: verifica las cifras. No escribas números de tarjeta.</p>
    </div>
  </details>`;
}

function integralLogHtml() {
  if (!integral.mensajes.length) {
    return '<p class="iaVacio">Elige el alcance y haz una pregunta. El agente recibe las partidas de la Plantilla Maestra que ves en pantalla y puede consultar Host e insumos de la jornada.</p>';
  }
  return integral.mensajes.map((m, i) => {
    if (m.rol === 'usuario') return `<div class="chatMsg usuario">${esc(m.texto)}</div>`;
    if (m.rol === 'error') return `<div class="chatMsg error">${esc(m.texto)}</div>`;
    if (m.rol === 'revision') return `<div class="iaRevisionHecha"><b>${esc(m.titulo)}</b>${m.texto ? `: ${esc(m.texto)}` : ''} <small class="muted">· Solo esta sesión; no contabiliza ni certifica.</small></div>`;
    const partidas = m.partidas?.length ? `<details class="iaPartidas"><summary>Partidas del alcance (${m.total})${m.enviadas < m.total ? ` · ${m.enviadas} van en la pregunta; el resto lo consulta el agente` : ''}${m.total > m.partidas.length ? ` · se muestran ${m.partidas.length}` : ''}</summary>
      <div class="tableScroll"><table class="reconTable"><thead><tr><th>Fila</th><th>Cuenta</th><th>Concepto</th><th>Débito</th><th>Crédito</th><th>Fuente</th></tr></thead><tbody>
      ${m.partidas.map((f) => `<tr><td class="num">${f.fila}</td><td>${esc(f.cuenta || '')}</td><td>${esc(f.concepto || '')}</td><td class="num">${f.fuente == null ? '—' : money(f.debito)}</td><td class="num">${f.fuente == null ? '—' : money(f.credito)}</td><td>${esc(f.fuente || 'Sin fuente')}</td></tr>`).join('')}
      </tbody></table></div><p class="muted">—: sin fuente automática (no es cero). No sumar fuentes independientes.</p></details>` : '';
    const revision = m.terminado && !m.revisado ? `<div class="iaRevision" data-i="${i}">
        <b>Revisión del analista</b>
        <textarea rows="2" maxlength="1000" placeholder="Justificación, hipótesis alternativa y evidencia"></textarea>
        <div class="actionbar" style="margin-top:6px">
          <button type="button" class="btn" onclick="integralRevisar(${i}, 'Análisis aceptado')">Aceptar análisis</button>
          <button type="button" class="btn" onclick="integralRevisar(${i}, 'Análisis rechazado', true)">Rechazar análisis</button>
          <button type="button" class="btn" onclick="integralRevisar(${i}, 'Hipótesis propuesta por el analista', true)">Proponer hipótesis</button>
        </div><small class="muted" data-aviso></small></div>` : '';
    return `<div class="chatMsg agente" data-integral-msg="${i}">${mdHtml(m.texto || '')}</div>${partidas}${revision}`;
  }).join('');
}

function integralPintar() {
  const log = el('integralLog');
  if (!log) return;
  log.innerHTML = integralLogHtml();
  log.scrollTop = log.scrollHeight;
}

function integralCambiarAlcance(alcance) {
  integral.alcance = alcance;
  integral.filtro = alcance === 'bloque' ? (segmentosPlantilla(filasPlantillaActual).find((s) => s.tipo === 'bloque')?.t.clave || '') : '';
  const panel = el('conciliaIntegral');
  if (panel) panel.outerHTML = integralPanelHtml();
}

function integralCambiarFiltro(valor) { integral.filtro = String(valor || ''); }

// Partidas de la Plantilla Maestra (ya calculada en pantalla) dentro del alcance.
function integralPartidas() {
  const filas = filasPlantillaActual || [];
  const a = integral.alcance;
  const f = integral.filtro.trim();
  if (a === 'bloque') {
    const bloques = segmentosPlantilla(filas).filter((s) => s.tipo === 'bloque');
    const k = bloques.findIndex((s) => s.t.clave === f);
    const seg = bloques[k];
    return seg ? { partidas: seg.filas.filter((x) => x.tipo === 'linea'), seg, texto: `bloque ${String(k + 1).padStart(2, '0')} ${tituloBloquePlantilla(seg.t)} (filas ${seg.t.desde}-${seg.t.hasta})` } : { partidas: [], texto: 'bloque no encontrado' };
  }
  const lineas = filas.filter((x) => x.tipo === 'linea');
  if (a === 'cuenta') {
    const d = f.replace(/[\s.\-]/g, '');
    return { partidas: d ? lineas.filter((x) => String(x.cuenta || '').includes(d)) : [], texto: `cuenta ${d || '(sin cuenta)'}` };
  }
  if (a === 'concepto') {
    const t = normConceptoPlantilla(f);
    return { partidas: t ? lineas.filter((x) => normConceptoPlantilla(x.concepto).includes(t)) : [], texto: `concepto "${f}"` };
  }
  return { partidas: [], texto: 'jornada completa' };
}

function integralContexto(pregunta, alcance) {
  const filas = filasPlantillaActual || [];
  const n = (v) => (v == null ? '—' : String(Math.round(Number(v) * 100) / 100));
  const total = filas.find((x) => x.tipo === 'total') || {};
  const dif = filas.find((x) => x.tipo === 'diferencia') || {};
  const controles = ultimoCierreCredibanco?.plantilla_maestra?.controles || {};
  const bloques = segmentosPlantilla(filas).filter((s) => s.tipo === 'bloque').map((s, i) => {
    const v = VALIDACION_BLOQUE_PLANTILLA[s.t.clave];
    const c = v && controles[v.codigo];
    return `${String(i + 1).padStart(2, '0')} ${tituloBloquePlantilla(s.t)} filas ${s.t.desde}-${s.t.hasta}: D=${n(s.subtotal?.debito)} C=${n(s.subtotal?.credito)}${c ? ` · ${v.texto}=${n(c.valor)}` : ''}${s.t.porDigitar ? ` · ${s.t.porDigitar} por digitar` : ''}`;
  });
  const cab = [
    `Análisis integral de la Plantilla Maestra Credibanco (hoja VISA) de la jornada ${fechaConciliacion} (id ${idJornadaConciliacion}).`,
    `Alcance: ${alcance.texto}.`,
    `Pregunta del analista: ${pregunta}`,
    'Responde en español y breve: causa probable, qué evidencia la sustenta (usa tus herramientas para consultar Host, insumos y el detalle de conciliación cuando haga falta) y qué falta para cerrar. "—" es sin fuente, no cero. No sumes fuentes independientes, no certifiques ni contabilices.',
    `Totales en pantalla: F201=${n(total.debito)} G201=${n(total.credito)} F202 (diferencia)=${n(dif.diferencia)}.`,
    'Bloques:', ...bloques,
  ].join('\n');
  const lineas = alcance.partidas.map((f) => `F${f.fila} ${f.cuenta || ''} ${f.concepto || ''} D=${f.fuente == null ? '—' : n(f.debito)} C=${f.fuente == null ? '—' : n(f.credito)} fuente=${f.fuente || 'sin fuente'}${f.capturable && f.fuente !== 'MANUAL' ? ' (por digitar)' : ''}`);
  let texto = cab;
  let usadas = 0;
  if (lineas.length) {
    texto += '\nPartidas del alcance:';
    for (const l of lineas) {
      if (texto.length + l.length + 60 > INTEGRAL_MAX_CONTEXTO) break;
      texto += `\n${l}`;
      usadas += 1;
    }
    if (usadas < lineas.length) texto += `\n(… ${lineas.length - usadas} partidas más no caben; consúltalas con tus herramientas)`;
  }
  return { texto: texto.slice(0, INTEGRAL_MAX_CONTEXTO), usadas };
}

function integralPreguntar(texto) {
  const inp = el('integralPregunta');
  if (inp) inp.value = texto;
  integralEnviar();
}

async function integralEnviar() {
  const inp = el('integralPregunta');
  const pregunta = (inp?.value || '').trim();
  if (!pregunta) return;
  if (integral.control) { toast('Espera a que el agente termine de responder.', true); return; }
  if (!idJornadaConciliacion || !filasPlantillaActual.length) { toast('Selecciona una jornada con Plantilla Maestra calculada.', true); return; }
  const alcance = integralPartidas();
  if (integral.alcance !== 'jornada' && !alcance.partidas.length) {
    integral.mensajes.push({ rol: 'usuario', texto: pregunta }, { rol: 'error', texto: `No hay partidas de la plantilla para el ${alcance.texto}. Revisa el filtro.` });
    integralPintar();
    return;
  }
  inp.value = '';
  const { texto, usadas } = integralContexto(pregunta, alcance);
  const jornada = idJornadaConciliacion;
  const historial = integral.historial;
  historial.push({ rol: 'usuario', texto });
  const titulo = `${pregunta}${integral.alcance === 'jornada' ? '' : ` · ${alcance.texto}`}`;
  const msg = { rol: 'agente', texto: '', partidas: alcance.partidas.slice(0, INTEGRAL_MAX_PARTIDAS), total: alcance.partidas.length, enviadas: usadas };
  integral.mensajes.push({ rol: 'usuario', texto: titulo }, msg);
  const control = new AbortController();
  integral.control = control;
  const botones = (enCurso) => {
    el('integralEnviarBtn')?.toggleAttribute('hidden', enCurso);
    el('integralDetenerBtn')?.toggleAttribute('hidden', !enCurso);
  };
  botones(true);
  integralPintar();
  const estado = (t) => { const e = el('integralEstado'); if (e) e.textContent = t; };
  estado('Analizando… recuperando evidencias y controles disponibles.');
  const { respuesta, error } = await consultarAgente(historial, fechaConciliacion, control.signal, {
    texto: (acumulado) => {
      msg.texto = acumulado;
      estado('');
      const burbuja = document.querySelector(`[data-integral-msg="${integral.mensajes.indexOf(msg)}"]`);
      if (burbuja) burbuja.innerHTML = mdHtml(acumulado); else integralPintar();
    },
    estado,
  });
  if (integral.control === control) integral.control = null;
  if (jornada !== integral.jornada || historial !== integral.historial) return; // cambió la jornada o se reinició
  botones(false);
  estado(control.signal.aborted ? 'Respuesta detenida.' : '');
  if (respuesta) {
    msg.texto = respuesta;
    msg.terminado = true;
    historial.push({ rol: 'agente', texto: respuesta });
  } else {
    historial.pop();
    integral.mensajes.splice(integral.mensajes.indexOf(msg), 1);
  }
  if (error) integral.mensajes.push({ rol: 'error', texto: error });
  integralPintar();
}

function integralRevisar(i, titulo, requiereNota = false) {
  const caja = document.querySelector(`.iaRevision[data-i="${i}"]`);
  const nota = caja?.querySelector('textarea')?.value.trim() || '';
  if (requiereNota && !nota) {
    const aviso = caja?.querySelector('[data-aviso]');
    if (aviso) aviso.textContent = 'Escribe el motivo o la hipótesis y su evidencia.';
    return;
  }
  const m = integral.mensajes[i];
  if (!m) return;
  m.revisado = true;
  integral.mensajes.splice(i + 1, 0, { rol: 'revision', titulo, texto: nota });
  integralPintar();
}

function integralNueva() {
  integral.control?.abort();
  Object.assign(integral, { mensajes: [], historial: [], control: null });
  const panel = el('conciliaIntegral');
  if (panel) panel.outerHTML = integralPanelHtml();
}

// Abre el panel con un alcance ya elegido (botón "Analizar con IA" de cada bloque).
function abrirAgenteIntegral(alcance, filtro, pregunta) {
  integral.alcance = alcance;
  integral.filtro = filtro || '';
  integral.abierto = true;
  const panel = el('conciliaIntegral');
  if (!panel) return;
  panel.outerHTML = integralPanelHtml();
  el('conciliaIntegral').scrollIntoView({ block: 'start', behavior: 'smooth' });
  if (pregunta) integralPreguntar(pregunta);
}
