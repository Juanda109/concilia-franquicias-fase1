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

  let respuesta = '';
  let burbuja = null;
  let error = null;
  let terminado = false;
  try {
    const r = await apiFetch(`${API}/agente/chat`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ mensajes: historial.slice(-CHAT_MAX_MENSAJES), fechaContable: jornadaActual?.fechaContable ?? null }),
      signal: control.signal,
    });
    if (!r.ok) {
      error = await chatMensajeDeError(r);
    } else {
      await chatLeerEventos(r, (ev) => {
        if (ev.tipo === 'texto') {
          respuesta += ev.texto;
          burbuja ??= chatBurbuja('agente', '');
          burbuja.innerHTML = mdHtml(respuesta);
          el('chatEstado').textContent = '';
          chatAlFinal(false);
        } else if (ev.tipo === 'estado') {
          el('chatEstado').textContent = ev.texto;
        } else if (ev.tipo === 'error') {
          error = ev.mensaje;
        } else if (ev.tipo === 'fin') {
          terminado = true;
        }
      });
      if (!terminado && !error) error = 'La respuesta se interrumpió. Intenta de nuevo.';
    }
  } catch {
    if (!control.signal.aborted) error = 'Se perdió la conexión con el agente. Intenta de nuevo.';
  }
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
