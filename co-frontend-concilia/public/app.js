const API = '/api/v1';
const el = (id) => document.getElementById(id);
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

// ---- Autenticación Nauthilus (OIDC) ----
// window.AppConfig lo define config.js (real, con endpoint/clientId de
// Nauthilus) o config.local.js (USE_NAUTILUS_AUTH:false, para desarrollo
// local sin depender del IdP corporativo).
const authConfig = window.AppConfig || {};
const authEnabled = authConfig.USE_NAUTILUS_AUTH ?? true;
let authRedirectStarted = false;
let appStarted = false;

function showAuthMessage(message, retry = true) {
  el('appRoot').hidden = true;
  el('authGate').hidden = false;
  el('authMessage').textContent = message;
  el('authRetry').hidden = !retry;
}

function clearOidcReturn() {
  window.history.replaceState({}, document.title, window.location.pathname + window.location.hash);
}

function base64Url(bytes) {
  return btoa(String.fromCharCode(...bytes))
    .replace(/\+/g, '-').replace(/\//g, '_').replace(/=/g, '');
}

async function redirectToLogin() {
  if (authRedirectStarted) return;
  authRedirectStarted = true;
  if (!authConfig.clientId || !authConfig.authEndpoint || !authConfig.redirectUri) {
    showAuthMessage('La configuración de autenticación está incompleta.');
    authRedirectStarted = false;
    return;
  }
  try {
    const state = crypto.randomUUID();
    sessionStorage.setItem('oidc_state', state);
    const query = new URLSearchParams({
      response_type: 'code',
      client_id: authConfig.clientId,
      redirect_uri: authConfig.redirectUri,
      scope: 'openid profile email',
      state,
    });
    if (authConfig.USE_PKCE) {
      const verifier = base64Url(crypto.getRandomValues(new Uint8Array(32)));
      const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(verifier));
      sessionStorage.setItem('oidc_code_verifier', verifier);
      query.set('code_challenge', base64Url(new Uint8Array(digest)));
      query.set('code_challenge_method', 'S256');
    }
    window.location.assign(`${authConfig.authEndpoint}?${query}`);
  } catch {
    authRedirectStarted = false;
    showAuthMessage('No fue posible iniciar la autenticación.');
  }
}

// Envoltura de fetch para las llamadas al API propio: manda la cookie de
// sesión y, si venció (401), redirige a Nauthilus en vez de dejar la
// pantalla rota a medio cargar.
async function apiFetch(url, options = {}) {
  const response = await fetch(url, { ...options, credentials: 'include' });
  if (authEnabled && response.status === 401 && url.startsWith(API)) {
    showAuthMessage('La sesión venció. Redirigiendo a Nauthilus…', false);
    for (const timer of pollers.values()) clearInterval(timer);
    pollers.clear();
    void redirectToLogin();
  }
  return response;
}

// Canjea el código de autorización en el backend. Resultado:
//  { estado: 'SIN_RETORNO' }  -> no volvió código (login abandonado): flujo normal
//  { estado: 'OK' }           -> sesión creada en el backend
//  { estado: 'ERROR', mensaje } -> retorno inválido o canje rechazado
async function canjearCodigoOidc(retorno, expectedState, verifier) {
  if (!retorno.code) return { estado: 'SIN_RETORNO' };
  if (retorno.state !== expectedState || (authConfig.USE_PKCE && !verifier)) {
    return { estado: 'ERROR', mensaje: 'No se pudo validar el retorno de Nauthilus.' };
  }
  const error = (mensaje) => ({ estado: 'ERROR', mensaje });
  try {
    const response = await fetch('/api/v0/auth/oidc/exchange', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      credentials: 'include',
      body: JSON.stringify({
        code: retorno.code,
        redirect_uri: authConfig.redirectUri,
        code_verifier: verifier || null,
      }),
    });
    if (response.ok) return { estado: 'OK' };
    if (response.status === 403) return error('Tu usuario no tiene un rol GIAM autorizado para Concilia.');
    if (response.status === 401) return error('El código de acceso venció o no pudo validarse.');
    return error('No fue posible establecer la sesión. Inténtalo más tarde.');
  } catch {
    return error('No fue posible conectar con el backend.');
  }
}

async function bootstrapAuth() {
  if (!authEnabled) { showApplication(null); return; }
  const params = new URLSearchParams(window.location.search);
  if (params.has('error')) {
    sessionStorage.removeItem('oidc_state');
    sessionStorage.removeItem('oidc_code_verifier');
    clearOidcReturn();
    showAuthMessage('Nauthilus no completó el inicio de sesión.');
    return;
  }
  // Si hay un retorno de Nauthilus pendiente lo decide el `oidc_state` que esta
  // misma app guardó al iniciar el login (redirectToLogin), no la URL: un
  // `?code=` que llegue sin login iniciado aquí se ignora y la sesión se
  // verifica igual contra el backend. El `code` de la URL solo viaja como dato
  // al canje; el acceso siempre depende de /api/v0/me.
  const expectedState = sessionStorage.getItem('oidc_state');
  const verifier = sessionStorage.getItem('oidc_code_verifier');
  let canjeRealizado = false;
  if (expectedState) {
    sessionStorage.removeItem('oidc_state');
    sessionStorage.removeItem('oidc_code_verifier');
    const retorno = { code: params.get('code'), state: params.get('state') };
    clearOidcReturn();
    const resultado = await canjearCodigoOidc(retorno, expectedState, verifier);
    if (resultado.estado === 'ERROR') {
      showAuthMessage(resultado.mensaje);
      return;
    }
    canjeRealizado = resultado.estado === 'OK';
  }
  try {
    const response = await fetch('/api/v0/me', { credentials: 'include', cache: 'no-store' });
    if (response.status === 401) {
      if (canjeRealizado) showAuthMessage('La sesión no pudo establecerse.');
      else void redirectToLogin();
      return;
    }
    if (!response.ok) {
      showAuthMessage('No fue posible verificar la sesión.');
      return;
    }
    showApplication(await response.json());
  } catch {
    showAuthMessage('No fue posible conectar con el backend.');
  }
}

function showApplication(user) {
  if (user) el('currentUser').textContent = user.name || user.email || user.sub || '';
  el('logoutButton').hidden = !authEnabled;
  el('authGate').hidden = true;
  el('appRoot').hidden = false;
  if (appStarted) return;
  appStarted = true;
  void checkHealth();
  void restaurarVista();
}

el('authRetry').addEventListener('click', () => { void redirectToLogin(); });
el('logoutButton').addEventListener('click', async () => {
  try {
    const response = await fetch('/api/v0/auth/logout', { method: 'POST', credentials: 'include' });
    if (!response.ok) throw new Error();
    const data = await response.json().catch(() => ({}));
    sessionStorage.removeItem('oidc_state');
    sessionStorage.removeItem('oidc_code_verifier');
    for (const timer of pollers.values()) clearInterval(timer);
    pollers.clear();
    appStarted = false;
    authRedirectStarted = false;
    olvidarVista();
    // Si el backend pudo armar el RP-Initiated Logout contra Nauthilus,
    // hay que ir ahí (cierra también la sesión SSO del IdP) y no al
    // authorize de siempre, que solo la retomaría en silencio.
    if (data.endSessionUrl) window.location.assign(data.endSessionUrl);
    else void redirectToLogin();
  } catch {
    toast('No se pudo cerrar la sesión. Intenta de nuevo.', true);
  }
});

const tblArchivos = el('tblArchivos');
const tblMeta = el('tblMeta');
const rangoTrigger = el('rangoTrigger');
const rangoTexto = el('rangoTexto');
const rangoPopover = el('rangoPopover');
const rangoMesAnterior = el('rangoMesAnterior');
const rangoMesSiguiente = el('rangoMesSiguiente');
const rangoMesLabel = el('rangoMesLabel');
const rangoDiasLabel = el('rangoDiasLabel');
const rangoGrid = el('rangoGrid');
const rangoAyuda = el('rangoAyuda');
const rangoHoy = el('rangoHoy');
const drawer = el('drawer');
const drawerContent = el('drawerContent');
const toastEl = el('toast');
const erroresProcesamientoModal = el('erroresProcesamientoModal');
const detalleInsumoContent = el('detalleInsumoContent');
let insumosScrollY = 0;

let toastTimer = null;
let pendingIdArchivoUpload = null;
const pollers = new Map(); // idArchivo -> intervalId, para no duplicar polling si se sube el mismo archivo dos veces

// Íconos minimalistas (SVG en línea, trazo simple, sin dependencias externas)
const ICON_EYE = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M1 12s4-7 11-7 11 7 11 7-4 7-11 7-11-7-11-7Z"/><circle cx="12" cy="12" r="3"/></svg>';
const ICON_UPLOAD = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" y1="3" x2="12" y2="15"/></svg>';
const ICON_TRASH = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="3 6 5 6 21 6"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/></svg>';
const ICON_ERROR = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0Z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg>';

function toISO(d) {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}
// Vocabulario de estados del contrato ENT-01 v2.4.0 (siempre en MAYÚSCULA,
// resueltos por backend: fecha(s) contable(s), estado de jornada,
// estadoRecepcion/estadoProcesamiento y accionesPermitidas). El frontend solo
// pinta lo que llega, no deriva ni calcula nada de esto localmente.
const BADGE_CLASS = {
  RECIBIDO: 'ok', PROCESADO: 'ok', COMPLETA: 'ok',
  NO_RECIBIDO: 'warn', CON_NOVEDAD: 'warn', RECHAZADO: 'warn',
  PENDIENTE: 'info', PROCESANDO: 'info', ESPERADO: 'info', EN_PROCESO: 'info',
  ERROR: 'bad',
};
const ESTADO_LABEL = {
  RECIBIDO: 'Recibido', PROCESADO: 'Procesado', COMPLETA: 'Completa',
  NO_RECIBIDO: 'No recibido', CON_NOVEDAD: 'Con novedad', RECHAZADO: 'Rechazado',
  PENDIENTE: 'Pendiente', PROCESANDO: 'Procesando', ESPERADO: 'Esperado', EN_PROCESO: 'En proceso',
  ERROR: 'Error',
};
// Nombre para mostrar de cada fuente (franquicia). El codigo no cambia.
const NOMBRE_FUENTE = { VISA: 'VISA INTERNACIONAL' };
function nombreFuente(fuente) {
  return NOMBRE_FUENTE[fuente] ?? fuente;
}
// Nombre para mostrar de cada insumo. El codigo (tipoInsumo) no cambia:
// lo usan la base de datos, el parseo y la validacion de nombres de archivo.
const NOMBRE_INSUMO = {
  ISS: 'Posición Neta',
  VSS: 'VSS',
  PMPD1322: 'PMPD1322 — MPLS5434',
  PMPD1322_REDEBAN: 'PMPD1322 — MPLS5435',
  PMRD8000: 'PMRD8000 — MRLS7801',
};
function nombreInsumo(tipo) {
  return NOMBRE_INSUMO[tipo] ?? tipo;
}
function badge(estado) {
  if (!estado) return '<span class="badge info">-</span>';
  return `<span class="badge ${BADGE_CLASS[estado] ?? 'info'}">${ESTADO_LABEL[estado] ?? estado}</span>`;
}

// Columna "Registros" de la tabla principal: mientras está "Procesando" se ve
// el avance en vivo (X / Y + barra); en cualquier otro estado, el total final.
function celdaRegistros(a) {
  if (a.estadoProcesamiento !== 'PROCESANDO') return a.totalRegistros ?? '-';
  const total = a.totalRegistros;
  const hechos = a.registrosProcesados ?? 0;
  if (!total) return `<span class="muted">Iniciando…</span>`;
  const pct = Math.min(100, Math.round((100 * hechos) / total));
  return `
    <div class="progressWrap">
      <div class="progressMeta"><span>${hechos.toLocaleString('es-CO')} / ${total.toLocaleString('es-CO')}</span></div>
      <div class="progress"><span style="width:${pct}%"></span></div>
    </div>`;
}

function toast(msg, isErr) {
  toastEl.textContent = msg;
  toastEl.className = 'toast show' + (isErr ? ' err' : '');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { toastEl.className = 'toast'; }, 4500);
}

function openDrawer() { drawer.className = 'drawer show'; }
function closeDrawer() { drawer.className = 'drawer'; }
el('btnCerrarDrawer').addEventListener('click', closeDrawer);

function hideErroresProcesamiento() { erroresProcesamientoModal.className = 'modalBack'; }
el('btnCerrarErroresProcesamiento').addEventListener('click', hideErroresProcesamiento);

// Ventana emergente única para cualquier error de archivo (rechazo al subir
// o falla de procesamiento): título + subtítulo opcional (tipo · nombre) +
// motivo.
function mostrarModalError({ titulo, tipoInsumo, nombreArchivo, motivo }) {
  el('erroresProcesamientoTitulo').textContent = titulo;
  const subtitulo = el('erroresProcesamientoSubtitulo');
  if (tipoInsumo || nombreArchivo) {
    subtitulo.hidden = false;
    el('erroresProcesamientoTipo').textContent = nombreInsumo(tipoInsumo) ?? '';
    el('erroresProcesamientoNombre').textContent = nombreArchivo ?? '';
  } else {
    subtitulo.hidden = true;
  }
  el('erroresProcesamientoMotivo').textContent = motivo ?? '';
  erroresProcesamientoModal.className = 'modalBack show';
}

function mostrarErrorCarga(mensaje) {
  mostrarModalError({ titulo: 'No se pudo cargar el archivo', motivo: mensaje });
}

// MOTIVO_ESTADO a veces es el mensaje crudo de una excepción de Python/una
// librería (ej. openpyxl rechazando un .pdf), no un texto pensado para la
// analista — se traducen los casos conocidos, igual que mensajeErrorCarga()
// hace con los códigos de rechazo al subir. Si no se reconoce el patrón, se
// muestra el texto tal cual (mejor mostrar algo que ocultar información).
function causaProcesamiento(motivo) {
  if (!motivo) return '';
  if (/does not support .* file format/i.test(motivo)) {
    return 'El archivo no tiene el formato esperado para este insumo (revisa que sea el archivo correcto para este tipo).';
  }
  if (/^API_PARSEO_NO_DISPONIBLE/.test(motivo)) {
    return 'No se pudo conectar con el servicio de parseo. Intenta cargar el archivo de nuevo en unos minutos.';
  }
  return motivo;
}

// Reconsulta el motivo guardado (MOTIVO_ESTADO, vía GET /archivos/{id}/errores)
// para poder reabrir el detalle de un rechazo/error en cualquier momento, no
// solo en el instante en que ocurrió. `traducir` decide cómo pasar de código
// crudo a texto en español: causaProcesamiento para fallas de procesamiento,
// mensajeErrorCarga para rechazos al momento de subir (nombre/fecha).
async function mostrarMotivoGuardado(idArchivo, tipoInsumo, nombreArchivo, titulo, traducir) {
  mostrarModalError({ titulo, tipoInsumo, nombreArchivo, motivo: 'Consultando detalle…' });
  try {
    const r = await apiFetch(`${API}/archivos/${idArchivo}/errores`);
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    const d = await r.json();
    mostrarModalError({ titulo, tipoInsumo, nombreArchivo, motivo: traducir(d.motivoEstado) });
  } catch (e) {
    mostrarModalError({ titulo, tipoInsumo, nombreArchivo, motivo: `No se pudo consultar el detalle: ${e.message}` });
  }
}

function mostrarErroresProcesamiento(idArchivo, tipoInsumo, nombreArchivo) {
  return mostrarMotivoGuardado(idArchivo, tipoInsumo, nombreArchivo, 'No se pudo procesar el archivo', causaProcesamiento);
}

async function checkHealth() {
  const badgeEl = el('apiStatus');
  try {
    const r = await fetch('/health');
    if (!r.ok) throw new Error();
    badgeEl.textContent = 'API OK'; badgeEl.className = 'badge ok';
  } catch {
    badgeEl.textContent = 'API SIN CONEXIÓN'; badgeEl.className = 'badge bad';
  }
}

// ---- Insumos: una sola fecha contable -> jornada (backend) ----
// El backend sigue exponiendo GET /jornadas?fechaDesde&fechaHasta (acepta
// un rango), pero el frontend ya solo permite elegir un día: se consulta
// siempre con fechaDesde == fechaHasta == fechaContableSel.
let idJornadaActiva = null;
let jornadaActual = null;

function _renderJornada(d) {
  tblMeta.textContent = `${d.archivosRecibidos} de ${d.archivosEsperados} insumos recibidos`;
  actualizarHero(d);
  renderTablaInsumos(d.insumos);
}

async function cargarPorFecha() {
  try {
    const r = await apiFetch(`${API}/jornadas?fechaDesde=${encodeURIComponent(fechaContableSel)}&fechaHasta=${encodeURIComponent(fechaContableSel)}`);
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    const d = await r.json();
    jornadaActual = d.jornadas[0] ?? null;
    idJornadaActiva = jornadaActual ? jornadaActual.idJornada : null;
    if (jornadaActual) _renderJornada(jornadaActual);
    else {
      tblArchivos.innerHTML = `<tr><td colspan="8" class="muted">Sin jornada para esta fecha.</td></tr>`;
      actualizarHero(null);
    }
  } catch (e) {
    jornadaActual = null;
    idJornadaActiva = null;
    tblArchivos.innerHTML = `<tr><td colspan="8" class="muted">Error consultando la fecha: ${e.message}</td></tr>`;
    actualizarHero(null);
  }
}

function actualizarHero(d) {
  if (!d) {
    el('heroTitulo').textContent = 'Jornada —';
    el('heroBadge').outerHTML = `<span id="heroBadge" class="badge info">—</span>`;
    el('heroPct').textContent = '0%';
    el('heroBar').style.width = '0%';
    ['kpiEsperados', 'kpiRecibidos', 'kpiProcesados', 'kpiErrores'].forEach((id) => { el(id).textContent = '-'; });
    return;
  }
  el('heroTitulo').textContent = `Jornada ${d.fechaContable}`;
  el('heroBadge').outerHTML = `<span id="heroBadge" class="badge ${BADGE_CLASS[d.estado] ?? 'info'}">${ESTADO_LABEL[d.estado] ?? d.estado}</span>`;
  const pct = d.archivosEsperados ? (100 * d.archivosProcesados / d.archivosEsperados) : 0;
  el('heroPct').textContent = `${pct.toFixed(0)}%`;
  el('heroBar').style.width = `${Math.min(100, pct)}%`;
  el('kpiEsperados').textContent = d.archivosEsperados ?? '-';
  el('kpiRecibidos').textContent = d.archivosRecibidos ?? '-';
  el('kpiProcesados').textContent = d.archivosProcesados ?? '-';
  el('kpiErrores').textContent = d.archivosConError ?? '-';
}

async function cargarJornada() {
  if (!idJornadaActiva) return;
  try {
    const r = await apiFetch(`${API}/jornadas/${idJornadaActiva}`);
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    const d = await r.json();
    jornadaActual = d;
    _renderJornada(d);
    return d;
  } catch (e) {
    tblArchivos.innerHTML = `<tr><td colspan="8" class="muted">Error consultando la jornada: ${e.message}</td></tr>`;
  }
}

function renderTablaInsumos(insumos) {
  if (!insumos.length) {
    tblArchivos.innerHTML = `<tr><td colspan="8" class="muted">Sin insumos configurados.</td></tr>`;
    return;
  }
  tblArchivos.innerHTML = insumos.map((a) => {
    const acciones = a.accionesPermitidas ?? [];
    const conError = a.estadoProcesamiento === 'ERROR' || a.estadoRecepcion === 'RECHAZADO';
    const verBtn = acciones.includes('VER_CONTENIDO')
      ? `<button type="button" class="iconBtn btnView${conError ? ' btnViewError' : ''}" data-id="${a.idArchivo}" title="${conError ? 'Ver error' : 'Ver detalle'}">${conError ? ICON_ERROR : ICON_EYE}</button>` : '';
    const cargarBtn = acciones.includes('CARGAR_ARCHIVO_ORIGINAL')
      ? `<button type="button" class="iconBtn btnUpload" data-id="${a.idArchivo}" title="Cargar archivo original">${ICON_UPLOAD}</button>` : '';
    const eliminarBtn = acciones.includes('ELIMINAR_ARCHIVO')
      ? `<button type="button" class="iconBtn btnEliminar" data-id="${a.idArchivo}" title="Eliminar archivo cargado">${ICON_TRASH}</button>` : '';
    return `
    <tr data-id="${a.idArchivo}">
      <td>${a.idArchivo}</td>
      <td>${nombreFuente(a.fuente)}</td>
      <td>${nombreInsumo(a.tipoInsumo)}</td>
      <td>${a.nombreArchivo ?? '-'}</td>
      <td>${celdaRegistros(a)}</td>
      <td>${badge(a.estadoRecepcion)}</td>
      <td>${badge(a.estadoProcesamiento)}</td>
      <td class="actionCell">${verBtn}${cargarBtn}${eliminarBtn}</td>
    </tr>`;
  }).join('');
  tblArchivos.querySelectorAll('.btnView').forEach((btn) => {
    btn.addEventListener('click', () => abrirDetalle(Number(btn.dataset.id)));
  });
  tblArchivos.querySelectorAll('.btnUpload').forEach((btn) => {
    btn.addEventListener('click', () => {
      pendingIdArchivoUpload = Number(btn.dataset.id);
      const input = el('uploadFileHidden');
      input.value = '';
      input.click();
    });
  });
  tblArchivos.querySelectorAll('.btnEliminar').forEach((btn) => {
    btn.addEventListener('click', () => eliminarArchivo(Number(btn.dataset.id)));
  });
}

async function eliminarArchivo(idArchivo) {
  if (!confirm('¿Eliminar el archivo cargado para este insumo? Se borrará también la información ya procesada en base de datos. Esta acción no se puede deshacer.')) return;
  try {
    const r = await apiFetch(`${API}/archivos/${idArchivo}`, { method: 'DELETE' });
    if (!r.ok) {
      let detalle = `HTTP ${r.status}`;
      try { detalle = (await r.json()).detail ?? detalle; } catch { /* body no es JSON */ }
      toast(`No se pudo eliminar: ${detalle}`, true);
      return;
    }
    toast('Archivo eliminado.');
    await cargarJornada();
  } catch (e) {
    toast(`Error de red al eliminar: ${e.message}`, true);
  }
}

// ---- Vista dedicada de detalle de un insumo ----
// Columnas que nunca se muestran en el visor de evidencia (PAN/tarjeta y
// similares): el backend ya excluye ID_* y FECHA_CREACION, pero CAET/CANT
// (TARJETA) y DEPO (NO_TARJETA) sí persisten estas columnas.
const COLUMNAS_SENSIBLES_RE = /(^|_)(PAN|TARJETA|NUMERO_TARJETA|NRO_TARJETA|NO_TARJETA|CVV|CVC|DOCUMENTO_IDENTIDAD|NUMERO_DOCUMENTO|NUM_DOCUMENTO|TRACK|RAW)(_|$)/i;
let detalleIdArchivo = null;
let detallePagina = 0;
let detalleOrigenPanel = 'insumos';
const DETALLE_PAGE_SIZE = 30;

function abrirDetalle(idArchivo, origen = 'insumos', pagina = 0) {
  detalleIdArchivo = idArchivo;
  detallePagina = pagina;
  detalleOrigenPanel = origen;
  if (origen === 'insumos') insumosScrollY = window.scrollY;
  const link = el('btnVolverInsumos');
  const VOLVER_A = { conciliacion: '← Volver a Conciliación', detalleCuentaCredibanco: '← Volver al detalle de la cuenta' };
  if (link) link.textContent = VOLVER_A[origen] || '← Volver a Insumos';
  document.querySelectorAll('.panel').forEach((p) => p.classList.remove('active'));
  el('detalleInsumo').classList.add('active');
  window.scrollTo(0, 0);
  void cargarContenidoDetalle();
}

function volverAInsumos() {
  detalleIdArchivo = null;
  const origen = detalleOrigenPanel;
  detalleOrigenPanel = 'insumos';
  document.querySelectorAll('.panel').forEach((p) => p.classList.remove('active'));
  el(origen).classList.add('active');
  if (origen === 'insumos') requestAnimationFrame(() => window.scrollTo(0, insumosScrollY));
  else window.scrollTo(0, 0);
}
el('btnVolverInsumos').addEventListener('click', volverAInsumos);

async function cargarContenidoDetalle() {
  const idArchivo = detalleIdArchivo;
  try {
    const r = await apiFetch(`${API}/archivos/${idArchivo}/contenido?page=${detallePagina}&pageSize=${DETALLE_PAGE_SIZE}`);
    if (r.status === 409) {
      detalleInsumoContent.innerHTML = '<div class="card emptyDetail">El archivo aún se encuentra en procesamiento y no tiene contenido consultable.</div>';
      return;
    }
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    const d = await r.json();
    renderDetallePagina(d);
  } catch (e) {
    detalleInsumoContent.innerHTML = `<div class="card emptyDetail">Error consultando el contenido: ${e.message}</div>`;
  }
}

function renderDetallePagina(d) {
  // Error de procesamiento o rechazo al subir: no hay contenido tabular que
  // paginar, se muestra el motivo guardado (MOTIVO_ESTADO) en su lugar -
  // antes esto llegaba aquí como un 409 genérico ("aún se encuentra en
  // procesamiento"), que era engañoso para un archivo que en realidad falló
  // o fue rechazado, no uno que sigue en curso.
  if (d.motivoEstado) {
    // Un rechazo al subir también queda con estadoProcesamiento=ERROR (para
    // que el estado de la jornada lo refleje), pero el badge/traducción debe
    // seguir siendo el de RECHAZADO -más específico- cuando aplica.
    const esRechazo = d.estadoRecepcion === 'RECHAZADO';
    const motivo = esRechazo ? mensajeErrorCarga(d.motivoEstado) : causaProcesamiento(d.motivoEstado);
    detalleInsumoContent.innerHTML = `
      <div class="detailPageHead">
        <div>
          <h1>${d.nombreArchivo ?? '(sin nombre)'}</h1>
          <div class="sub">${nombreInsumo(d.tipoInsumo)}</div>
        </div>
        <div class="detailStatus">${badge(esRechazo ? d.estadoRecepcion : d.estadoProcesamiento)}</div>
      </div>
      <div class="detailMetrics">
        <div class="detailMetric"><small>Recepción</small><strong>${ESTADO_LABEL[d.estadoRecepcion] ?? d.estadoRecepcion}</strong></div>
        <div class="detailMetric"><small>Procesamiento</small><strong>${ESTADO_LABEL[d.estadoProcesamiento] ?? d.estadoProcesamiento}</strong></div>
      </div>
      <div class="card detailTableCard section">
        <div class="detailTableTop"><div class="title">Motivo</div></div>
        <div class="emptyDetail">${motivo}</div>
      </div>`;
    return;
  }
  const { page, pageSize, totalItems, totalPages } = d.pagination;
  const start = totalItems ? page * pageSize + 1 : 0;
  const end = Math.min(page * pageSize + d.items.length, totalItems);

  const headersVisibles = (d.headers || []).filter((c) => !COLUMNAS_SENSIBLES_RE.test(c.key));
  const contenidoHtml = !d.items.length
    ? '<div class="emptyDetail">El archivo no tiene contenido disponible para visualizar en esta página.</div>'
    : (() => {
        const thead = `<tr>${headersVisibles.map((c) => `<th>${c.label}</th>`).join('')}</tr>`;
        const tbody = d.items.map((row) => `<tr>${headersVisibles.map((c) => `<td>${row[c.key] ?? ''}</td>`).join('')}</tr>`).join('');
        return `
          <div class="detailTableWrap" aria-label="Contenido paginado del archivo">
            <table class="detailDataTable"><thead>${thead}</thead><tbody>${tbody}</tbody></table>
          </div>
          <div class="detailPager">
            <span class="pagerInfo">Registros ${start}-${end} de ${totalItems} · ${pageSize} por página</span>
            <div class="pager">
              <button class="btn" id="btnDetalleAnterior" ${page === 0 ? 'disabled' : ''}>‹ Anterior</button>
              <span class="muted">Página ${page + 1} de ${Math.max(1, totalPages)}</span>
              <button class="btn" id="btnDetalleSiguiente" ${page >= totalPages - 1 ? 'disabled' : ''}>Siguiente ›</button>
            </div>
          </div>`;
      })();

  detalleInsumoContent.innerHTML = `
    <div class="detailPageHead">
      <div>
        <h1>${d.nombreArchivo ?? '(sin nombre)'}</h1>
        <div class="sub">${nombreInsumo(d.tipoInsumo)}</div>
      </div>
      <div class="detailStatus">${badge(d.estadoProcesamiento)}</div>
    </div>

    <div class="detailMetrics">
      <div class="detailMetric"><small>Registros</small><strong>${totalItems}</strong></div>
      <div class="detailMetric"><small>Recepción</small><strong>${ESTADO_LABEL[d.estadoRecepcion] ?? d.estadoRecepcion}</strong></div>
      <div class="detailMetric"><small>Procesamiento</small><strong>${ESTADO_LABEL[d.estadoProcesamiento] ?? d.estadoProcesamiento}</strong></div>
    </div>

    <div class="card detailTableCard section">
      <div class="detailTableTop">
        <div class="title">Contenido del archivo</div>
        <div class="detailCount">${totalItems} registros · ${nombreInsumo(d.tipoInsumo)}</div>
      </div>
      ${contenidoHtml}
    </div>`;

  el('btnDetalleAnterior')?.addEventListener('click', () => cambiarPaginaDetalle(-1));
  el('btnDetalleSiguiente')?.addEventListener('click', () => cambiarPaginaDetalle(1));
}

function cambiarPaginaDetalle(delta) {
  detallePagina += delta;
  void cargarContenidoDetalle();
  window.scrollTo({ top: 0, behavior: 'smooth' });
}

// ---- Carga manual del archivo original ----

// Traduce los códigos de error que devuelve el backend (ej.
// "FECHA_NO_COINCIDE_CON_ARCHIVO: el archivo X corresponde a Y, no a Z") a un
// mensaje legible para la analista, sin el código técnico ni el formato
// crudo. Si el código no se reconoce, se muestra el detalle tal cual llegó
// (mejor mostrar algo que ocultar información).
function fechaDDMMAAAA(iso) {
  const [y, m, d] = iso.split('-');
  return `${d}/${m}/${y}`;
}
function mensajeErrorCarga(detalle) {
  // El backend a veces manda solo el código ("CARGA_NO_PERMITIDA") y a veces
  // "CODIGO: resto del mensaje" (ej. FECHA_NO_COINCIDE_CON_ARCHIVO) — hay que
  // detectar ambas formas antes de intentar traducir.
  const texto = detalle || '';
  const sep = texto.indexOf(':');
  const prefijo = sep === -1 ? '' : texto.slice(0, sep);
  const esCodigo = prefijo !== '' && /^[A-Z_]+$/.test(prefijo);
  const codigo = esCodigo ? prefijo : texto.trim();
  const resto = esCodigo ? texto.slice(sep + 1).trimStart() : detalle;
  if (codigo === 'FECHA_NO_COINCIDE_CON_ARCHIVO') {
    // PMD y VSS traen la fecha del dia anterior: el backend agrega
    // "(jornada AAAA-MM-DD)" cuando la fecha esperada no es la de la jornada.
    const mm = /el archivo (.+) corresponde a (\d{4}-\d{2}-\d{2}), no a (\d{4}-\d{2}-\d{2})(?: \(jornada (\d{4}-\d{2}-\d{2})\))?/.exec(resto);
    if (mm && mm[4] && mm[4] !== mm[3]) {
      return `El archivo «${mm[1]}» corresponde al ${fechaDDMMAAAA(mm[2])}. Para la jornada del ${fechaDDMMAAAA(mm[4])} se espera el archivo del ${fechaDDMMAAAA(mm[3])}.`;
    }
    if (mm) return `El archivo «${mm[1]}» corresponde al ${fechaDDMMAAAA(mm[2])}, pero esta jornada es del ${fechaDDMMAAAA(mm[3])}.`;
  }
  if (codigo === 'NOMBRE_ARCHIVO_INVALIDO') {
    const mm = /el archivo (.+) no cumple la estructura esperada para ([^.]+)\.?(?:\s*Formato esperado:\s*(.+))?$/.exec(resto);
    if (mm) {
      const base = `El nombre «${mm[1]}» no tiene la estructura que se espera para ${nombreInsumo(mm[2])}.`;
      return mm[3] ? `${base} Formato esperado: ${mm[3]}` : base;
    }
  }
  if (codigo === 'CARGA_NO_PERMITIDA') return 'Este insumo ya no admite carga manual en este momento.';
  if (['ARCHIVO_NO_PERTENECE_A_JORNADA', 'ARCHIVO_NO_ENCONTRADO', 'JORNADA_NO_ENCONTRADA'].includes(codigo)) {
    return 'No se pudo identificar el archivo para esta jornada. Actualiza la página e intenta de nuevo.';
  }
  return resto || detalle;
}

async function subirArchivo(idArchivo, file) {
  const resultado = el('cargaResultado');
  if (!idJornadaActiva) { toast('Selecciona una fecha contable.', true); return; }
  resultado.innerHTML = `Subiendo archivo...`;
  const form = new FormData();
  form.append('idArchivo', idArchivo);
  form.append('archivo', file);
  try {
    // La subida ya no espera a que termine el parseo (puede tardar minutos en
    // archivos grandes) — responde apenas el archivo queda en storage, y el
    // avance real se sigue con polling en iniciarPolling().
    const r = await apiFetch(`${API}/jornadas/${idJornadaActiva}/archivos`, { method: 'POST', body: form });
    if (!r.ok) {
      // El cuerpo del error no siempre es JSON (ej. nginx devuelve HTML en un
      // 413 "archivo muy grande") — probar JSON primero, caer a texto plano
      // si falla, para no confundir esto con un error de red real.
      let detalle = `HTTP ${r.status}`;
      try { detalle = (await r.json()).detail ?? detalle; } catch { /* cuerpo no es JSON */ }
      if (r.status === 413) detalle = 'El archivo es demasiado grande para el límite configurado.';
      resultado.innerHTML = '';
      // El rechazo (400/409) ya actualizó el estado del insumo en el backend
      // (ver marcar_rechazado) - sin este refresco la tabla se queda con el
      // estado viejo hasta que algo más la vuelva a cargar.
      await cargarJornada();
      mostrarErrorCarga(mensajeErrorCarga(detalle));
      return;
    }
    await r.json();
    await cargarJornada();
    iniciarPolling(idArchivo);
  } catch (e) {
    resultado.innerHTML = '';
    mostrarErrorCarga('Error de red al cargar el archivo. Verifica tu conexión e intenta de nuevo.');
  }
}

// Sondea GET /api/v1/jornadas/{idJornada} cada segundo mientras el archivo
// está en "PROCESANDO", actualizando: (1) el panel de carga, (2) la tabla
// principal (vía cargarJornada, que ya repinta todo), y (3) la página de
// detalle dedicada si está abierta mostrando este mismo archivo. Se detiene
// solo al llegar a un estado terminal (PROCESADO/ERROR).
function iniciarPolling(idArchivo) {
  if (pollers.has(idArchivo)) return; // ya hay un polling activo para este archivo
  const resultado = el('cargaResultado');
  const tick = async () => {
    try {
      const d = await cargarJornada();
      if (!d) return;
      const a = d.insumos.find((x) => x.idArchivo === idArchivo);
      if (!a) return;
      resultado.innerHTML = `
        <div class="progressMeta"><b>${a.nombreArchivo ?? nombreInsumo(a.tipoInsumo)}</b><span>${badge(a.estadoProcesamiento)}</span></div>
        ${celdaRegistros(a)}`;
      if (detalleIdArchivo === idArchivo) await cargarContenidoDetalle();
      if (a.estadoProcesamiento === 'PROCESADO' || a.estadoProcesamiento === 'ERROR') {
        clearInterval(pollers.get(idArchivo));
        pollers.delete(idArchivo);
        if (a.estadoProcesamiento === 'PROCESADO') toast(`${nombreInsumo(a.tipoInsumo)} cargado: ${a.totalRegistros ?? '-'} registros`);
        else void mostrarErroresProcesamiento(idArchivo, a.tipoInsumo, a.nombreArchivo);
      }
    } catch (e) {
      // Error de red puntual durante el polling: se reintenta en el próximo tick,
      // no se corta el seguimiento por una falla transitoria.
    }
  };
  pollers.set(idArchivo, setInterval(tick, 1000));
  void tick();
}

el('uploadFileHidden').addEventListener('change', (e) => {
  const file = e.target.files[0];
  if (file && pendingIdArchivoUpload) void subirArchivo(pendingIdArchivoUpload, file);
  pendingIdArchivoUpload = null;
});

// Se puede elegir cualquier fecha contable (un solo día, no un rango) para
// CONSULTAR y tambien para CARGAR/ELIMINAR archivos (dias anteriores
// incluidos, sin restriccion) - lo unico que sigue bloqueado es seleccionar
// una fecha futura, en el calendario propio (sin dependencias externas).
const HOY_ISO = toISO(new Date());
let fechaContableSel = HOY_ISO;
let rangoMesVista = fromISO(HOY_ISO);
rangoMesVista.setDate(1);

function fromISO(iso) {
  const [y, m, d] = iso.split('-').map(Number);
  return new Date(y, m - 1, d);
}

function formatoFechaCorta(iso) {
  return fromISO(iso).toLocaleDateString('es-CO', { day: '2-digit', month: 'short', year: 'numeric' });
}

function actualizarTextoRango() {
  rangoTexto.textContent = formatoFechaCorta(fechaContableSel);
}

function diasDelMes(mesVista) {
  const primero = new Date(mesVista.getFullYear(), mesVista.getMonth(), 1);
  const diaSemana = (primero.getDay() + 6) % 7; // 0 = lunes, calendario arranca en lunes
  const inicioGrid = new Date(primero);
  inicioGrid.setDate(primero.getDate() - diaSemana);
  return Array.from({ length: 42 }, (_, i) => {
    const d = new Date(inicioGrid);
    d.setDate(inicioGrid.getDate() + i);
    return d;
  });
}

function renderRangoCalendario() {
  rangoMesLabel.textContent = rangoMesVista.toLocaleDateString('es-CO', { month: 'long', year: 'numeric' });
  rangoGrid.innerHTML = diasDelMes(rangoMesVista).map((d) => {
    const iso = toISO(d);
    const futura = iso > HOY_ISO;
    const clases = ['rangoDia'];
    if (d.getMonth() !== rangoMesVista.getMonth()) clases.push('fueraDeMes');
    if (iso === fechaContableSel) clases.push('extremo');
    return `<button type="button" class="${clases.join(' ')}" data-iso="${iso}" ${futura ? 'disabled' : ''}>${d.getDate()}</button>`;
  }).join('');
  rangoGrid.querySelectorAll('.rangoDia').forEach((btn) => {
    btn.addEventListener('click', () => seleccionarFechaContable(btn.dataset.iso));
  });
}

function seleccionarFechaContable(iso) {
  if (iso > HOY_ISO) return; // ya viene disabled; verificación extra por si acaso
  fechaContableSel = iso;
  actualizarTextoRango();
  cerrarRangoPopover();
  void cargarPorFecha();
}

function abrirRangoPopover() {
  rangoMesVista = fromISO(fechaContableSel);
  rangoMesVista.setDate(1);
  renderRangoCalendario();
  rangoPopover.hidden = false;
  rangoTrigger.setAttribute('aria-expanded', 'true');
}

function cerrarRangoPopover() {
  rangoPopover.hidden = true;
  rangoTrigger.setAttribute('aria-expanded', 'false');
}

rangoDiasLabel.innerHTML = ['L', 'M', 'X', 'J', 'V', 'S', 'D'].map((d) => `<span>${d}</span>`).join('');
actualizarTextoRango();
rangoTrigger.addEventListener('click', () => {
  if (rangoPopover.hidden) abrirRangoPopover(); else cerrarRangoPopover();
});
document.addEventListener('click', (e) => {
  if (!rangoPopover.hidden && !rangoPopover.contains(e.target) && !rangoTrigger.contains(e.target)) cerrarRangoPopover();
});
rangoMesAnterior.addEventListener('click', () => {
  rangoMesVista.setMonth(rangoMesVista.getMonth() - 1);
  renderRangoCalendario();
});
rangoMesSiguiente.addEventListener('click', () => {
  rangoMesVista.setMonth(rangoMesVista.getMonth() + 1);
  renderRangoCalendario();
});
rangoHoy.addEventListener('click', () => {
  seleccionarFechaContable(HOY_ISO);
});

// ---- Navegación de pestañas (Insumos / Conciliación / Agente IA) ----
function activarPanel(id, btn) {
  document.querySelectorAll('.panel').forEach((p) => p.classList.remove('active'));
  el(id).classList.add('active');
  document.querySelectorAll('.nav button').forEach((b) => b.classList.remove('active'));
  if (btn) btn.classList.add('active');
}

function go(id, btn) {
  activarPanel(id, btn);
  window.scrollTo(0, 0);
  if (id === 'ia') entrarAlAgente();
  return id === 'conciliacion' ? entrarAConciliacion() : Promise.resolve();
}

// ---- Refrescar la página conserva la vista ----
// Al salir se guarda dónde estaba la persona (pestaña, fecha, detalle, bloques,
// búsqueda y scroll) y al cargar se vuelve ahí. sessionStorage: es propio de cada
// pestaña del navegador; una pestaña nueva empieza en Insumos con la fecha de hoy.
const CLAVE_VISTA = 'concilia.vista';
const PANELES_MENU = ['insumos', 'conciliacion', 'ia'];

function olvidarVista() {
  try { sessionStorage.removeItem(CLAVE_VISTA); } catch { /* opcional */ }
}

function guardarVista() {
  if (!appStarted) return; // sin sesión o cerrándola: no pisa lo guardado
  const vista = {
    panel: document.querySelector('.panel.active')?.id,
    fecha: fechaContableSel,
    scroll: window.scrollY,
    archivo: { id: detalleIdArchivo, pagina: detallePagina, origen: detalleOrigenPanel },
    cuenta: detalleCuentaActual,
    bloques: [...bloquesPlantillaAbiertos],
    filtroCuenta: filtroCuentaPlantilla,
    cargaMasiva: plantillaVerCargaMasiva,
  };
  try { sessionStorage.setItem(CLAVE_VISTA, JSON.stringify(vista)); } catch { /* opcional */ }
}
window.addEventListener('pagehide', guardarVista);
if ('scrollRestoration' in window.history) window.history.scrollRestoration = 'manual';

async function restaurarVista() {
  let v = null;
  try { v = JSON.parse(sessionStorage.getItem(CLAVE_VISTA)); } catch { /* dañada: vista inicial */ }
  if (!v || !el(v.panel)?.classList.contains('panel')) { await cargarPorFecha(); return; }
  if (/^\d{4}-\d{2}-\d{2}$/.test(v.fecha || '') && v.fecha <= HOY_ISO) {
    fechaContableSel = v.fecha;
    actualizarTextoRango();
  }
  (v.bloques || []).forEach((b) => bloquesPlantillaAbiertos.add(b));
  filtroCuentaPlantilla = String(v.filtroCuenta || '');
  plantillaVerCargaMasiva = v.cargaMasiva !== false;

  // Los detalles se abren encima de la pestaña de la que salieron.
  const enCuenta = v.panel === 'detalleCuentaCredibanco' || (v.panel === 'detalleInsumo' && v.archivo?.origen === 'detalleCuentaCredibanco');
  const base = PANELES_MENU.includes(v.panel) ? v.panel
    : enCuenta || v.archivo?.origen === 'conciliacion' ? 'conciliacion' : 'insumos';
  const boton = document.querySelector(`.nav button[onclick*="'${base}'"]`);
  activarPanel(base, boton); // de una vez, para que no se vea pasar Insumos
  await cargarPorFecha();
  if (document.readyState === 'loading') await new Promise((ok) => { document.addEventListener('DOMContentLoaded', ok, { once: true }); });
  const sigueEn = (id) => el(id).classList.contains('active'); // no mover a quien ya navegó
  if (!sigueEn(base)) return;
  await go(base, boton);
  if (!sigueEn(base)) return;
  if (enCuenta && v.cuenta) {
    const c = v.cuenta;
    const i = filasReporte.findIndex((f) => f.franquicia === c.franquicia && f.cuenta === c.cuenta && f.concepto === c.concepto);
    if (c.plantillaFila) abrirDetallePlantilla(c.plantillaFila);
    else if (i >= 0) abrirDetalleCuenta(i);
    else if (c.franquicia === 'CREDIBANCO' && ultimoCierreCredibanco) abrirDetalleCuentaCredibanco(c.cuenta);
  }
  if (v.panel === 'detalleInsumo' && v.archivo?.id) abrirDetalle(v.archivo.id, v.archivo.origen, v.archivo.pagina || 0);
  if (sigueEn(v.panel)) requestAnimationFrame(() => window.scrollTo(0, v.scroll || 0));
}

// ---- Conciliación: diagnóstico real Credibanco F2 (ver cierre-credibanco) ----
function fmtMoney(v) {
  if (v === null || v === undefined) return '—';
  const n = Number(v);
  if (Number.isNaN(n)) return '—';
  return n.toLocaleString('es-CO', { maximumFractionDigits: 0 });
}

function badgeFor(estado) {
  const e = String(estado || '');
  if (/^(CUADRA|COINCIDE|CALCULADO|PROCESADO)/.test(e)) return 'ok';
  if (/^(PENDIENTE|BLOQUEADO|DATO_INCOMPLETO)/.test(e)) return 'warn';
  if (e) return 'info';
  return 'info';
}

// Traducción legible de los códigos de estado de cierre_credibanco_v67 (ver
// evaluar_reglas_cruce/agrupar_host en el backend) - el motor siempre habla
// en código técnico explícito (nunca "OK"/"ERROR" genéricos) para que cada
// estado sea accionable; acá solo se traduce a español para la analista,
// sin perder el código (queda como title/tooltip).
const ESTADO_CONCILIACION_LABEL = {
  COINCIDE: 'Conciliado',
  CON_DIFERENCIA: 'Con diferencia',
  PLANTILLA_SIN_VALOR: 'Plantilla sin valor',
  PENDIENTE_APROBACION_REGLA: 'Pendiente de aprobación de la regla',
  CAMPO_ORIGEN_NO_PERMITIDO: 'Campo de origen no permitido',
  FUENTES_NO_DISPONIBLES: 'Fuentes no disponibles',
  CUENTA_CENTRO_INCORRECTOS: 'Cuenta/centro incorrectos',
  MONEDA_O_NATURALEZA_NO_APROBADA: 'Moneda o naturaleza no aprobada',
  SIGNO_NO_APROBADO: 'Signo no aprobado',
  FECHAS_HOST_NO_HOMOLOGADAS: 'Fechas Host no homologadas',
  FILTRO_TX_NO_APROBADO: 'Filtro TX no aprobado',
  FILTRO_MOVIMIENTO_NO_APROBADO: 'Filtro de movimiento no aprobado',
  MOTIVO_CARTA_NO_APROBADO: 'Motivo de Carta no aprobado',
  SIN_MOVIMIENTOS_FRANQUICIA: 'Sin movimientos de Franquicia',
  IMPORTES_FRANQUICIA_INCOMPLETOS: 'Importes de Franquicia incompletos',
  CARTA_CONTROL_MULTIPLE: 'Control de Carta múltiple',
  CRUDO_DEPO_NEGATIVO: 'Valor crudo DEPO negativo',
  HOST_NO_VALIDADO_O_SINTETICO: 'Host no validado o sintético',
  FECHA_HOST_NO_COINCIDE: 'Fecha Host no coincide',
  PENDIENTE_HOMOLOGACION_NATURALEZA_Y_FUENTE: 'Pendiente de homologación (naturaleza y fuente)',
  BLOQUEADO_SINTETICO: 'Bloqueado (movimiento sintético)',
  DATO_INCOMPLETO: 'Dato incompleto',
};
function labelEstadoConciliacion(estado) {
  if (!estado) return '—';
  return ESTADO_CONCILIACION_LABEL[estado] ?? estado;
}

let ultimoCierreCredibanco = null;
let cuentasHostObservadas = 0;

// ---- Conciliación: refleja solo la fecha contable elegida en Insumos ----
// No se elige fecha desde acá: la jornada es siempre la activa de Insumos.
let idJornadaConciliacion = null;
let fechaConciliacion = null;

function renderFechasConciliacion() {
  const host = el('reconFechasContables');
  if (!host) return;
  const activa = jornadaActual && jornadaActual.idJornada === idJornadaConciliacion ? jornadaActual : null;
  if (!activa) {
    host.innerHTML = '<span class="reconDateEmpty">Sin fecha contable seleccionada en Insumos.</span>';
    return;
  }
  host.innerHTML = `
    <span class="fechaChip reconDateChip active" aria-disabled="true">
      <small>FECHA CONTABLE</small><b>${esc(activa.fechaContable)}</b>
      <span class="reconDateState">${esc(ESTADO_LABEL[activa.estado] ?? activa.estado)}</span>
      <span class="reconDateId">Jornada ${Number(activa.idJornada)}</span>
    </span>`;
}

function entrarAConciliacion() {
  idJornadaConciliacion = idJornadaActiva;
  fechaConciliacion = jornadaActual?.fechaContable ?? null;
  return cargarConciliacion();
}

let cargaConciliacionSeq = 0;
async function cargarConciliacion() {
  const seq = ++cargaConciliacionSeq;
  if (idJornadaConciliacion) {
    el('reconJornada').textContent = `Fecha contable: ${fechaConciliacion} · Jornada ${idJornadaConciliacion}`;
  } else {
    el('reconJornada').textContent = 'Seleccione una fecha contable en Insumos.';
  }
  renderFechasConciliacion();
  const traz = el('reconTrazabilidad');
  if (traz) { traz.hidden = true; traz.replaceChildren(); }
  el('reconKpis').innerHTML = '';
  el('reconResultados').innerHTML = idJornadaConciliacion
    ? '<div class="emptyDetail">Cargando conciliación…</div>'
    : '<div class="emptyDetail">Selecciona una fecha contable en Insumos para ver la conciliación de esta jornada.</div>';
  await Promise.allSettled([cargarCierreCredibanco(), cargarCierreRedeban(), cargarConciliacionVisa()]);
  if (seq !== cargaConciliacionSeq) return; // llegó otra consulta mientras tanto
  renderReporteUnificado();
}

function celdaFuente(fuentes, tx, campo) {
  const f = fuentes[tx];
  if (!f || f[campo] == null) return '—';
  return fmtMoney(f[campo]);
}

// Una fila por cuenta Host, con HA22/HA26/HA32 lado a lado (Debe/Haber/Neto,
// nunca sumados entre sí) y la regla de cruce asociada si existe. Mismo
// diseño de tabla que ya traía gustavo-dev para esta pantalla, pero sobre
// datos reales de cierre_credibanco_v67 (host_por_cuenta_y_fuente /
// cruces_host_credibanco_diagnosticos), no sobre el endpoint v72 descartado.
function construirFilasHost(hostPorCuenta, cruces) {
  const porCuenta = new Map();
  for (const h of hostPorCuenta || []) {
    if (!porCuenta.has(h.cuenta)) porCuenta.set(h.cuenta, { cuenta: h.cuenta, fuentes: {} });
    porCuenta.get(h.cuenta).fuentes[h.fuente] = h;
  }
  const cruceDeCuenta = new Map((cruces || []).map((c) => [c.cuenta_host, c]));
  // Una regla del catálogo puede no tener todavía ningún movimiento Host
  // observado para su cuenta en esta jornada; igual debe listarse (con las
  // columnas HA22/26/32 en "—") para que no desaparezca de la vista.
  for (const c of cruces || []) {
    if (c.cuenta_host && !porCuenta.has(c.cuenta_host)) {
      porCuenta.set(c.cuenta_host, { cuenta: c.cuenta_host, fuentes: {} });
    }
  }
  return [...porCuenta.values()]
    .sort((a, b) => a.cuenta.localeCompare(b.cuenta))
    .map((row) => ({ ...row, cruce: cruceDeCuenta.get(row.cuenta) || null }));
}

// Concepto de origen de cada regla de cruce del catálogo
// (cierre_credibanco_v67.json), para poder mostrarlo en la tabla plana
// "Resultados de conciliación" sin que el backend tenga que exponerlo
// (el catálogo ya lo usa internamente para filtrar canje/depo por fila).
const CONCEPTO_REGLA = {
  'CB-F2-302-CANJE-CREDITO': '017-CANJE RECIBIDO TARJETA CREDITO (neto I57, filas 57-62)',
  'CB-F2-838-DEPO-NAL-CONSIGNADOS': '017-VR. DEPOSITOS ELECTRONICOS NAL CONSIGNADOS',
  'CB-F2-838-DEPO-NAL-REVERSIONES': '017-VR. REVERSIONES D.E. NACIONAL',
  'CB-F2-839-DEPO-INT-CONSIGNADOS': '017-VR. DEPOSITOS ELECTRONICOS INTERNACIONAL CONSIGNADOS',
  'CB-F2-839-DEPO-INT-REVERSIONES': '017-VR. REVERSIONES D.E. INTERNACIONAL',
};

// totales_diagnosticos ya viene agrupado por concepto (una fila por A).
function totalPorConceptoCanje(totales, concepto) {
  return (totales || []).find((t) => t.A === concepto) || null;
}

// depo_agregados_crudos es por fila (no agrupado) - se suma aquí por
// concepto para poder mostrar un solo número, igual que hace el backend
// para CAET/CANT en construir_totales_diagnosticos_canje.
function totalPorConceptoDepo(depo, concepto) {
  let cantidad = 0; let interc = 0; let total = 0; let huboInterc = false; let huboTotal = false; let filas = 0;
  for (const x of depo || []) {
    if (x.concepto !== concepto) continue;
    filas += 1;
    cantidad += x.cantidad || 0;
    if (x.valor_intercambio_crudo != null) { interc += Number(x.valor_intercambio_crudo); huboInterc = true; }
    if (x.valor_total_crudo != null) { total += Number(x.valor_total_crudo); huboTotal = true; }
  }
  if (!filas) return null;
  return { cantidad, interc: huboInterc ? interc : null, total: huboTotal ? total : null };
}

// Una fila por regla de cruce del catálogo (Franquicia/Cuenta/Concepto +
// HA22/HA26/HA32 + Total Host/Diferencia/Estado) - mismo diseño de columnas
// que traía gustavo-dev para "Resultados de conciliación", pero cada celda
// sale de un campo que cierre_credibanco_v67 realmente calcula (nunca de un
// endpoint v72/reporte-maestro-diagnostico descartado ni de datos QA
// inventados).
// ---- Resultados de conciliación unificados (Credibanco + Redeban + VISA) ----
// Una sola tabla, como la maqueta v3.0. Cada franquicia sale de su propio
// endpoint (cierre-credibanco, cierre-redeban, conciliacion-visa); acá solo se
// llevan a una fila común, sin recalcular importes ni diferencias.
const FUENTES_HOST = ['HA22', 'HA26', 'HA32'];
const GRUPOS_ESTADO = {
  CONCILIADO: ['Conciliado', 'ok'],
  CON_DIFERENCIA: ['Con diferencia', 'warn'],
  PENDIENTE: ['Pendiente de conciliación', 'info'],
  SIN_INFORMACION: ['Sin información suficiente', 'info'],
  NO_APLICA: ['No aplica', 'info'],
};

function grupoEstado(e) {
  const s = String(e || '');
  if (/^(COINCIDE|CONCILIADO|CUADRA)$/.test(s)) return 'CONCILIADO';
  if (/^(CON_DIFERENCIA|DESCUADRE)$/.test(s)) return 'CON_DIFERENCIA';
  if (s === 'SIN_CONSULTA_HOST') return 'NO_APLICA';
  if (/^(SIN_INFORMACION|FUENTES_NO_DISPONIBLES|DATO_INCOMPLETO|SIN_MOVIMIENTOS_FRANQUICIA|IMPORTES_FRANQUICIA_INCOMPLETOS|INSUMO_FALTANTE|SIN_FILAS_ESTRUCTURA|FECHA_HOST_NO_COINCIDE)$/.test(s)) return 'SIN_INFORMACION';
  return 'PENDIENTE';
}

function labelEstadoOrigen(e) {
  return ESTADO_CONCILIACION_LABEL[e] || ESTADO_VISA_LABEL[e] || e || '—';
}

const TAG_SIN_APROBAR = ' <span class="tag warn" title="La regla no tiene version+evidencia_aprobacion firmadas; este valor es un calculo provisional.">⚠ sin aprobar</span>';
const money = (v) => (v != null ? fmtMoney(v) : '—');

function hostDesdeCredibanco(fuentes, fuenteRegla) {
  const h = {};
  for (const tx of FUENTES_HOST) {
    const f = fuentes[tx];
    h[tx] = f
      ? { debe: f.debe, haber: f.haber, neto: f.neto_debe_menos_haber, movimientos: f.cantidad ?? null, archivos: f.archivos || [], consulta: tx === fuenteRegla, estado: f.estado }
      : { debe: null, haber: null, neto: null, movimientos: null, archivos: [], consulta: tx === fuenteRegla };
  }
  return h;
}

// Redeban y VISA traen la misma forma por cuenta: host[HA22|HA26|HA32] con
// debe/haber/neto/diferencia y "obligatoria" = la fuente que se compara.
function hostDesdeCuadre(host) {
  const h = {};
  for (const tx of FUENTES_HOST) {
    const f = (host || {})[tx] || {};
    h[tx] = { debe: f.debe ?? null, haber: f.haber ?? null, neto: f.neto ?? null, movimientos: f.movimientos ?? null, archivos: f.archivos || [], consulta: !!f.obligatoria, estado: f.estado, diferencia: f.diferencia ?? null };
  }
  return h;
}

function filasCredibanco(d) {
  if (!d) return [];
  const hostPorCuenta = new Map();
  for (const h of d.host_por_cuenta_y_fuente || []) {
    if (!hostPorCuenta.has(h.cuenta)) hostPorCuenta.set(h.cuenta, {});
    hostPorCuenta.get(h.cuenta)[h.fuente] = h;
  }
  return (d.cruces_host_credibanco_diagnosticos || []).map((c) => {
    const concepto = CONCEPTO_REGLA[c.id_regla] || null;
    let total = null;
    if (c.insumo === 'CANT' || c.insumo === 'CAET') total = totalPorConceptoCanje(d.totales_diagnosticos, concepto)?.D ?? null;
    else if (c.insumo === 'DEPO') total = totalPorConceptoDepo(d.depo_agregados_crudos, concepto)?.total ?? null;
    return {
      franquicia: 'CREDIBANCO',
      cuenta: c.cuenta_host || '',
      concepto,
      vlTotal: total,
      valorIntercambio: c.valor_franquicia ?? null,
      valorFranquicia: c.valor_franquicia ?? null,
      host: hostDesdeCredibanco(hostPorCuenta.get(c.cuenta_host) || {}, c.fuente_host),
      totalRechazos: null,
      valorHost: c.valor_host ?? null,
      diferencia: c.diferencia ?? null,
      estado: c.estado || '',
      aprobada: c.aprobada,
      cruce: c,
    };
  });
}

function filasCuadre(franquicia, cuentas, concepto) {
  return (cuentas || []).map((c) => {
    const host = hostDesdeCuadre(c.host);
    const consultada = FUENTES_HOST.find((tx) => host[tx].consulta);
    const valor = c.neto_pmd ?? c.esperado ?? null;
    return {
      franquicia,
      cuenta: c.cuenta,
      concepto: concepto(c),
      vlTotal: valor,
      valorIntercambio: null,
      valorFranquicia: valor,
      host,
      totalRechazos: null,
      valorHost: consultada ? host[consultada].neto : null,
      diferencia: consultada ? host[consultada].diferencia : null,
      estado: c.estado || '',
      aprobada: true,
      origen: c,
    };
  });
}

function construirFilasReporte() {
  const filas = filasCredibanco(ultimoCierreCredibanco);
  const rd = ultimoCierreRedeban;
  if (rd && rd.estado !== 'INSUMO_PMD_FALTANTE') {
    // Las cuentas sin fuente Host definida ("No aplica") van al final, para
    // que las que sí tienen resultado queden arriba (orden estable).
    const redeban = filasCuadre('REDEBAN', rd.cuentas, (c) => `${(c.operaciones || []).length} operaciones PMD`);
    filas.push(...redeban.filter((f) => grupoEstado(f.estado) !== 'NO_APLICA'),
      ...redeban.filter((f) => grupoEstado(f.estado) === 'NO_APLICA'));
  }
  const vd = ultimaConciliacionVisa;
  if (vd) {
    const liq = vd.liquidacion || {};
    const asiento = new Map((liq.asiento || []).map((a) => [a.cuenta, a]));
    filas.push(...filasCuadre('VISA', vd.cuentas, (c) => {
      const a = asiento.get(c.cuenta);
      return a ? ((liq.celdas || {})[a.celda]?.etiqueta || `Asiento ${a.celda}`) : null;
    }));
  }
  return filas;
}

let filasReporte = [];

// "plantilla" (principal): la Plantilla Maestra Credibanco, misma hoja que
// diligencia Operaciones.
// La "resumida" (11 columnas, solo netos) ya no se ofrece como vista: su tabla
// se sigue armando oculta porque los KPI y la trazabilidad salen de ella.
// "mastercard": filas del archivo PMD con la estructura de su hoja (producto,
// nivel, débito, crédito, total), las mismas que usa el cuadre Redeban.
const VISTAS_RESULTADO = ['plantilla', 'mastercard'];
let vistaResultado = 'plantilla';
try {
  const guardada = localStorage.getItem('concilia.vistaResultado');
  if (VISTAS_RESULTADO.includes(guardada)) vistaResultado = guardada;
} catch { /* sin almacenamiento: se usa la vista por defecto */ }

const COLUMNAS_RESULTADO = {
  resumida: ['Franquicia', 'Cuenta', 'VL Total', 'Valor intercambio', 'HA22 Neto', 'HA26 Neto', 'HA32 Neto',
    'Total rechazos', 'Diferencia', 'Estado conciliación', 'Acción'],
};

// Sin movimientos Host en esa fuente se muestra "—" (no hay dato), no 0.
function sinDatoHost(h) {
  return !h || h.neto == null || (h.movimientos === 0 && !(h.archivos || []).length);
}

function celdaHost(f, tx, campo) {
  const h = f.host[tx];
  const txt = sinDatoHost(h) ? '—' : money(h[campo]);
  if (h?.consulta && campo === 'neto') {
    return `<td class="num"><span class="fuenteConsulta" title="Fuente Host que se compara para esta cuenta">${txt}</span></td>`;
  }
  return `<td class="num">${txt}</td>`;
}

function estadoHtml(f) {
  const [txt, cls] = GRUPOS_ESTADO[grupoEstado(f.estado)];
  const origen = labelEstadoOrigen(f.estado);
  const sub = origen && origen !== txt && origen !== '—' ? `<span class="reconCuentaSub">${esc(origen)}</span>` : '';
  return `<span class="tag ${cls}" title="${esc(f.estado)}">${esc(txt)}</span>${f.diferencia != null && f.aprobada === false ? TAG_SIN_APROBAR : ''}${sub}`;
}

function filaReporteHtml(f, i) {
  const cuenta = `<a href="#" onclick="abrirDetalleCuenta(${i});return false;">${esc(f.cuenta || '—')}</a>${f.concepto ? `<span class="reconCuentaSub">${esc(f.concepto)}</span>` : ''}`;
  const host = FUENTES_HOST.map((tx) => celdaHost(f, tx, 'neto')).join('');
  const texto = `${f.cuenta} ${f.concepto || ''}`.toLowerCase();
  return `<tr data-i="${i}" data-franquicia="${esc(f.franquicia)}" data-grupo="${grupoEstado(f.estado)}" data-texto="${esc(texto)}">
      <td>${esc(f.franquicia)}</td><td>${cuenta}</td>
      <td class="num">${money(f.vlTotal)}</td><td class="num">${money(f.valorIntercambio)}</td>${host}
      <td class="num">${money(f.totalRechazos)}</td><td class="num">${money(f.diferencia)}</td><td>${estadoHtml(f)}</td>
      <td><div class="actionbar" style="margin:0;flex-wrap:nowrap">
        <button type="button" class="btn" onclick="abrirDetalleCuenta(${i})">Detalle</button>
        <button type="button" class="btn" onclick="analizarConIA(${i})">Análisis IA</button>
      </div></td></tr>`;
}

function trmCardHtml() {
  const vd = ultimaConciliacionVisa;
  if (!vd) return '';
  const m = (vd.liquidacion?.celdas || {}).M169 || {};
  const hay = m.valor != null;
  return `<div class="trmCard">
      <h4>TRM de la jornada</h4>
      <div class="trmAviso${hay ? ' ok' : ''}">${hay ? `TRM vigente: <b>${numVisa(m.valor, 4)}</b>` : 'TRM pendiente de ingreso manual'}</div>
      <p class="trmJornada">Jornada ${Number(idJornadaConciliacion)} | Fecha contable ${esc(fechaConciliacion || '—')}</p>
      <label class="trmEtiqueta" for="trmJornadaInput">TRM COP/USD (hasta cuatro decimales):</label>
      <div class="trmAviso">${hay ? 'Para corregirla, escribe el valor nuevo y confírmalo.' : 'Ingrese la TRM para confirmar: la liquidación VISA no se calcula hasta confirmarla.'}</div>
      <div class="trmFila">
        <input type="text" inputmode="decimal" id="trmJornadaInput" placeholder="Ejemplo: 3326.9600">
        <button type="button" class="btn" id="btnConfirmarTrm">Confirmar TRM</button>
        <span id="trmMensaje" class="muted" role="status" aria-live="polite"></span>
      </div>
    </div>`;
}

function errorCapturaVisa(detalle) {
  if (detalle === 'TRM_FUERA_DE_RANGO') return 'la TRM debe estar entre 1.000 y 10.000. Revisa la coma o el punto decimal (ej. 3486,37).';
  if (detalle === 'TRM_NO_POSITIVA') return 'la TRM debe ser mayor que cero.';
  if (/^VALOR_INVALIDO/.test(detalle)) return `valor no válido (${detalle.split(':')[1] || ''}). Ej. 3486,37 o 3486.37.`;
  if (/^DEMASIADOS_DECIMALES/.test(detalle)) return `demasiados decimales (${detalle.split(':')[1] || ''}).`;
  return detalle;
}

async function confirmarTrm() {
  const v = (el('trmJornadaInput')?.value || '').trim();
  const msg = el('trmMensaje');
  if (!v) { msg.textContent = 'Escribe la TRM (ej. 4012.3456).'; return; }
  const boton = el('btnConfirmarTrm');
  boton.disabled = true;
  msg.textContent = 'Guardando…';
  let r;
  try {
    r = await apiFetch(`${API}/jornadas/${idJornadaConciliacion}/conciliacion-visa/capturas`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ valores: { M169: v }, observacion: 'TRM confirmada desde Resultados de conciliación' }),
    });
  } catch (e) {
    msg.textContent = `No se pudo guardar: ${e.message || e}`;
    boton.disabled = false;
    return;
  }
  if (!r.ok) {
    let detalle = `HTTP ${r.status}`;
    try { const j = await r.json(); detalle = typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail); } catch { /* sin cuerpo */ }
    msg.textContent = `No se pudo guardar: ${errorCapturaVisa(detalle)}`;
    boton.disabled = false;
    return;
  }
  ultimaConciliacionVisa = await r.json();
  renderConciliacionVisa('TRM guardada desde Resultados de conciliación.');
  renderReporteUnificado();
  toast('TRM confirmada.');
}

function renderReporteUnificado() {
  filasReporte = construirFilasReporte();
  const kp = el('reconKpis');
  const res = el('reconResultados');
  if (!kp || !res) return;
  if (!idJornadaConciliacion) {
    kp.innerHTML = '';
    res.innerHTML = '<div class="emptyDetail">Selecciona una fecha contable en Insumos para ver la conciliación de esta jornada.</div>';
    return;
  }
  const porGrupo = (g) => filasReporte.filter((f) => grupoEstado(f.estado) === g).length;
  // "Incorporados maestro": filas con al menos un movimiento Host cargado.
  const incorporados = filasReporte.filter((f) => FUENTES_HOST.some((tx) => !sinDatoHost(f.host[tx]))).length;
  kp.innerHTML = `<div class="flow summaryFlow">
      <div class="fc"><small>CUENTAS / CRUCES</small><b>${filasReporte.length}</b></div>
      <div class="fc"><small>CONCILIADOS</small><b>${porGrupo('CONCILIADO')}</b></div>
      <div class="fc"><small>DIFERENCIAS</small><b>${porGrupo('CON_DIFERENCIA')}</b></div>
      <div class="fc"><small>INCORPORADOS MAESTRO</small><b>${incorporados}</b></div>
    </div>`;
  const previos = { q: el('reconQ')?.value || '', fr: el('reconFr')?.value || '', st: el('reconSt')?.value || '' };
  const opcionesEstado = Object.entries(GRUPOS_ESTADO).map(([k, [t]]) => `<option value="${k}">${t}</option>`).join('');
  res.innerHTML = `
    <div class="toolbar section" data-solo-resumida>
      <input id="reconQ" class="search" oninput="filterResultadoRows()" placeholder="Buscar cuenta o concepto..." aria-label="Buscar cuenta o concepto">
      <select id="reconFr" class="select" onchange="filterResultadoRows()" aria-label="Filtrar por franquicia">
        <option value="">Todas las franquicias</option>
        <option value="CREDIBANCO">Credibanco</option>
        <option value="REDEBAN">Redeban</option>
        <option value="VISA">Visa</option>
      </select>
      <select id="reconSt" class="select" onchange="filterResultadoRows()" aria-label="Filtrar por estado">
        <option value="">Todos los estados</option>${opcionesEstado}
      </select>
    </div>
    ${trmCardHtml()}
    <div class="reconTitleRow">
      <h3>Reporte Maestro · Cuentas parametrizadas</h3>
      <span class="reconMeta" id="reconMetaTotal" data-solo-resumida></span>
    </div>
    <div class="vistaTabs" role="group" aria-label="Vista de resultados">
      <button type="button" class="vistaTab" data-vista-resultado="plantilla" onclick="cambiarVistaResultado('plantilla')"><b>Visa</b><small>Plantilla Maestra</small></button>
      <button type="button" class="vistaTab" data-vista-resultado="mastercard" onclick="cambiarVistaResultado('mastercard')"><b>Mastercard</b><small>Formato PMD</small></button>
    </div>
    <div id="reconAvisosCobertura"></div>
    <div id="reconVistaPlantilla"></div>
    <div id="reconVistaMastercard"></div>
    <div class="card" style="padding:0" data-solo-resumida><div class="tableScroll"><table class="reconTable"><thead id="reconHead"></thead><tbody id="reconBody"></tbody></table></div></div>
    <p class="filterHint" data-solo-resumida>VL Total: valor de origen de la franquicia (Credibanco: total del concepto; Redeban: neto PMD; Visa: valor esperado del asiento). Valor intercambio: valor de la franquicia que compara la regla Credibanco. Subrayado: la fuente Host que se compara para esa cuenta; HA22, HA26 y HA32 no se suman entre sí. —: no disponible / sin movimientos Host. Total rechazos: sin fuente calculada todavía.</p>
    <div class="actionbar" style="justify-content:flex-end" data-solo-resumida>
      <button type="button" class="btn" onclick="exportarResultadosCsv()">Exportar CSV</button>
      <button type="button" class="btn" onclick="toggleTrazabilidadHost()">Ver trazabilidad Host (${cuentasHostObservadas})</button>
    </div>`;
  el('reconQ').value = previos.q;
  el('reconFr').value = previos.fr;
  el('reconSt').value = previos.st;
  el('btnConfirmarTrm')?.addEventListener('click', () => { void confirmarTrm(); });
  renderTablaResultado();
}

function renderTablaResultado() {
  const head = el('reconHead');
  const body = el('reconBody');
  if (!head || !body) return;
  // La tabla resumida se arma siempre (filtros y CSV la usan); en la vista
  // Plantilla Maestra solo se oculta.
  const cols = COLUMNAS_RESULTADO.resumida;
  head.innerHTML = `<tr>${cols.map((c) => `<th>${esc(c)}</th>`).join('')}</tr>`;
  body.innerHTML = filasReporte.length
    ? filasReporte.map((f, i) => filaReporteHtml(f, i)).join('')
    : `<tr><td colspan="${cols.length}" class="muted">Sin resultados para esta jornada (faltan insumos procesados).</td></tr>`;
  document.querySelectorAll('[data-vista-resultado]').forEach((b) => {
    const activa = b.dataset.vistaResultado === vistaResultado;
    b.classList.toggle('primary', activa);
    b.setAttribute('aria-pressed', String(activa));
  });
  const esPlantilla = vistaResultado === 'plantilla';
  const esMastercard = vistaResultado === 'mastercard';
  const avisos = el('reconAvisosCobertura');
  if (avisos) avisos.innerHTML = avisoCoberturaHtml();
  document.querySelectorAll('#reconResultados [data-solo-resumida]').forEach((x) => { x.hidden = esPlantilla || esMastercard; });
  const mastercard = el('reconVistaMastercard');
  if (mastercard) {
    mastercard.hidden = !esMastercard;
    if (esMastercard) renderVistaMastercardPmd(mastercard);
    else mastercard.replaceChildren();
  }
  const plantilla = el('reconVistaPlantilla');
  if (plantilla) {
    plantilla.hidden = !esPlantilla;
    if (esPlantilla) renderPaginaPlantillaMaestra(plantilla);
    else plantilla.replaceChildren();
  }
  if (esPlantilla || esMastercard) {
    const traz = el('reconTrazabilidad');
    if (traz) traz.hidden = true;
  }
  filterResultadoRows();
}

function cambiarVistaResultado(vista) {
  if (!VISTAS_RESULTADO.includes(vista)) return;
  vistaResultado = vista;
  try { localStorage.setItem('concilia.vistaResultado', vista); } catch { /* opcional */ }
  renderTablaResultado();
}

function filterResultadoRows() {
  const q = (el('reconQ')?.value || '').toLowerCase().trim();
  const fr = el('reconFr')?.value || '';
  const st = el('reconSt')?.value || '';
  let visibles = 0;
  let conciliadas = 0;
  let diferencias = 0;
  document.querySelectorAll('#reconBody tr[data-i]').forEach((r) => {
    const ver = (!q || (r.dataset.texto || '').includes(q)) && (!fr || r.dataset.franquicia === fr) && (!st || r.dataset.grupo === st);
    r.style.display = ver ? '' : 'none';
    if (!ver) return;
    visibles += 1;
    if (r.dataset.grupo === 'CONCILIADO') conciliadas += 1;
    if (r.dataset.grupo === 'CON_DIFERENCIA') diferencias += 1;
  });
  const meta = el('reconMetaTotal');
  if (meta) meta.textContent = `${visibles} cuentas · ${conciliadas} conciliadas · ${diferencias} con diferencia`;
}

// CSV para Excel en español: separador ";", coma decimal y BOM UTF-8.
// Exporta la vista activa y solo las filas que dejan ver los filtros.
function celdaCsv(v) {
  if (v == null || v === '') return '';
  let s = String(v);
  if (/^[=+\-@\t\r]/.test(s)) s = `'${s}`; // evita que Excel lo tome como fórmula
  return /[;"\n\r]/.test(s) ? `"${s.replaceAll('"', '""')}"` : s;
}
function numeroCsv(v) {
  if (v == null || v === '') return '';
  const n = Number(v);
  return Number.isFinite(n) ? String(n).replace('.', ',') : '';
}

function textoEstadoCsv(estado) {
  const grupo = GRUPOS_ESTADO[grupoEstado(estado)][0];
  const origen = labelEstadoOrigen(estado);
  return origen === grupo || origen === '—' ? grupo : `${grupo} (${origen})`;
}

function exportarResultadosCsv() {
  const visibles = [...document.querySelectorAll('#reconBody tr[data-i]')]
    .filter((r) => r.style.display !== 'none')
    .map((r) => filasReporte[Number(r.dataset.i)]);
  if (!visibles.length) { toast('No hay filas para exportar.'); return; }
  const host = (f, tx, campo) => (sinDatoHost(f.host[tx]) ? '' : numeroCsv(f.host[tx][campo]));
  const cols = ['Franquicia', 'Cuenta', 'Concepto', ...COLUMNAS_RESULTADO.resumida.slice(2).filter((c) => c !== 'Acción')];
  const filas = visibles.map((f) => {
    const hostCols = FUENTES_HOST.map((tx) => host(f, tx, 'neto'));
    return [celdaCsv(f.franquicia), celdaCsv(f.cuenta), celdaCsv(f.concepto), numeroCsv(f.vlTotal), numeroCsv(f.valorIntercambio),
      ...hostCols, numeroCsv(f.totalRechazos), numeroCsv(f.diferencia),
      celdaCsv(textoEstadoCsv(f.estado))].join(';');
  });
  const csv = [cols.map(celdaCsv).join(';'), ...filas].join('\r\n');
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob(['﻿' + csv], { type: 'text/csv;charset=utf-8' }));
  a.download = `Conciliacion_${fechaConciliacion || 'sin_fecha'}_${vistaResultado}.csv`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  toast(`Exportadas ${visibles.length} filas (${vistaResultado}).`);
}

// "Ver trazabilidad Host": muestra debajo de los resultados la tabla de
// cuentas Host observadas (se arma oculta en el diagnóstico Credibanco).
function toggleTrazabilidadHost() {
  const destino = el('reconTrazabilidad');
  if (!destino) return;
  if (!destino.hidden) { destino.hidden = true; return; }
  const card = el('trazabilidadHostCard');
  if (!card) { toast('Sin diagnóstico Credibanco para esta jornada.', true); return; }
  destino.replaceChildren(card);
  destino.hidden = false;
  destino.scrollIntoView({ behavior: 'smooth', block: 'start' });
}

// "Análisis IA": le pregunta al Agente IA por la cuenta de la fila (ver agente.js).
function analizarConIA(i) {
  const f = filasReporte[i];
  if (!f) return;
  go('ia', document.querySelectorAll('.nav button')[2]);
  preguntarAgente(`Analiza la cuenta ${f.cuenta} de ${f.franquicia} en la jornada ${fechaConciliacion}: `
    + 'de qué se compone, por qué está en ese estado y, si hay diferencia, qué la podría explicar.');
}

function filterCruceRows() {
  const q = (el('cruceQ')?.value || '').toLowerCase();
  const st = el('cruceSt')?.value || '';
  document.querySelectorAll('#cruceBody tr').forEach((r) => {
    const okq = !q || (r.dataset.cuenta || '').toLowerCase().includes(q);
    const okst = !st || r.dataset.estado === st;
    r.style.display = okq && okst ? 'table-row' : 'none';
  });
}

// Página completa de detalle por cuenta (maqueta v3.0): A. Contabilidad
// interna · Host, B. Insumos externos, C. Resultado de conciliación y
// Evidencias de origen. Sirve para las tres franquicias.
let detalleCuentaOrigenScrollY = 0;
let detalleCuentaActual = null; // cuenta abierta, para volver a ella al refrescar

function mostrarPanelDetalleCuenta() {
  detalleCuentaOrigenScrollY = window.scrollY;
  document.querySelectorAll('.panel').forEach((p) => p.classList.remove('active'));
  el('detalleCuentaCredibanco').classList.add('active');
  window.scrollTo(0, 0);
}

function abrirDetalleCuenta(i) {
  const f = filasReporte[i];
  if (!f) return;
  mostrarPanelDetalleCuenta();
  renderDetalleCuenta(f);
}

// Desde la tabla de cuentas Host observadas (diagnóstico Credibanco): usa la
// fila del reporte si la cuenta tiene regla; si no, solo el lado Host.
function abrirDetalleCuentaCredibanco(cuenta) {
  const i = filasReporte.findIndex((f) => f.franquicia === 'CREDIBANCO' && f.cuenta === cuenta);
  if (i >= 0) { abrirDetalleCuenta(i); return; }
  const fuentes = {};
  for (const h of ultimoCierreCredibanco?.host_por_cuenta_y_fuente || []) {
    if (h.cuenta === cuenta) fuentes[h.fuente] = h;
  }
  mostrarPanelDetalleCuenta();
  renderDetalleCuenta({ franquicia: 'CREDIBANCO', cuenta, concepto: null, host: hostDesdeCredibanco(fuentes, null), cruce: null });
}

// Desde una fila de la Plantilla Maestra: mismo detalle de cuenta, más la
// sección con las filas de la plantilla que usan esa cuenta.
let filasPlantillaActual = [];
function abrirDetallePlantilla(fila) {
  const pf = filasPlantillaActual.find((x) => x.fila === fila);
  if (!pf?.cuenta) return;
  const i = filasReporte.findIndex((f) => f.franquicia === 'CREDIBANCO' && f.cuenta === pf.cuenta);
  let base = filasReporte[i];
  if (!base) {
    const fuentes = {};
    for (const h of ultimoCierreCredibanco?.host_por_cuenta_y_fuente || []) {
      if (h.cuenta === pf.cuenta) fuentes[h.fuente] = h;
    }
    base = { franquicia: 'CREDIBANCO', cuenta: pf.cuenta, concepto: null, host: hostDesdeCredibanco(fuentes, null), cruce: null };
  }
  mostrarPanelDetalleCuenta();
  renderDetalleCuenta({ ...base, concepto: pf.concepto, plantillaFila: fila });
}

function estadoFilaPlantillaCuenta(x, conValor) {
  if (conValor) return x.fuente === 'VISA' ? tagVisa(x.estado) : tagPlantilla(x.estado, x.formula);
  if (x.sinDevolucion) return TAG_SIN_DEVOLUCION;
  return '<span class="tag info">Sin fuente automática</span>';
}

function creditoFilaPlantillaCuenta(x, conValor) {
  if (x.g65?.valor != null) return `<i title="Candidato MPLS5434: no suma">${money(x.g65.valor)}</i>`;
  return conValor ? money(x.credito) : '—';
}

function seccionPlantillaCuenta(f) {
  const filas = filasPlantillaActual.filter((x) => x.tipo === 'linea' && x.cuenta === f.cuenta);
  const html = filas.map((x) => {
    const conValor = x.fuente != null;
    const estado = estadoFilaPlantillaCuenta(x, conValor);
    const origen = [x.notaMotor, x.formula, x.nota].filter(Boolean).map(esc).join('<br>');
    const sel = x.fila === f.plantillaFila ? ' style="background:#fff8e1"' : '';
    return `<tr${sel}><td class="num">${x.fila}</td><td>${esc(x.concepto)}</td><td class="num">${conValor ? money(x.debito) : '—'}</td>
      <td class="num">${creditoFilaPlantillaCuenta(x, conValor)}</td>
      <td>${esc(x.g65 ? 'MPLS5434' : (x.fuente || ''))}</td><td>${x.g65 ? tagG65(x.g65) : estado}</td><td class="muted">${origen || '—'}</td></tr>`;
  }).join('');
  return `<div class="card section">
      <h3>Plantilla Maestra · fila ${Number(f.plantillaFila)}</h3>
      <p class="friendlyNote">Filas de la Plantilla Maestra con la cuenta ${esc(f.cuenta)} (resaltada la que abriste). Las de captura manual cuentan como 0 hasta que el sistema tenga su fuente.</p>
      <div class="tableScroll"><table class="reconTable"><thead><tr><th>Fila</th><th>Concepto</th><th>Débito</th><th>Crédito</th><th>Fuente</th><th>Estado</th><th>Origen / fórmula</th></tr></thead>
      <tbody>${html}</tbody></table></div>
    </div>`;
}

function volverAConciliacion() {
  document.querySelectorAll('.panel').forEach((p) => p.classList.remove('active'));
  el('conciliacion').classList.add('active');
  requestAnimationFrame(() => window.scrollTo(0, detalleCuentaOrigenScrollY));
}
el('btnVolverConciliacion')?.addEventListener('click', volverAConciliacion);

// Sección B Credibanco: nunca se atribuye un total global de CAET/CANT a una
// cuenta (el motor no lo hace sin regla aprobada), salvo DEPO, donde
// agrupar_depo() ya calcula una cuenta_host_candidata explícita por fila.
function seccionBCredibanco(d, cuenta, cruce) {
  if (cruce && (cruce.insumo === 'CAET' || cruce.insumo === 'CANT')) {
    const filasHtml = (d.totales_diagnosticos || [])
      .map((t) => `<tr><td>${esc(t.A)}</td><td>${esc((t.insumos || []).join(', '))}</td><td class="num">${t.B ?? '—'}</td><td class="num">${money(t.C)}</td><td class="num">${money(t.D)}</td></tr>`)
      .join('');
    return `
      <h3>B. Insumos externos · CAET/CANT</h3>
      <p class="friendlyNote">Totales globales de origen por concepto persistido. No atribuidos automáticamente a esta cuenta: la regla de cruce es la única atribución aprobable. No sumar CAET y CANT entre sí.</p>
      <div class="tableScroll"><table class="reconTable"><thead><tr><th>Concepto</th><th>Insumo</th><th>Cantidad</th><th>VL Interc</th><th>VL Total</th></tr></thead>
      <tbody>${filasHtml || '<tr><td colspan="5" class="muted">Sin totales disponibles.</td></tr>'}</tbody></table></div>`;
  }
  if (cruce && cruce.insumo === 'PLANTILLA') {
    const p = d.plantilla_maestra || {};
    const recibido = (p.bloques || []).find((b) => b.codigo === 'TOTAL_CANJE_RECIBIDO') || { filas: [] };
    const i57 = (p.controles || {}).I57_CUENTA_302 || {};
    const filasHtml = recibido.filas
      .filter((f) => f.fila >= 57 && f.fila <= 62)
      .map((f) => `<tr><td class="num">${f.fila}</td><td>${esc(f.concepto)}</td><td class="num">${money(f.debito)}</td><td class="num">${money(f.credito)}</td><td><span class="tag ${badgeForPlantilla(f.estado)}" title="${esc(f.formula_excel || '')}">${esc(f.estado)}</span></td></tr>`)
      .join('');
    return `
      <h3>B. Insumos externos · Plantilla Maestra filas 57 a 62</h3>
      <p class="friendlyNote">Neto I57 = F57 − G58 − G59 − G61 − G60 + F62 = <b>${money(i57.valor)}</b>. Es el valor de franquicia que se compara contra HA32 de esta cuenta (nota de la Plantilla: "VALI CTA 302 HA 32").</p>
      <div class="tableScroll"><table class="reconTable"><thead><tr><th>Fila</th><th>Concepto</th><th>Débito</th><th>Crédito</th><th>Estado</th></tr></thead>
      <tbody>${filasHtml || '<tr><td colspan="5" class="muted">Sin filas de la Plantilla.</td></tr>'}</tbody></table></div>`;
  }
  if (cruce && cruce.insumo === 'DEPO') {
    const filasHtml = (d.depo_agregados_crudos || [])
      .filter((x) => x.cuenta_host_candidata === cuenta)
      .map((x) => `<tr><td>${esc(x.concepto || x.concepto_persistido || '—')}</td><td class="num">${x.cantidad ?? '—'}</td><td class="num">${money(x.valor_total_crudo)}</td><td class="num">${money(x.valor_intercambio_crudo)}</td><td><span class="tag ${badgeFor(x.estado)}">${esc(x.estado)}</span></td></tr>`)
      .join('');
    return `
      <h3>B. Insumos externos · DEPO</h3>
      <p class="friendlyNote">Filas de DEPO cuya cuenta candidata (calculada por el motor a partir del concepto AU) coincide con esta cuenta. Candidato, no homologación aprobada.</p>
      <div class="tableScroll"><table class="reconTable"><thead><tr><th>Concepto</th><th>Cantidad</th><th>Valor total crudo</th><th>Valor intercambio crudo</th><th>Estado</th></tr></thead>
      <tbody>${filasHtml || '<tr><td colspan="5" class="muted">Sin filas DEPO candidateadas a esta cuenta.</td></tr>'}</tbody></table></div>`;
  }
  return '<h3>B. Insumos externos · CREDIBANCO</h3><p class="muted">Sin regla de cruce asociada a esta cuenta; no hay insumo externo que mostrar aquí todavía.</p>';
}

function seccionBRedeban(f) {
  const c = f.origen || {};
  const ops = c.operaciones || [];
  const filasOps = ops.map((o) => `<tr><td class="num">${o.fila}</td><td>${esc(o.codigo_pmd)}</td><td>${esc(o.nombre_operacion || '')}</td><td>${esc(o.tipo || '')}</td><td class="num">${money(o.debito)}</td><td class="num">${money(o.credito)}</td><td class="num">${money(o.neto)}</td></tr>`).join('');
  const manual = (c.filas_captura_manual || []).length
    ? `<p class="filterHint">Filas de captura manual en ESTRUCTURA (no calculadas): ${(c.filas_captura_manual || []).map(Number).join(', ')}.</p>` : '';
  return `
    <h3>B. Insumos externos · REDEBAN</h3>
    <div class="tableScroll"><table class="reconTable"><thead><tr><th>Insumo</th><th>Débito</th><th>Crédito</th><th>Importe origen (neto)</th><th>Estado</th></tr></thead>
    <tbody><tr><td>PMD · ${Number(c.filas_estructura || 0)} filas de ESTRUCTURA</td><td class="num">${money(c.debito)}</td><td class="num">${money(c.credito)}</td><td class="num">${money(c.neto_pmd)}</td><td>${tagRedeban(c.estado)}</td></tr></tbody></table></div>
    ${manual}
    <details class="section"><summary style="cursor:pointer"><b>Operaciones PMD de la cuenta</b> <span class="tag info">${ops.length}</span></summary>
      <div class="tableScroll"><table class="reconTable"><thead><tr><th>Fila</th><th>Código PMD</th><th>Operación</th><th>Tipo</th><th>Débito</th><th>Crédito</th><th>Neto</th></tr></thead>
      <tbody>${filasOps || '<tr><td colspan="7" class="muted">Sin operaciones PMD para esta cuenta.</td></tr>'}</tbody></table></div>
    </details>`;
}

function seccionBVisa(f) {
  const vd = ultimaConciliacionVisa || {};
  const liq = vd.liquidacion || {};
  const celdas = liq.celdas || {};
  const filas = (liq.asiento || []).filter((a) => a.cuenta === f.cuenta).map((a) => {
    const c = celdas[a.celda] || {};
    return `<tr><td>Liquidación VISA · ${esc(c.etiqueta || a.celda)} (${esc(a.celda)}, fila ${Number(a.fila)})</td><td class="num">${money(a.valor)}</td><td>${esc(a.naturaleza || a.naturaleza_plantilla || '—')}</td><td>${tagVisa(c.estado)}</td></tr>`;
  }).join('');
  const insumos = vd.insumos || {};
  return `
    <h3>B. Insumos externos · VISA</h3>
    <div class="tableScroll"><table class="reconTable"><thead><tr><th>Insumo</th><th>Importe origen</th><th>Naturaleza</th><th>Estado</th></tr></thead>
    <tbody>${filas || '<tr><td colspan="4" class="muted">Sin asiento de liquidación para esta cuenta.</td></tr>'}</tbody></table></div>
    <p class="filterHint">Insumos de la liquidación: VSS ${insumos.VSS ? 'procesado' : 'faltante'} · Posición Neta (International SS) ${insumos.ISS ? 'procesado' : 'faltante'}. La TRM se confirma en "TRM de la jornada", en Resultados de conciliación.</p>`;
}

// Sección C para Redeban/VISA: la diferencia la calcula el motor por fuente;
// se muestran las tres y se resalta la que se compara.
function resultadoCuadre(f) {
  const consultada = FUENTES_HOST.find((tx) => f.host[tx].consulta);
  const g = grupoEstado(f.estado);
  const conclusiones = {
    CONCILIADO: 'Cuenta conciliada: la fuente Host que se compara coincide con el valor de la franquicia.',
    CON_DIFERENCIA: `Diferencia pendiente de ${money(f.diferencia)}${consultada ? ` contra ${consultada}` : ''}. No sumar fuentes Host.`,
    NO_APLICA: 'La plantilla no define una fuente Host para comparar esta cuenta.',
    SIN_INFORMACION: 'Sin información suficiente para conciliar esta cuenta.',
    PENDIENTE: `Pendiente de conciliación: ${labelEstadoOrigen(f.estado)}.`,
  };
  const filas = FUENTES_HOST.map((tx) => {
    const h = f.host[tx];
    return `<tr><td>${tx}${h.consulta ? ' <span class="tag info">Se compara</span>' : ''}</td><td class="num">${money(f.valorFranquicia)}</td><td class="num">${sinDatoHost(h) ? '—' : money(h.neto)}</td><td class="num">${money(h.diferencia)}</td><td>${tagVisa(h.estado)}</td></tr>`;
  }).join('');
  return `
    <h3>C. Resultado de conciliación</h3>
    <p class="friendlyNote"><span class="tag ${GRUPOS_ESTADO[g][1]}">${esc(GRUPOS_ESTADO[g][0])}</span> ${esc(conclusiones[g])}</p>
    <div class="tableScroll"><table class="reconTable"><thead><tr><th>Fuente Host</th><th>Valor franquicia</th><th>Neto Host</th><th>Diferencia</th><th>Estado</th></tr></thead>
    <tbody>${filas}</tbody></table></div>
    <p class="filterHint">Diferencia calculada por el motor para cada fuente por separado. Una diferencia no genera asientos contables automáticos.</p>`;
}

function evidenciasHtml(f, crucesCuenta) {
  const evid = new Map();
  const add = (id, etiqueta) => { if (id != null && !evid.has(Number(id))) evid.set(Number(id), etiqueta); };
  for (const tx of FUENTES_HOST) (f.host[tx]?.archivos || []).forEach((id) => add(id, tx));
  if (f.franquicia === 'CREDIBANCO') {
    for (const c of crucesCuenta || []) (c.archivos_origen || []).forEach((id) => add(id, c.insumo));
  } else if (f.franquicia === 'VISA') {
    const vd = ultimaConciliacionVisa || {};
    ((vd.vss || {}).liquidaciones || []).forEach((l) => add(l.id_archivo, 'VSS'));
    (vd.iss || []).forEach((x) => add(x.id_archivo, 'Posición Neta'));
  } else if (f.franquicia === 'REDEBAN' && jornadaActual?.idJornada === idJornadaConciliacion) {
    (jornadaActual.insumos || []).filter((x) => x.tipoInsumo === 'PMD').forEach((x) => add(x.idArchivo, 'PMD'));
  }
  if (!evid.size) return '<p class="muted">Sin archivos de evidencia asociados a esta cuenta.</p>';
  return `<div class="evidencias">${[...evid].map(([id, etiqueta]) => `<button type="button" class="btn" onclick="abrirDetalle(${id},'detalleCuentaCredibanco')" title="Archivo ${id}">Ver ${esc(etiqueta)}</button>`).join('')}</div>`;
}

function renderDetalleCuenta(f) {
  detalleCuentaActual = { franquicia: f.franquicia, cuenta: f.cuenta, concepto: f.concepto, plantillaFila: f.plantillaFila };
  const cont = el('detalleCuentaCredibancoContent');
  if (!cont) return;
  const filasA = FUENTES_HOST.map((tx) => {
    const h = f.host[tx] || {};
    const sin = sinDatoHost(h);
    return `<tr><td>${tx}${h.consulta ? ' <span class="tag info">Se compara</span>' : ''}</td><td class="num">${sin ? '—' : money(h.debe)}</td><td class="num">${sin ? '—' : money(h.haber)}</td><td class="num">${sin ? '—' : money(h.neto)}</td><td class="num">${h.movimientos ?? '—'}</td></tr>`;
  }).join('');
  let seccionB;
  let seccionC;
  let crucesCuenta = [];
  if (f.franquicia === 'CREDIBANCO') {
    const d = ultimoCierreCredibanco;
    crucesCuenta = (d?.cruces_host_credibanco_diagnosticos || []).filter((c) => c.cuenta_host === f.cuenta);
    seccionB = d ? seccionBCredibanco(d, f.cuenta, f.cruce || crucesCuenta[0] || null) : '<h3>B. Insumos externos</h3><p class="muted">Sin diagnóstico Credibanco.</p>';
    seccionC = renderResultadoCuenta(crucesCuenta);
  } else if (f.franquicia === 'REDEBAN') {
    seccionB = seccionBRedeban(f);
    seccionC = resultadoCuadre(f);
  } else {
    seccionB = seccionBVisa(f);
    seccionC = resultadoCuadre(f);
  }
  cont.innerHTML = `
    <div class="head"><div><h1>Detalle de conciliación · ${esc(f.cuenta)}</h1><p>${esc(f.franquicia)}${f.concepto ? ` · ${esc(f.concepto)}` : ''} · Fecha contable ${esc(fechaConciliacion || '—')}</p></div></div>
    ${f.plantillaFila ? seccionPlantillaCuenta(f) : ''}
    ${f.cuenta === '196095001830' && ultimoCierreCredibanco?.plantilla_maestra?.rechazos_g65 ? seccionRechazosG65(ultimoCierreCredibanco.plantilla_maestra.rechazos_g65) : ''}
    <div class="card section">
      <h3>A. Contabilidad interna · Host</h3>
      <p class="friendlyNote">Neto = Debe − Haber. HA22, HA26 y HA32 no se suman entre sí.</p>
      <div class="tableScroll"><table class="reconTable"><thead><tr><th>Fuente</th><th>Debe</th><th>Haber</th><th>Neto</th><th>Movimientos</th></tr></thead>
      <tbody>${filasA}</tbody></table></div>
    </div>
    <div class="card section">${seccionB}</div>
    <div class="card section">${seccionC}</div>
    <div class="card section"><h3>Evidencias de origen</h3>${evidenciasHtml(f, crucesCuenta)}</div>`;
}

// Sección C: resultado de cada regla de cruce de la cuenta (franquicia vs la
// fuente Host que define la regla). Las diferencias de reglas distintas no se
// suman: cada una compara un lado distinto (p. ej. consignados vs Debe y
// reversiones vs Haber).
function renderResultadoCuenta(crucesCuenta) {
  if (!crucesCuenta.length) {
    return '<h3>C. Resultado de conciliación</h3><p class="muted">Sin regla de cruce para esta cuenta: no hay resultado que calcular todavía.</p>';
  }
  const conciliadas = crucesCuenta.filter((c) => c.estado === 'COINCIDE').length;
  const conDiferencia = crucesCuenta.filter((c) => c.estado === 'CON_DIFERENCIA').length;
  const sinResultado = crucesCuenta.length - conciliadas - conDiferencia;
  let conclusion;
  let tipo;
  if (conciliadas === crucesCuenta.length) {
    conclusion = 'Cuenta conciliada: todas las reglas coinciden con Host (diferencia 0).';
    tipo = 'ok';
  } else if (conDiferencia) {
    conclusion = `${conDiferencia} de ${crucesCuenta.length} regla(s) con diferencia. Revisar la evidencia de origen y la fuente Host de cada una.`;
    tipo = 'warn';
  } else {
    conclusion = 'Sin resultado calculable: falta información o la regla no se pudo evaluar (ver estado).';
    tipo = 'info';
  }
  if (sinResultado && conDiferencia) conclusion += ` ${sinResultado} regla(s) sin resultado calculable.`;
  const archivos = (ids) => (ids || []).map((id) => `<button type="button" class="btn" onclick="abrirDetalle(${Number(id)},'detalleCuentaCredibanco')">${Number(id)}</button>`).join(' ') || '—';
  const filas = crucesCuenta.map((c) => `<tr>
      <td>${esc(c.id_regla)}<br><small class="muted">v${esc(c.version || '?')}</small></td>
      <td>${esc(CONCEPTO_REGLA[c.id_regla] || '—')}</td>
      <td>${esc(c.insumo || '—')}</td>
      <td>${esc(c.fuente_host || '—')}</td>
      <td class="num">${money(c.valor_franquicia)}</td>
      <td class="num">${money(c.valor_host)}</td>
      <td class="num">${money(c.diferencia)}</td>
      <td><span class="tag ${badgeFor(c.estado)}" title="${esc(c.estado || '')}">${esc(labelEstadoConciliacion(c.estado))}</span>${c.diferencia != null && c.aprobada === false ? TAG_SIN_APROBAR : ''}</td>
      <td>${archivos(c.archivos_origen)}</td>
      <td>${archivos(c.archivo_host)}</td>
    </tr>`).join('');
  return `
    <h3>C. Resultado de conciliación</h3>
    <p class="friendlyNote"><span class="tag ${tipo}">${conciliadas} conciliada(s) · ${conDiferencia} con diferencia · ${sinResultado} sin resultado</span> ${esc(conclusion)}</p>
    <div class="tableScroll"><table class="reconTable"><thead><tr><th>Regla</th><th>Concepto</th><th>Insumo</th><th>Fuente Host</th><th>Valor franquicia</th><th>Valor Host</th><th>Diferencia</th><th>Estado</th><th>Archivo origen</th><th>Archivo Host</th></tr></thead>
    <tbody>${filas}</tbody></table></div>
    <p class="filterHint">Diferencia = valor franquicia − valor Host de la fuente indicada. Las diferencias de reglas distintas no se suman entre sí. Una diferencia no genera asientos contables automáticos.</p>`;
}

async function cargarCierreCredibanco() {
  const cont = el('cierreCredibancoContent');
  if (!cont) return;
  ultimoCierreCredibanco = null;
  if (!idJornadaConciliacion) {
    cont.innerHTML = '<div class="emptyDetail">Selecciona una fecha contable para ver el diagnóstico Credibanco de esta jornada.</div>';
    return;
  }
  cont.innerHTML = '<div class="emptyDetail">Cargando diagnóstico…</div>';
  let r;
  try {
    r = await apiFetch(`${API}/jornadas/${idJornadaConciliacion}/cierre-credibanco`);
  } catch (e) {
    cont.innerHTML = `<div class="emptyDetail">No se pudo cargar el diagnóstico: ${esc(e.message || e)}</div>`;
    return;
  }
  if (!r.ok) {
    cont.innerHTML = `<div class="emptyDetail">No se pudo cargar el diagnóstico (HTTP ${r.status}).</div>`;
    return;
  }
  const d = await r.json();
  ultimoCierreCredibanco = d;
  await cargarCapturasPlantilla();
  const pendRows = (d.pendientes || [])
    .map((p) => `<tr><td>${esc(p.codigo || p.estado || '')}</td><td>${esc(p.detalle || p.mensaje || JSON.stringify(p))}</td></tr>`)
    .join('');

  const cruces = d.cruces_host_credibanco_diagnosticos || [];
  const filasHost = construirFilasHost(d.host_por_cuenta_y_fuente, cruces);
  cuentasHostObservadas = filasHost.length;

  const cruceRows = filasHost
    .map((row) => {
      const cruce = row.cruce;
      const estadoFila = cruce ? cruce.estado : Object.values(row.fuentes)[0]?.estado;
      const idArchivo = (row.fuentes.HA22 || row.fuentes.HA26 || row.fuentes.HA32)?.archivos?.[0];
      const accion = idArchivo != null
        ? `<button type="button" class="btn" onclick="abrirDetalle(${Number(idArchivo)},'conciliacion')">Ver evidencia</button>`
        : '—';
      const cuentaJs = JSON.stringify(row.cuenta);
      return `<tr data-cuenta="${esc(row.cuenta)}" data-estado="${esc(estadoFila || '')}">
        <td><a href="#" onclick="abrirDetalleCuentaCredibanco(${esc(cuentaJs)});return false;">${esc(row.cuenta)}</a></td>
        <td class="num">${celdaFuente(row.fuentes, 'HA22', 'debe')}</td>
        <td class="num">${celdaFuente(row.fuentes, 'HA22', 'haber')}</td>
        <td class="num">${celdaFuente(row.fuentes, 'HA22', 'neto_debe_menos_haber')}</td>
        <td class="num">${celdaFuente(row.fuentes, 'HA26', 'debe')}</td>
        <td class="num">${celdaFuente(row.fuentes, 'HA26', 'haber')}</td>
        <td class="num">${celdaFuente(row.fuentes, 'HA26', 'neto_debe_menos_haber')}</td>
        <td class="num">${celdaFuente(row.fuentes, 'HA32', 'debe')}</td>
        <td class="num">${celdaFuente(row.fuentes, 'HA32', 'haber')}</td>
        <td class="num">${celdaFuente(row.fuentes, 'HA32', 'neto_debe_menos_haber')}</td>
        <td>${cruce ? esc(cruce.id_regla) : '<span class="muted">Sin regla</span>'}</td>
        <td class="num">${cruce && cruce.valor_franquicia != null ? fmtMoney(cruce.valor_franquicia) : '—'}</td>
        <td class="num">${cruce && cruce.diferencia != null ? fmtMoney(cruce.diferencia) : '—'}</td>
        <td><span class="tag ${badgeFor(estadoFila)}" title="${esc(estadoFila || '')}">${esc(labelEstadoConciliacion(estadoFila))}</span>${cruce && cruce.diferencia != null && cruce.aprobada === false ? ' <span class="tag warn" title="La regla no tiene version+evidencia_aprobacion firmadas; este valor es un calculo provisional.">⚠ sin aprobar</span>' : ''}</td>
        <td>${accion}</td>
      </tr>`;
    })
    .join('');

  cont.innerHTML = `
    <div class="card section" id="trazabilidadHostCard">
      <div class="title">Cuentas Host observadas <span class="muted">(${filasHost.length})</span></div>
      <div class="toolbar">
        <input id="cruceQ" class="search" onkeyup="filterCruceRows()" placeholder="Buscar cuenta..." aria-label="Buscar cuenta Host">
        <select id="cruceSt" class="select" onchange="filterCruceRows()" aria-label="Filtrar por estado">
          <option value="">Todos los estados</option>
          <option value="PENDIENTE_HOMOLOGACION_NATURALEZA_Y_FUENTE">Pendiente homologación</option>
          <option value="PENDIENTE_APROBACION_REGLA">Pendiente aprobación regla</option>
          <option value="BLOQUEADO_SINTETICO">Bloqueado sintético</option>
          <option value="DATO_INCOMPLETO">Dato incompleto</option>
          <option value="COINCIDE">Coincide</option>
          <option value="CON_DIFERENCIA">Con diferencia</option>
        </select>
      </div>
      <div class="filterHint">Diagnóstico por cuenta Host, nunca homologación contable. HA22/HA26/HA32 no se suman entre sí. "Sin regla" = cuenta observada en Host sin regla de cruce aprobada todavía.</div>
      <div class="tableScroll"><table class="reconTable"><thead><tr>
        <th>Cuenta</th><th>HA22 Debe</th><th>HA22 Haber</th><th>HA22 Neto</th>
        <th>HA26 Debe</th><th>HA26 Haber</th><th>HA26 Neto</th>
        <th>HA32 Debe</th><th>HA32 Haber</th><th>HA32 Neto</th>
        <th>Regla</th><th>Valor Franquicia</th><th>Diferencia</th><th>Estado</th><th>Acción</th>
      </tr></thead><tbody id="cruceBody">${cruceRows || '<tr><td colspan="15" class="muted">Sin cuentas Host observadas.</td></tr>'}</tbody></table></div>
    </div>
    ${renderPlantillaMaestra(d.plantilla_maestra)}
    <div class="card section">
      <div class="title">Pendientes (${(d.pendientes || []).length})</div>
      <div class="tableScroll"><table><thead><tr><th>Código</th><th>Detalle</th></tr></thead>
      <tbody>${pendRows || '<tr><td colspan="2" class="muted">Sin pendientes.</td></tr>'}</tbody></table></div>
    </div>`;
  renderTablaResultado();
}

// ---- Plantilla Maestra (hoja PLANTILLA (2)) reproducida por el backend ----
// Cada bloque corresponde a un subtotal de la Plantilla (filas 42, 56, 98, 122).
// Las filas de captura manual se listan aparte: en Excel las llena Operaciones
// y aquí cuentan como vacías, igual que en los SUM de la Plantilla.
function badgeForPlantilla(estado) {
  const e = String(estado || '');
  if (e === 'CALCULADO') return 'ok';
  if (/^(SIN_DATO_EXCEL|VALOR_FIJO_EXCEL|CELDA_MANUAL_VACIA|SIN_MOVIMIENTO_HOST)/.test(e)) return 'info';
  return 'warn';
}

function renderPlantillaMaestra(p) {
  if (!p) return '';
  const bloques = (p.bloques || []).map((b) => {
    const filas = (b.filas || [])
      .map((f) => `<tr>
          <td class="num">${f.fila}</td>
          <td>${esc(f.cuenta)}</td>
          <td>${esc(f.concepto)}</td>
          <td class="num">${f.debito != null ? fmtMoney(f.debito) : '—'}</td>
          <td class="num">${f.credito != null ? fmtMoney(f.credito) : '—'}</td>
          <td><span class="tag ${badgeForPlantilla(f.estado)}" title="${esc(f.nota ? `${f.nota} · ${f.formula_excel}` : f.formula_excel || '')}">${esc(f.estado)}</span></td>
        </tr>`)
      .join('');
    const manuales = (b.filas_captura_manual || [])
      .map((m) => `<tr><td class="num">${m.fila}</td><td>${esc(m.cuenta)}</td><td>${esc(m.concepto)}</td></tr>`)
      .join('');
    const aviso = b.subtotal_completo
      ? ''
      : `<p class="filterHint">⚠ Subtotal parcial: las filas ${esc((b.filas_sin_valor || []).join(', '))} no tienen valor y no entran en la suma.</p>`;
    return `<details class="section">
        <summary style="cursor:pointer"><b>${esc(b.titulo)}</b> <span class="muted">· subtotal fila ${b.fila_subtotal}: Débito ${fmtMoney(b.subtotal_debito)} · Crédito ${fmtMoney(b.subtotal_credito)}</span></summary>
        <div class="tableScroll"><table class="reconTable"><thead><tr>
          <th>Fila</th><th>Cuenta</th><th>Concepto</th><th>Débito</th><th>Crédito</th><th>Estado</th>
        </tr></thead><tbody>${filas}
          <tr><td></td><td></td><td><b>Subtotal (fila ${b.fila_subtotal})</b></td><td class="num"><b>${fmtMoney(b.subtotal_debito)}</b></td><td class="num"><b>${fmtMoney(b.subtotal_credito)}</b></td><td></td></tr>
        </tbody></table></div>
        ${aviso}
        ${manuales ? `<details><summary style="cursor:pointer" class="muted">Filas de captura manual (${(b.filas_captura_manual || []).length})</summary>
          <div class="tableScroll"><table><thead><tr><th>Fila</th><th>Cuenta</th><th>Concepto</th></tr></thead><tbody>${manuales}</tbody></table></div></details>` : ''}
      </details>`;
  }).join('');
  const controles = Object.entries(p.controles || {})
    .map(([codigo, c]) => {
      const valor = c.valor != null ? fmtMoney(c.valor) : (c.debito != null ? `D ${fmtMoney(c.debito)} · C ${fmtMoney(c.credito)}` : '—');
      return `<tr><td>${esc(codigo)}</td><td class="num">${valor}</td><td>${c.estado ? `<span class="tag ${badgeForPlantilla(c.estado)}">${esc(c.estado)}</span>` : '—'}</td><td class="muted">${esc(c.nota || c.formula_excel || '')}</td></tr>`;
    })
    .join('');
  const avisos = (p.advertencias || []).map((a) => `<p class="filterHint">⚠ ${esc(a)}</p>`).join('');
  return `<div class="card section">
      <div class="title">Plantilla Maestra (diagnóstico) <span class="muted">· ${esc(p.estado || '')}</span></div>
      <p class="filterHint">Filas de la hoja PLANTILLA (2) con fuente en Carta, TOTALES (CAET/CANT) y td cuadre (DEPO + HA22), con las mismas fórmulas que la Excel. Pasa el cursor sobre el estado para ver la fórmula. Fuera de alcance: ${esc((p.fuera_de_alcance || []).join('; '))}.</p>
      ${avisos}
      ${bloques}
      <details class="section"><summary style="cursor:pointer"><b>Controles de la Plantilla</b></summary>
        <div class="tableScroll"><table><thead><tr><th>Control</th><th>Valor</th><th>Estado</th><th>Detalle</th></tr></thead><tbody>${controles}</tbody></table></div>
      </details>
    </div>`;
}

// ---- Página "Plantilla Maestra": la hoja como en el Excel ----
// Una sola tabla en orden de fila (Fila, Cuenta, Concepto, Débito, Crédito),
// con encabezado y subtotal por bloque, las filas de captura manual en su
// lugar, los controles de la plantilla y la liquidación VISA. Sale de los
// mismos datos ya cargados (cierre-credibanco y conciliacion-visa).
const ESTADO_PLANTILLA_LABEL = {
  CALCULADO: 'Calculado',
  SIN_DATO_EXCEL: 'Sin dato',
  VALOR_FIJO_EXCEL: 'Valor fijo',
  CELDA_MANUAL_VACIA: 'Captura manual',
  SIN_MOVIMIENTO_HOST: 'Sin movimiento Host',
  CAPTURA_MANUAL: 'Digitado',
  LADO_POR_CONFIRMAR: 'Confirmar débito/crédito',
};

// ---- Captura en pantalla de filas sin fuente automática ----
// Clave "<fila><D|C>" de la hoja VISA (D = débito F, C = crédito G). Se guardan
// en CON_PLANTILLA_CAPTURA_MANUAL con historial (ver plantilla-maestra/capturas).
let capturasPlantilla = new Map();

async function cargarCapturasPlantilla() {
  capturasPlantilla = new Map();
  if (!idJornadaConciliacion) return;
  try {
    const r = await apiFetch(`${API}/jornadas/${idJornadaConciliacion}/plantilla-maestra/capturas`);
    if (!r.ok) return;
    const j = await r.json();
    for (const c of j.capturas || []) capturasPlantilla.set(`${c.fila}${c.lado}`, c);
  } catch { /* sin capturas: la página igual se muestra */ }
}

// Acepta formato colombiano (47.049.982.797 o 1.234,56) y el de punto decimal (4012.35).
function normalizarNumeroCaptura(texto) {
  let t = String(texto || '').replace(/[\s$]/g, '');
  if (!t) return '';
  if (t.includes(',')) t = t.replace(/\./g, '').replace(',', '.');
  else if ((t.match(/\./g) || []).length > 1 || /^-?\d{1,3}\.\d{3}$/.test(t)) t = t.replace(/\./g, '');
  return t;
}

// Guardado automático: al salir de una casilla digitada (evento change) se guarda;
// mientras se escribe, recalcularPlantillaEnVivo() actualiza subtotales y totales.
let guardandoPlantilla = null;
let guardarPlantillaOtraVez = false;

async function guardarCapturasPlantilla() {
  if (guardandoPlantilla) { guardarPlantillaOtraVez = true; return guardandoPlantilla; }
  guardandoPlantilla = guardarCapturasPlantillaAhora();
  try { await guardandoPlantilla; } finally { guardandoPlantilla = null; }
  if (guardarPlantillaOtraVez) { guardarPlantillaOtraVez = false; await guardarCapturasPlantilla(); }
}

async function guardarCapturasPlantillaAhora() {
  const msg = el('capturaPlantillaMensaje');
  const valores = {};
  for (const inp of document.querySelectorAll('#tablaPlantillaMaestra input.capPlantilla')) {
    const celda = inp.dataset.celda;
    const nuevo = normalizarNumeroCaptura(celda.endsWith('R') ? inp.value.replace(/[/.\-]/g, '') : inp.value);
    if (nuevo && !/^-?\d+(\.\d{1,4})?$/.test(nuevo)) {
      if (msg) msg.textContent = `Valor no válido en la fila ${parseInt(celda, 10)}: ${inp.value}. No se guardó.`;
      return;
    }
    const actual = capturasPlantilla.get(celda)?.valor ?? '';
    if (nuevo === '' && actual === '') continue;
    if (nuevo !== '' && actual !== '' && Number(nuevo) === Number(actual)) continue;
    valores[celda] = nuevo === '' ? null : nuevo;
  }
  if (!Object.keys(valores).length) return;
  if (msg) msg.textContent = 'Guardando…';
  let r;
  try {
    r = await apiFetch(`${API}/jornadas/${idJornadaConciliacion}/plantilla-maestra/capturas`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ valores, observacion: 'Digitado en Plantilla Maestra' }),
    });
  } catch (e) {
    if (msg) msg.textContent = `No se pudo guardar: ${e.message || e}`;
    return;
  }
  if (!r.ok) {
    let detalle = `HTTP ${r.status}`;
    try { const j = await r.json(); detalle = typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail); } catch { /* sin cuerpo */ }
    if (msg) msg.textContent = `No se pudo guardar: ${detalle}`;
    return;
  }
  const j = await r.json();
  capturasPlantilla = new Map((j.capturas || []).map((c) => [`${c.fila}${c.lado}`, c]));
  // Redibuja sin perder la casilla donde está escribiendo la persona.
  const activo = document.activeElement?.matches?.('#tablaPlantillaMaestra input.capPlantilla') ? document.activeElement : null;
  const foco = activo && { celda: activo.dataset.celda, valor: activo.value, pos: activo.selectionStart };
  renderPaginaPlantillaMaestra(contPaginaPlantilla);
  if (foco) {
    const inp = document.querySelector(`#tablaPlantillaMaestra input.capPlantilla[data-celda="${foco.celda}"]`);
    if (inp) {
      inp.value = foco.valor;
      inp.focus();
      try { inp.setSelectionRange(foco.pos, foco.pos); } catch { /* sin cursor */ }
      recalcularPlantillaEnVivo();
    }
  }
  const m = el('capturaPlantillaMensaje');
  const n = Object.keys(valores).length;
  if (m) m.textContent = `${n === 1 ? 'Valor guardado' : `${n} valores guardados`} a las ${new Date().toLocaleTimeString('es-CO', { hour: '2-digit', minute: '2-digit' })} · se recalcula al escribir y se guarda al salir de la casilla`;
}

// Recalcula en pantalla subtotales, totales F201/G201 y la diferencia F202 con lo
// que hay escrito en las casillas, sin guardar ni redibujar la tabla.
function recalcularPlantillaEnVivo() {
  const p = ultimoCierreCredibanco?.plantilla_maestra;
  if (!p) return;
  const borrador = new Map(capturasPlantilla);
  for (const inp of document.querySelectorAll('#tablaPlantillaMaestra input.capPlantilla')) {
    const celda = inp.dataset.celda;
    if (celda.endsWith('R')) continue;
    const n = normalizarNumeroCaptura(inp.value);
    const ok = n === '' || /^-?\d+(\.\d{1,4})?$/.test(n);
    inp.classList.toggle('capInvalida', !ok);
    if (!ok) continue;
    if (n === '') borrador.delete(celda);
    else borrador.set(celda, { ...(borrador.get(celda) || {}), valor: n });
  }
  const guardadas = capturasPlantilla;
  let filas;
  capturasPlantilla = borrador;
  try { ({ filas } = construirPlantillaExcel(p, ultimaConciliacionVisa)); } finally { capturasPlantilla = guardadas; }
  const poner = (nodo, v) => { if (nodo) nodo.innerHTML = nodo.tagName === 'TD' ? `<b>${money(v)}</b>` : money(v); };
  for (const f of filas) {
    if (f.tipo === 'subtotal' || f.tipo === 'total') {
      const k = CSS.escape(f.clave || `F${f.fila}`);
      document.querySelectorAll(`#tablaPlantillaMaestra tr[data-sub="${k}"]`).forEach((tr) => {
        poner(tr.querySelector('[data-v="D"]'), f.debito);
        poner(tr.querySelector('[data-v="C"]'), f.credito);
      });
      const card = document.querySelector(`#tablaPlantillaMaestra [data-bloque-card="${k}"]`);
      poner(card?.querySelector('[data-tot="D"]'), f.debito);
      poner(card?.querySelector('[data-tot="C"]'), f.credito);
      if (f.tipo === 'total') { poner(el('pmTotalDebito'), f.debito); poner(el('pmTotalCredito'), f.credito); }
    } else if (f.tipo === 'diferencia') {
      poner(el('pmDiferencia'), f.diferencia);
      const tr = document.querySelector('#tablaPlantillaMaestra tr[data-sub="DIF"]');
      poner(tr?.querySelector('[data-v="DIF"]'), f.diferencia);
      const ok = Math.abs(f.diferencia || 0) < 1;
      const tag = tr?.querySelector('[data-v="TAG"]');
      if (tag) tag.innerHTML = `<span class="tag ${ok ? 'ok' : 'warn'}">${ok ? 'Cuadra' : 'No cuadra'}</span>`;
    }
  }
}

document.addEventListener('input', (e) => {
  if (e.target.matches?.('#tablaPlantillaMaestra input.capPlantilla')) recalcularPlantillaEnVivo();
});
document.addEventListener('change', (e) => {
  if (e.target.matches?.('#tablaPlantillaMaestra input.capPlantilla')) void guardarCapturasPlantilla();
});

function tagPlantilla(estado, titulo = '') {
  return `<span class="tag ${badgeForPlantilla(estado)}" title="${esc(titulo || estado || '')}">${esc(ESTADO_PLANTILLA_LABEL[estado] || estado || '—')}</span>`;
}

// La página sigue el formato de la hoja VISA de "00_Soportes Carga Masiva"
// (PLANTILLA_MAESTRA_LAYOUT): mismas filas y orden, columnas CUENTA, CONCEPTO,
// NIT, REFE, DEBITO, CREDITO y las de carga masiva (H-N, P-R) con las
// fórmulas de la hoja. Cada fila calculada por el motor se ubica por
// cuenta + concepto (no por número de fila: el motor numera con la versión
// anterior de la plantilla).
const normConceptoPlantilla = (s) => String(s || '').replace(/\s+/g, ' ').trim().toUpperCase();

// Fila de la cuenta 196095001830 donde la hoja pone los rechazos PMPD1322 (G65 en la versión anterior).
const CUENTA_RECHAZOS_PLANTILLA = '196095001830';
const CONCEPTO_RECHAZOS_PLANTILLA = '017-RECH CJE RECIBIDO NAL TC PMPD1322';

// Fecha de la jornada como en E2 de la hoja (DDMMAA).
function fechaRefePlantilla(fecha) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(fecha || ''));
  return m ? `${m[3]}${m[2]}${m[1].slice(2)}` : '';
}

// DDMMAA del día calendario anterior, sin cero inicial (como lo guarda Excel: 91226).
function refeDiaAnteriorPlantilla(fechaRefe) {
  const m = /^(\d{2})(\d{2})(\d{2})$/.exec(fechaRefe || '');
  if (!m) return '';
  const d = new Date(Date.UTC(2000 + Number(m[3]), Number(m[2]) - 1, Number(m[1]) - 1));
  const dd = String(d.getUTCDate()).padStart(2, '0');
  const mm = String(d.getUTCMonth() + 1).padStart(2, '0');
  return String(Number(`${dd}${mm}${String(d.getUTCFullYear()).slice(2)}`));
}

// Columnas de carga masiva de la hoja (H-N, P-R) para una línea.
function cargaMasivaPlantilla(f, fechaRefe) {
  const cuenta = String(f.cuenta || '');
  const concepto = String(f.concepto || '');
  const centro = cuenta === '411514023' ? '17'
    : cuenta === '299095038' ? '1258'
      : cuenta === '196095001813' && concepto.slice(0, 9) === '017-REPRE' ? '17'
        : (cuenta[0] === '4' || cuenta[0] === '5') ? '931' : '17';
  // Fila 4: E4 = "17"&MID(E2,3,2)&MID(E2,1,2) (Cuadre credibanco 131126) = 17 + MM + DD.
  // Fila 191: "26" + MM + DD (261210 el 10-12). Fila 112 (comisiones ATM): día
  // anterior en DMMAA sin cero inicial (91226 el 10-12, 20726 el 03-07).
  const mmdd = fechaRefe ? `${fechaRefe.slice(2, 4)}${fechaRefe.slice(0, 2)}` : '';
  // Filas 16-23: fecha original de la operación (MPLC5434), la calcula el backend.
  const refe = f.refe != null ? f.refe : f.refe_17mmdd ? (mmdd ? `17${mmdd}` : '')
    : f.refe_26mmdd ? (mmdd ? `26${mmdd}` : '')
    : f.refe_dia_anterior ? refeDiaAnteriorPlantilla(fechaRefe)
    : f.refe_fija != null ? f.refe_fija : (f.refe_prefijo != null ? `${f.refe_prefijo}${fechaRefe}` : '');
  const conValor = f.fuente != null;
  // Cuadre credibanco 131126 (H48, K182): diferencia en cambio "519095145 (d) o
  // 411595196 (h)": si el valor va al crédito se carga a la 411595196.
  const cuentaCM = cuenta === '519095145' && Number(f.credito || 0) !== 0 && !Number(f.debito || 0)
    ? '411595196' : cuenta;
  return {
    refe,
    H: centro,
    I: cuentaCM.slice(0, 12),
    J: 'COP',
    K: '001300175100837295',
    L: `${f.nit || ''}${refe}`,
    M: conValor ? Math.round((Number(f.debito || 0) - Number(f.credito || 0)) * 100) / 100 : null,
    N: concepto.slice(0, 22),
    P: 3,
    Q: '860032909',
    R: 7,
  };
}

function ubicarFilasMotor(p, layout) {
  const lineas = layout.filter((x) => x.tipo === 'linea');
  const usadas = new Set();
  const porFila = new Map();
  const sinUbicar = [];
  for (const f of (p.bloques || []).flatMap((b) => b.filas || [])) {
    // Una misma cuenta + concepto puede repetirse en otra sección (p. ej. filas
    // 25 y 89): se toma la coincidencia más cercana a la fila del motor.
    const destino = lineas
      .filter((x) => !usadas.has(x.fila) && (x.cuenta || '') === (f.cuenta || '')
        && normConceptoPlantilla(x.concepto) === normConceptoPlantilla(f.concepto))
      .sort((x, y) => Math.abs(x.fila - f.fila) - Math.abs(y.fila - f.fila))[0];
    if (destino) { usadas.add(destino.fila); porFila.set(destino.fila, f); } else sinUbicar.push(f);
  }
  return { porFila, sinUbicar };
}

// Evalúa las fórmulas de subtotal del Excel: SUM(F126:F197), +F198+SUM(F118:F125), +F201-G201.
function evaluarFormulaPlantilla(formula, valores) {
  if (!formula) return null;
  let expr = String(formula).replace(/^=/, '');
  expr = expr.replace(/SUM\(([FG])(\d+):\1(\d+)\)/g, (_, col, a, b) => {
    let t = 0;
    for (let r = Number(a); r <= Number(b); r += 1) t += valores.get(r)?.[col] || 0;
    return `+${t}`;
  });
  // F{CLAVE}: subtotal de bloque (filas del layout sin número, con "clave").
  expr = expr.replace(/([FG])\{(\w+)\}/g, (_, col, clave) => `+${valores.get(clave)?.[col] || 0}`);
  let total = 0;
  const re = /([+-]?)\s*(?:([FG])(\d+)|(-?\d+(?:\.\d+)?))/g;
  let m;
  while ((m = re.exec(expr)) !== null) {
    const v = m[2] ? (valores.get(Number(m[3]))?.[m[2]] || 0) : Number(m[4]);
    total += m[1] === '-' ? -v : v;
  }
  return total;
}

// Filas que se pueden digitar si no hay lógica de extracción (igual que el backend).
const FILA_CAPTURA_MIN = 4;
const FILA_CAPTURA_MAX = 29;
// Cuadre canje manual (filas 42-54): sus filas sin fuente automática también se digitan.
const FILAS_CAPTURA_MANUAL = [42, 54];
const esFilaCapturable = (fila) => (fila >= FILA_CAPTURA_MIN && fila <= FILA_CAPTURA_MAX)
  || (fila >= FILAS_CAPTURA_MANUAL[0] && fila <= FILAS_CAPTURA_MANUAL[1]);

// Devolución ventas (filas 16-23): la Carta (CAI 160 A, código 16) llena una fila
// por BIN con envío. Si ya se leyó, las filas sobrantes no tienen nada por digitar.
const CUENTA_DEVOLUCION_VENTAS = '196095001859';
const TAG_SIN_DEVOLUCION = '<span class="tag info" title="La Carta (CAI 160 A, código 16) no trae más BIN con devolución de ventas: no hay nada por digitar.">Sin devolución</span>';

const MOTIVO_REFE = {
  CALCULADO: 'Fecha original de la operación, tomada del listado MPLC5434.',
  INSUMO_PMPD1322_FALTANTE: 'Falta el listado MPLC5434 (PMPD1322) completo de la jornada.',
  SIN_COINCIDENCIA_MPLC5434: 'El MPLC5434 no trae operaciones de ese BIN que sumen este valor en una misma fecha.',
  VARIAS_FECHAS: 'Hay más de una fecha posible en el MPLC5434.',
};

function refePlantillaHtml(f, refe) {
  if (!f.refeEstado) return esc(refe);
  const motivo = esc(MOTIVO_REFE[f.refeEstado] || f.refeEstado);
  if (f.refeEstado === 'CALCULADO') return `<span title="${motivo}">${esc(refe)}</span>`;
  const c = f.capturaRefe;
  // Ya guardada: texto fijo como las demás; doble clic para corregirla.
  if (c) {
    const quien = `Digitada por ${c.usuario} · ${String(c.fecha || '').slice(0, 16).replace('T', ' ')}. Doble clic para corregirla.`;
    return `<span title="${esc(quien)}" ondblclick="this.outerHTML=inputRefePlantilla(${Number(f.fila)},'${esc(refe)}')">${esc(refe)}</span>`;
  }
  return inputRefePlantilla(f.fila, '', motivo);
}

function inputRefePlantilla(fila, valor, motivo = '') {
  return `<input class="capPlantilla" data-celda="${Number(fila)}R" inputmode="numeric" autocomplete="off" maxlength="8"
    value="${esc(valor)}" placeholder="Por completar" aria-label="REFE de la fila ${Number(fila)}"
    title="${motivo} Digita la fecha original en DDMMAA (ej. 251126) y guarda." style="width:6.5rem${valor ? '' : ';border-color:#d9822b'}">`;
}

function construirPlantillaExcel(p, vd) {
  const layout = PLANTILLA_MAESTRA_LAYOUT.filas;
  const { porFila, sinUbicar } = ubicarFilasMotor(p, layout);
  const valores = new Map();
  const f5 = (vd?.liquidacion?.celdas || {}).F5;
  const filaRechazos = layout.find((x) => x.tipo === 'linea' && x.cuenta === CUENTA_RECHAZOS_PLANTILLA
    && normConceptoPlantilla(x.concepto) === CONCEPTO_RECHAZOS_PLANTILLA)?.fila;
  const deCai160 = [...porFila.values()].filter((m) => m.fuente === 'CAI160');
  const cai160Leida = deCai160.length > 0 && deCai160.every((m) => m.estado !== 'CARTA_REPROCESAR_CAI160_ENVIADO');
  const filas = [];
  for (const x of layout) {
    const fila = { ...x };
    if (x.tipo === 'linea') {
      const m = porFila.get(x.fila);
      if (m) {
        Object.assign(fila, { debito: m.debito, credito: m.credito, fuente: m.fuente, estado: m.estado, formula: m.formula_excel, notaMotor: m.nota });
        if (m.refe_estado) {
          const capR = m.refe == null ? capturasPlantilla.get(`${x.fila}R`) : null;
          Object.assign(fila, { refe: capR ? String(Number(capR.valor)) : m.refe, refeEstado: m.refe_estado, capturaRefe: capR });
        }
      } else if (x.fila === 5 && f5) {
        Object.assign(fila, { debito: f5.valor, credito: null, fuente: 'VISA', estado: f5.estado, formula: f5.formula });
      }
      if (x.fila === filaRechazos && p.rechazos_g65 && !m) fila.g65 = p.rechazos_g65;
      if (fila.fuente == null && esFilaCapturable(x.fila)) {
        // Sin fuente automática y dentro de "CUADRE CANJE ENVIADO" (filas 4-29):
        // se digita en pantalla (débito y/o crédito). Fuera de ese bloque no.
        const capD = capturasPlantilla.get(`${x.fila}D`);
        const capC = capturasPlantilla.get(`${x.fila}C`);
        // Si ya había algo digitado se sigue mostrando, para poder borrarlo.
        fila.sinDevolucion = cai160Leida && x.cuenta === CUENTA_DEVOLUCION_VENTAS && !capD && !capC;
        fila.capturable = !fila.sinDevolucion;
        if (capD || capC) {
          Object.assign(fila, { debito: capD?.valor ?? null, credito: capC?.valor ?? null, fuente: 'MANUAL',
            estado: 'CAPTURA_MANUAL', captura: { D: capD, C: capC } });
          delete fila.g65;
        }
      }
      valores.set(x.fila, { F: Number(fila.debito || 0), G: Number(fila.credito || 0) });
    } else if (x.tipo === 'subtotal' || x.tipo === 'total') {
      fila.debito = evaluarFormulaPlantilla(x.fF, valores);
      fila.credito = evaluarFormulaPlantilla(x.fG, valores);
      valores.set(x.clave || x.fila, { F: fila.debito, G: fila.credito });
    } else if (x.tipo === 'diferencia') {
      fila.diferencia = evaluarFormulaPlantilla(x.fG, valores);
    }
    filas.push(fila);
  }
  return { filas, sinUbicar };
}

// Columnas: Fila | CUENTA | CONCEPTO | NIT | REFE | DEBITO | CREDITO |
// carga masiva H I J K L M N P Q R (clase "cm", se pueden ocultar) | Fuente | Estado.
const COLS_PLANTILLA = 19;
const celdasVaciasCM = '<td class="cm"></td>'.repeat(10);

function filaPlantillaExcelHtml(f, ctx) {
  if (f.tipo === 'titulo') {
    return `<tr><td colspan="${COLS_PLANTILLA}" style="background:#eef6fa"><b>${esc(f.concepto)}</b></td></tr>`;
  }
  // La fecha contable ya se ve encima de la tabla.
  if (f.tipo === 'fecha') return '';
  if (f.tipo === 'encabezado') {
    // Secciones con un solo bloque: basta el título plegable del bloque.
    if (f.concepto === 'CUADRE CANJE ENVIADO' || f.concepto === 'CUADRE CANJE DEPOSITOS') return '';
    return `<tr><td colspan="${COLS_PLANTILLA}" style="background:#eef6fa"><b>${esc(f.concepto)}</b></td></tr>`;
  }
  if (f.tipo === 'vacia') {
    return `<tr><td class="num">${f.fila}</td><td colspan="${COLS_PLANTILLA - 1}">&nbsp;</td></tr>`;
  }
  if (f.tipo === 'diferencia') {
    const ok = Math.abs(f.diferencia || 0) < 1;
    return `<tr data-sub="DIF"><td class="num">${f.fila}</td><td></td><td><b>DIFERENCIA</b> <small class="muted">(F201 − G201)</small></td><td></td><td></td><td></td>
      <td class="num" data-v="DIF"><b>${money(f.diferencia)}</b></td>${celdasVaciasCM}<td></td><td data-v="TAG"><span class="tag ${ok ? 'ok' : 'warn'}">${ok ? 'Cuadra' : 'No cuadra'}</span></td></tr>`;
  }
  if (f.tipo === 'subtotal' || f.tipo === 'total') {
    const estilo = f.tipo === 'total' ? ' style="background:#f5f9ff"' : '';
    return `<tr${estilo} data-sub="${esc(f.clave || `F${f.fila}`)}"><td class="num"><b>${f.fila ?? ''}</b></td><td></td><td><b>${esc(f.concepto)}</b> <small class="muted" title="${esc(f.fF || '')}">${esc(f.detalle || f.fF || '')}</small></td><td></td><td></td>
      <td class="num" data-v="D"><b>${money(f.debito)}</b></td><td class="num" data-v="C"><b>${money(f.credito)}</b></td>${celdasVaciasCM}<td></td><td></td></tr>`;
  }
  const conValor = f.fuente != null;
  const cm = cargaMasivaPlantilla(f, ctx.fechaRefe);
  if (f.capturable) {
    const quien = ['D', 'C'].map((l) => f.captura?.[l]).filter(Boolean)
      .map((c) => `${c.usuario} · ${String(c.fecha || '').slice(0, 16).replace('T', ' ')}`).join(' / ');
    const inp = (lado, valor) => `<input class="capPlantilla" data-celda="${f.fila}${lado}" inputmode="decimal" autocomplete="off"
      value="${valor != null ? esc(Number(valor).toLocaleString('es-CO', { maximumFractionDigits: 4 })) : ''}" placeholder="—" title="Digita el valor (ej. 47.049.982.797)" style="width:9.5rem;text-align:right">`;
    const estadoCap = f.captura
      ? `<span class="tag warn" title="${esc(`Digitado por ${quien}`)}">Digitado</span>`
      : `<span class="tag info" title="El sistema no tiene la fuente: digita el valor y guarda.">Por digitar</span>`;
    const cuentaCap = f.cuenta
      ? `<a href="#" onclick="abrirDetallePlantilla(${Number(f.fila)});return false;" title="Ver detalle de la cuenta">${esc(f.cuenta)}</a>` : '';
    return `<tr><td class="num">${f.fila}</td><td>${cuentaCap}</td>
    <td${f.nota ? ` title="${esc(f.nota)}"` : ''}>${esc(f.concepto)}${f.nota ? ' <small class="muted">ⓘ</small>' : ''}</td><td>${esc(f.nit || '')}</td><td>${esc(cm.refe)}</td>
    <td class="num">${inp('D', f.debito)}</td><td class="num">${inp('C', f.credito)}</td>
    <td class="cm">${esc(cm.H)}</td><td class="cm">${esc(cm.I)}</td><td class="cm">${esc(cm.J)}</td><td class="cm">${esc(cm.K)}</td><td class="cm">${esc(cm.L)}</td>
    <td class="cm num">${cm.M == null ? '—' : money(cm.M)}</td><td class="cm">${esc(cm.N)}</td><td class="cm">${cm.P}</td><td class="cm">${esc(cm.Q)}</td><td class="cm">${cm.R}</td>
    <td>${f.captura ? 'Manual' : ''}</td><td>${estadoCap}</td></tr>`;
  }
  const estado = f.g65
    ? tagG65(f.g65)
    : conValor
      ? (f.fuente === 'VISA' ? tagVisa(f.estado) : tagPlantilla(f.estado, f.notaMotor ? `${f.notaMotor} · ${f.formula || ''}` : f.formula))
      : f.sinDevolucion ? TAG_SIN_DEVOLUCION : `<span class="tag info" title="La analista la diligencia en el Excel; el sistema todavía no tiene la fuente.">Sin fuente automática</span>`;
  const cuenta = f.cuenta
    ? `<a href="#" onclick="abrirDetallePlantilla(${Number(f.fila)});return false;" title="Ver detalle de la cuenta">${esc(f.cuenta)}</a>`
    : '';
  // Rechazos PMPD1322: el candidato se ve en cursiva y no suma en los totales (regla sin homologar).
  const credito = f.g65?.valor != null
    ? `<i title="Candidato desde MPLS5434: no suma en los totales">${money(f.g65.valor)}</i>`
    : (conValor ? money(f.credito) : '—');
  return `<tr${conValor || f.g65?.valor != null ? '' : ' class="muted"'}><td class="num">${f.fila}</td><td>${cuenta}</td>
    <td${f.nota ? ` title="${esc(f.nota)}"` : ''}>${esc(f.concepto)}${f.nota ? ' <small class="muted">ⓘ</small>' : ''}</td><td>${esc(f.nit || '')}</td><td>${refePlantillaHtml(f, cm.refe)}</td>
    <td class="num">${conValor ? money(f.debito) : '—'}</td><td class="num">${credito}</td>
    <td class="cm">${esc(cm.H)}</td><td class="cm">${esc(cm.I)}</td><td class="cm">${esc(cm.J)}</td><td class="cm">${esc(cm.K)}</td><td class="cm">${esc(cm.L)}</td>
    <td class="cm num">${cm.M == null ? '—' : money(cm.M)}</td><td class="cm">${esc(cm.N)}</td><td class="cm">${cm.P}</td><td class="cm">${esc(cm.Q)}</td><td class="cm">${cm.R}</td>
    <td>${esc(f.g65 ? 'MPLS5434' : (f.fuente || ''))}</td><td>${estado}</td></tr>`;
}

// ---- Rechazos y controles de los listados Host batch (ver app.core.rechazos_batch) ----
const ESTADO_G65_LABEL = {
  CANDIDATO_PENDIENTE_HOMOLOGACION: 'Candidato rechazos · no suma',
  INSUMO_PMPD1322_FALTANTE: 'Falta PMPD1322',
  INSUMO_PMPD1322_CARGA_INCOMPLETA: 'PMPD1322 carga incompleta',
  CODIGOS_SIN_REGLA: 'Códigos sin regla',
  INCIDENCIA_SIN_IMPORTE: 'Incidencia sin importe',
  SIN_INCIDENCIAS: 'Sin incidencias',
};
const ESTADO_RECHAZO_LABEL = {
  CONCILIADO: 'Conciliado',
  CONCILIO_CON_DIFERENCIA: 'Concilió con diferencia (rechazos)',
  NO_CONCILIA: 'No concilia',
  INSUMO_FALTANTE: 'Falta fuente Host',
  DATO_INCOMPLETO: 'Dato incompleto',
};

function tagG65(g) {
  const tipo = g.estado === 'CANDIDATO_PENDIENTE_HOMOLOGACION' ? 'info' : 'warn';
  return `<span class="tag ${tipo}" title="${esc(`${g.regla} · pendiente de homologación por Operaciones`)}">${esc(ESTADO_G65_LABEL[g.estado] || g.estado)}</span>`;
}

function tagRechazo(estado) {
  const tipo = estado === 'CONCILIADO' || estado === 'CONCILIO_CON_DIFERENCIA' ? 'ok' : estado === 'NO_CONCILIA' ? 'warn' : 'info';
  return `<span class="tag ${tipo}">${esc(ESTADO_RECHAZO_LABEL[estado] || estado || '—')}</span>`;
}

// Detalle de la cuenta 196095001830: incidencias MPLS5434 por código y cruce con cada fuente Host.
function seccionRechazosG65(g) {
  const codigos = (g.por_codigo || []).map((c) => `<tr><td>${esc(c.codigo)}</td><td>${esc(c.efecto === 'SUMA' ? 'Suma' : c.efecto === 'RESTA' ? 'Resta' : 'Sin regla')}</td>
    <td class="num">${Number(c.cantidad)}</td><td class="num">${money(c.importe)}</td></tr>`).join('');
  const host = (g.host || []).map((h) => `<tr><td>${esc(h.fuente)}</td><td class="num">${h.neto_host == null ? '—' : money(h.neto_host)}</td>
    <td class="num">${h.movimientos ?? '—'}</td><td class="num">${h.diferencia == null ? '—' : money(h.diferencia)}</td><td>${tagRechazo(h.estado)}</td></tr>`).join('');
  return `<div class="card section">
      <h3>Rechazos MPLS5434 · celda G65</h3>
      <p class="friendlyNote">Neto de las incidencias del listado MPLS5434 (PMPD1322): el código 05 suma y los códigos 06 y 25 restan. Es un <b>candidato</b>: la regla está pendiente de homologación por Operaciones, por eso no suma en F57 ni en el subtotal. Estado ${tagG65(g)}${g.valor != null ? ` · Valor <b>${money(g.valor)}</b>` : ''}${g.id_archivo ? ` · Archivo ${Number(g.id_archivo)}` : ''}.</p>
      ${codigos ? `<div class="tableScroll"><table class="reconTable"><thead><tr><th>Código</th><th>Efecto</th><th>Incidencias</th><th>Importe</th></tr></thead><tbody>${codigos}</tbody></table></div>` : ''}
      ${host ? `<p class="muted">Cruce con el Host de la cuenta, por fuente: Conciliado si Host = franquicia (0), Concilió con diferencia si Host − franquicia = rechazos; si no, No concilia.</p>
      <div class="tableScroll"><table class="reconTable"><thead><tr><th>Fuente Host</th><th>Neto Host</th><th>Movimientos</th><th>Host − rechazos</th><th>Estado</th></tr></thead><tbody>${host}</tbody></table></div>` : ''}
    </div>`;
}

// Cobertura de carga de los tres cierres (Credibanco, Redeban, VISA): un archivo
// con filas guardadas distintas de TOTAL_REGISTROS no se usa en ningún cálculo.
function avisoCoberturaHtml() {
  const fuentes = [
    ['Credibanco', ultimoCierreCredibanco?.plantilla_maestra?.cobertura],
    ['Redeban', ultimoCierreRedeban?.cobertura],
    ['Visa', ultimaConciliacionVisa?.cobertura],
  ];
  const vistos = new Map();
  for (const [franquicia, cob] of fuentes) {
    for (const a of (cob?.archivos || []).filter((x) => !x.completa)) {
      const previo = vistos.get(a.id_archivo);
      if (previo) previo.franquicias.add(franquicia);
      else vistos.set(a.id_archivo, { ...a, franquicias: new Set([franquicia]) });
    }
  }
  if (!vistos.size) return '';
  const det = [...vistos.values()].map((a) => `<li><b>${esc(a.insumo)}</b> · archivo ${Number(a.id_archivo)}: ${a.persistidos ?? '—'} filas guardadas de ${a.declarados ?? '—'} registros leídos <small class="muted">(${esc([...a.franquicias].join(', '))})</small></li>`).join('');
  return `<div class="alert section"><b>Carga incompleta: estos archivos no se usan en la conciliación hasta reprocesarlos.</b>
    <ul style="margin:6px 0 0 18px">${det}</ul>
    <small class="muted">Un total parcial se vería igual que uno completo, por eso el sistema no lo muestra.</small></div>`;
}

// Alertas que Operaciones anota en "Cuadre credibanco 131126.xlsx".
function alertasPlantillaHtml(filas) {
  const alertas = [];
  for (const f of filas.filter((x) => x.tipo === 'linea' && x.fuente != null)) {
    const neto = Number(f.debito || 0) - Number(f.credito || 0);
    const c = normConceptoPlantilla(f.concepto);
    if (c === '017-TP 12 DEVO AVANCE' && neto > 0) {
      alertas.push(`Fila ${f.fila} · TP 12 devolución avance es positivo (${money(neto)}): alertar, cuenta 419595025.`);
    }
    if (c === '017-SOLICITUD COPIAS' && neto !== 0) {
      alertas.push(`Fila ${f.fila} · Solicitud copias tiene valor (${money(neto)}): enviar correo informativo.`);
    }
  }
  if (!alertas.length) return '';
  return `<div class="card section" style="border-left:4px solid #d9822b"><b>Alertas de la plantilla</b><ul>${alertas.map((a) => `<li>${esc(a)}</li>`).join('')}</ul></div>`;
}

function avisosPlantillaHtml(p) {
  const avisos = [];
  const c = p.control_pmrd8000;
  if (c && c.secciones?.length) {
    const filas = c.secciones.map((s) => `<tr><td>${esc(s.seccion)}</td><td class="num">${s.registros ?? '—'}</td><td class="num">${money(s.valor_total)}</td>
      <td class="num">${money(s.valor_descuento)}</td><td class="num">${money(s.valor_intercambio)}</td><td class="num">${money(s.total_menos_descuento_menos_intercambio)}</td>
      <td><span class="tag ${s.estado === 'CUADRA' ? 'ok' : 'warn'}">${esc(s.estado === 'CUADRA' ? 'Cuadra' : s.estado)}</span></td></tr>`).join('');
    avisos.push(`<details class="section"><summary style="cursor:pointer">Control PMRD8000 — MRLS7801: <span class="tag ${c.estado === 'CUADRA' ? 'ok' : 'warn'}">${esc(c.estado === 'CUADRA' ? 'Cuadra' : 'Descuadre')}</span>
      <small class="muted">por sección, Total − Descuento − Intercambio = 0 y conceptos = TOTAL</small></summary>
      <div class="tableScroll"><table class="reconTable"><thead><tr><th>Sección</th><th>Registros</th><th>Total</th><th>Descuento</th><th>Intercambio</th><th>Total − Desc. − Interc.</th><th>Estado</th></tr></thead><tbody>${filas}</tbody></table></div></details>`);
  }
  return avisos.join('');
}

// Columnas de carga masiva (H-N, P-R): visibles por defecto, como en la hoja.
let plantillaVerCargaMasiva = true;
let contPaginaPlantilla = null;

// Bloques de canje colapsables (como los grupos del Excel 131126): cada subtotal
// de bloque con rango SUM(Fa:Fb) agrupa las filas a..b. El título plegable va
// arriba con el nombre del canje y el total queda al final, siempre visible. Colapsados por defecto;
// se guarda cuáles abrió el usuario mientras no recargue la página.
const bloquesPlantillaAbiertos = new Set();

function asignarBloquesPlantilla(filas) {
  for (const s of filas) {
    if (s.tipo !== 'subtotal' || !s.bloque) continue;
    const m = /^=SUM\(F(\d+):F(\d+)\)$/.exec(s.fF || '');
    if (!m) continue;
    const clave = s.clave || `F${s.fila}`;
    // "desde": canje enviado incluye las filas 4 y 5 (compensación BBVA y VISA), que no
    // entran en su total: quedan fijas bajo el título aunque el bloque esté colapsado.
    const [a, b] = [s.desde || Number(m[1]), Number(m[2])];
    const hijas = filas.filter((f) => (f.tipo === 'linea' || f.tipo === 'vacia') && f.fila >= a && f.fila <= b);
    hijas.filter((f) => f.fila >= Number(m[1])).forEach((f) => { f.bloqueDe = clave; });
    const lineas = hijas.filter((f) => f.tipo === 'linea');
    if (hijas[0]) {
      hijas[0].tituloBloque = { clave, concepto: s.grupo || s.concepto.replace(/^(TOTAL|CUADRE) /, ''), desde: a, hasta: b, lineas: lineas.length,
        porDigitar: lineas.filter((f) => f.capturable && f.fuente !== 'MANUAL').length };
    }
  }
}

// Validaciones de la hoja que van debajo del total de su bloque (las calcula el
// backend solo con las fuentes automáticas; no suman en los totales).
const VALIDACION_BLOQUE_PLANTILLA = {
  TOT_MANUAL: { codigo: 'J40_VALIDACION_CANJE_ENVIADO', texto: 'J40 · Validación canje enviado (debe dar 0)', cero: true },
  TOT_RECIBIDO: { codigo: 'J90_VALIDACION_CANJE_RECIBIDO_CARTA', texto: 'J90 · Validación canje recibido vs Carta (debe dar 0)', cero: true },
  TOT_DEPOSITOS: { codigo: 'H103_VALIDACION_DEPOSITOS', texto: 'H103 · Validación depósitos (débito − crédito)' },
};

function validacionBloqueHtml(f, controles) {
  const v = f.tipo === 'subtotal' ? VALIDACION_BLOQUE_PLANTILLA[f.clave] : null;
  const c = v && controles?.[v.codigo];
  if (!c) return '';
  const tag = v.cero && c.valor != null
    ? (Math.abs(Number(c.valor)) < 1 ? '<span class="tag ok">Cuadra</span>' : '<span class="tag warn">No da 0</span>')
    : tagPlantilla(c.estado, c.formula_excel);
  return `<tr><td></td><td></td><td title="${esc(c.formula_excel || '')}"><i>${esc(v.texto)}</i></td><td></td><td></td><td></td>
    <td class="num"><i>${c.valor == null ? '—' : money(c.valor)}</i></td>${celdasVaciasCM}<td></td><td>${tag}</td></tr>`;
}

function filaPlantillaConBloqueHtml(f, ctx) {
  let html = filaPlantillaExcelHtml(f, ctx);
  if (f.tipo === 'linea') {
    html = html.replace(/^<tr/, `<tr data-cuenta="${esc(f.cuenta || '')}" data-concepto="${esc(normConceptoPlantilla(f.concepto).toLowerCase())}"`);
  }
  return html + validacionBloqueHtml(f, ctx.controles);
}

// Tarjetas de bloque (como la rama feature/concilia-exportacion-unificada): cada
// bloque con subtotal SUM(Fa:Fb) es una tarjeta numerada y plegable; las filas que
// no son de un bloque (subtotales agregados, total y diferencia) van en tarjetas de
// resumen siempre abiertas, y los encabezados de la hoja quedan como títulos.
const claveBloquePlantilla = (s) => s.clave || `F${s.fila}`;
const tituloOracion = (s) => { const t = String(s || '').toLowerCase(); return t.charAt(0).toUpperCase() + t.slice(1); };

// Nombre de cada tarjeta, como lo usa Operaciones (y la rama
// feature/concilia-exportacion-unificada): el rótulo de la hoja va DEBAJO de sus
// filas (p. ej. "CUADRE CANJE MANUAL" = SUM(F6:F41)), por eso aquí se nombra el
// bloque por su contenido y el rótulo de la hoja queda como detalle del total.
const TITULO_BLOQUE_PLANTILLA = {
  TOT_MANUAL: 'Cuadre canje enviado',
  TOT_ELECTRONICO: 'Cuadre canje manual',
  TOT_RECIBIDO: 'Cuadre canje electrónico',
  TOT_DEPOSITOS: 'Cuadre canje depósitos',
  TOT_INT_ENVIADO: 'Cuadre canje internacional enviado',
  F198: 'Cuadre canje internacional recibido',
};
const tituloBloquePlantilla = (t) => TITULO_BLOQUE_PLANTILLA[t.clave] || tituloOracion(t.concepto);

function segmentosPlantilla(filas) {
  const segs = [];
  let bloque = null;
  let resumen = null;
  const nacional = [];
  for (const f of filas) {
    if (f.tituloBloque) {
      resumen = null;
      bloque = { tipo: 'bloque', t: f.tituloBloque, filas: [] };
      segs.push(bloque);
    }
    if (bloque) {
      bloque.filas.push(f);
      if (f.tipo === 'subtotal' && claveBloquePlantilla(f) === bloque.t.clave) { bloque.subtotal = f; bloque = null; }
      continue;
    }
    if (f.tipo === 'titulo' || f.tipo === 'encabezado' || f.tipo === 'fecha') {
      resumen = null;
      segs.push({ tipo: 'encabezado', f });
      continue;
    }
    // Suma nacional (bloques 01 + 02 + 03): en la hoja se rotula "CUADRE CANJE
    // DEPOSITOS", que es el título del bloque de depósitos; se muestra con los totales.
    if (f.clave === 'TOT_NACIONAL') { nacional.push(f); continue; }
    if (!resumen) { resumen = { tipo: 'resumen', filas: [] }; segs.push(resumen); }
    resumen.filas.push(f);
  }
  const totales = segs.filter((x) => x.tipo === 'resumen').at(-1);
  if (totales) totales.filas.unshift(...nacional);
  else if (nacional.length) segs.push({ tipo: 'resumen', filas: nacional });
  return segs;
}

function estadoBloquePlantilla(seg, controles) {
  const v = VALIDACION_BLOQUE_PLANTILLA[seg.t.clave];
  const c = v && controles?.[v.codigo];
  if (v?.cero && c?.valor != null) {
    return Math.abs(Number(c.valor)) < 1 ? ['ok', 'Cuadra', c.formula_excel] : ['warn', 'Con diferencia', c.formula_excel];
  }
  if (seg.t.porDigitar) return ['warn', `${seg.t.porDigitar} por digitar`, 'Filas sin fuente automática: digita el valor y guarda.'];
  const lineas = seg.filas.filter((f) => f.tipo === 'linea');
  if (!lineas.some((f) => f.fuente != null || f.g65?.valor != null)) return ['info', 'Sin fuente automática', ''];
  return ['info', 'Calculado', 'Valores tomados de las fuentes automáticas de la jornada.'];
}

function bloqueCardPlantillaHtml(seg, n, ctx, thead) {
  const t = seg.t;
  const abierto = bloquesPlantillaAbiertos.has(t.clave);
  const lineas = seg.filas.filter((f) => f.tipo === 'linea');
  const cuentas = new Set(lineas.map((f) => f.cuenta).filter(Boolean)).size;
  const [tipo, texto, ayuda] = estadoBloquePlantilla(seg, ctx.controles);
  const sub = seg.subtotal;
  const filas = seg.filas.map((f) => {
    if (f !== sub) return filaPlantillaConBloqueHtml(f, ctx);
    // Total del bloque: nombre de la tarjeta; el rótulo y la fórmula de la hoja, de detalle.
    const pie = { ...f, concepto: `Total · ${tituloBloquePlantilla(t)}`, detalle: `${f.concepto} en la hoja · ${f.detalle || f.fF || ''}` };
    return filaPlantillaExcelHtml(pie, ctx).replace(/^<tr/, '<tr class="totalBloque"') + validacionBloqueHtml(f, ctx.controles);
  }).join('');
  return `<section class="bloqueCard" data-bloque-card="${esc(t.clave)}" data-abierto="${abierto ? '1' : '0'}">
    <button type="button" class="bloqueHead" data-toggle-bloque="${esc(t.clave)}" aria-expanded="${abierto}"
      onclick="toggleBloquePlantilla(this.dataset.toggleBloque)" title="Mostrar u ocultar las filas del bloque">
      <span class="bloqueNum">${String(n).padStart(2, '0')}</span>
      <span class="bloqueNombre">${esc(tituloBloquePlantilla(t))}<small>Filas ${t.desde}-${t.hasta}</small></span>
      <span class="bloqueCuentas">${cuentas} ${cuentas === 1 ? 'cuenta' : 'cuentas'} · ${lineas.length} líneas${t.porDigitar && tipo !== 'warn' ? ` · ${t.porDigitar} por digitar` : ''}</span>
      ${sub ? `<span class="bloqueTotales">Débito <b data-tot="D">${money(sub.debito)}</b> · Crédito <b data-tot="C">${money(sub.credito)}</b></span>` : ''}
      <span class="bloqueEstado ${tipo}"${ayuda ? ` title="${esc(ayuda)}"` : ''}>${esc(texto)}</span>
      <span class="bloqueFlecha" aria-hidden="true">›</span>
    </button>
    <div class="bloqueCuerpo">
      <div class="bloqueAcciones"><button type="button" class="btn" onclick="abrirAgenteIntegral('bloque', ${esc(JSON.stringify(t.clave))}, '¿Qué explica el total de este canje?')"
        title="Abre el agente integral con las partidas de este bloque">✦ Analizar bloque con IA</button></div>
      <div class="tableScroll"><table class="reconTable plantillaTabla">${thead}<tbody>${filas}</tbody></table></div></div>
  </section>`;
}

function resumenCardPlantillaHtml(seg, ctx, thead) {
  const esTotal = seg.filas.some((f) => f.tipo === 'total');
  const nombre = esTotal ? 'Total del reporte y diferencia' : tituloOracion(seg.filas[0]?.concepto || 'Resumen');
  return `<section class="bloqueCard bloqueResumen" data-resumen-card>
    <div class="bloqueHead"><span class="bloqueNum">Σ</span><span class="bloqueNombre">${esc(nombre)}</span></div>
    <div class="bloqueCuerpo"><div class="tableScroll"><table class="reconTable plantillaTabla">${thead}<tbody>${seg.filas.map((f) => filaPlantillaConBloqueHtml(f.clave === 'TOT_NACIONAL'
    ? { ...f, concepto: 'TOTAL CANJE NACIONAL', detalle: `${f.concepto} en la hoja · Cuadre canje enviado + manual + electrónico (bloques 01 a 03)` } : f, ctx)).join('')}</tbody></table></div></div>
  </section>`;
}

function bloquesPlantillaHtml(filas, ctx, thead) {
  let n = 0;
  return segmentosPlantilla(filas).map((seg) => {
    if (seg.tipo === 'bloque') { n += 1; return bloqueCardPlantillaHtml(seg, n, ctx, thead); }
    if (seg.tipo === 'resumen') return resumenCardPlantillaHtml(seg, ctx, thead);
    // Encabezados de la hoja: los que la tabla ya no muestra se omiten.
    if (seg.f.tipo === 'fecha' || !filaPlantillaExcelHtml(seg.f, ctx)) return '';
    const clase = seg.f.tipo === 'titulo' ? 'plantillaTitulo' : 'plantillaSeccion';
    return `<div class="${clase}">${esc(seg.f.concepto)}</div>`;
  }).join('');
}

function toggleBloquePlantilla(clave, abrir) {
  const abierto = abrir ?? !bloquesPlantillaAbiertos.has(clave);
  if (abierto) bloquesPlantillaAbiertos.add(clave); else bloquesPlantillaAbiertos.delete(clave);
  document.querySelectorAll('#tablaPlantillaMaestra [data-bloque-card]').forEach((s) => {
    if (s.dataset.bloqueCard !== clave) return;
    s.dataset.abierto = abierto ? '1' : '0';
    s.querySelector('[data-toggle-bloque]')?.setAttribute('aria-expanded', String(abierto));
  });
}

function toggleTodosBloquesPlantilla(abrir) {
  document.querySelectorAll('#tablaPlantillaMaestra button[data-toggle-bloque]')
    .forEach((b) => toggleBloquePlantilla(b.dataset.toggleBloque, abrir));
}

// Buscador por cuenta o concepto: muestra solo las líneas que coinciden, aunque su
// bloque esté colapsado. Solo oculta filas: los totales y lo digitado no cambian.
let filtroCuentaPlantilla = '';
let filtroBloquePlantilla = '';

function filtrarPlantillaPorCuenta(texto) {
  filtroCuentaPlantilla = String(texto || '');
  const tabla = el('tablaPlantillaMaestra');
  if (!tabla) return;
  const activo = filtroCuentaPlantilla.trim() !== '';
  const texto2 = normConceptoPlantilla(filtroCuentaPlantilla).toLowerCase();
  const digitos = filtroCuentaPlantilla.replace(/[\s.\-]/g, ''); // cuenta pegada con espacios o puntos
  const esCuenta = /^\d+$/.test(digitos);
  let n = 0;
  tabla.querySelectorAll('tbody tr').forEach((tr) => {
    const coincide = activo && ((esCuenta && (tr.dataset.cuenta || '').includes(digitos))
      || (tr.dataset.concepto || '').includes(texto2));
    tr.toggleAttribute('data-coincide', coincide);
    if (coincide) n += 1;
  });
  tabla.querySelectorAll('.bloqueCard').forEach((s) => {
    s.toggleAttribute('data-sin-coincidencia', activo && !s.querySelector('tbody tr[data-coincide]'));
  });
  tabla.toggleAttribute('data-filtrando', activo);
  const info = el('plantillaCuentaInfo');
  if (info) info.textContent = !activo ? '' : n ? `${n} ${n === 1 ? 'fila' : 'filas'}` : 'Ninguna fila coincide.';
}

function filtrarPlantillaPorBloque(clave) {
  filtroBloquePlantilla = String(clave || '');
  const tabla = el('tablaPlantillaMaestra');
  if (!tabla) return;
  tabla.toggleAttribute('data-un-bloque', filtroBloquePlantilla !== '');
  tabla.querySelectorAll('.bloqueCard').forEach((s) => {
    s.toggleAttribute('data-elegido', s.dataset.bloqueCard === filtroBloquePlantilla);
  });
  if (filtroBloquePlantilla) toggleBloquePlantilla(filtroBloquePlantilla, true);
}

function limpiarFiltroCuentaPlantilla() {
  const inp = el('plantillaCuentaQ');
  if (inp) { inp.value = ''; inp.focus(); }
  const sel = el('plantillaBloqueSel');
  if (sel) sel.value = '';
  filtrarPlantillaPorCuenta('');
  filtrarPlantillaPorBloque('');
}

// Boton "Exportar a Excel" de la Plantilla Maestra: Soportes Carga Masiva de la
// jornada (GET .../soportes-carga-masiva.xlsx), hojas VISA, PMD y ESTRUCTURA en
// el formato de Docs/SOPORTES_CARGA_MASIVA_20261130.xlsx, sin formulas.
async function exportarConciliacionExcel() {
  const boton = el('exportarConciliacionExcel');
  const id = Number(idJornadaConciliacion);
  const fecha = fechaConciliacion;
  if (!Number.isSafeInteger(id) || id <= 0 || !fecha) {
    alert('Seleccione una fecha contable con jornada antes de exportar.');
    return;
  }
  const texto = boton ? boton.textContent : '';
  if (boton) { boton.disabled = true; boton.textContent = 'Exportando…'; }
  try {
    const r = await apiFetch(`${API}/jornadas/${encodeURIComponent(id)}/soportes-carga-masiva.xlsx`, { cache: 'no-store' });
    if (!r.ok) throw new Error(`No fue posible generar los soportes de la jornada ${id} (HTTP ${r.status}).`);
    if (!(r.headers.get('Content-Type') || '').includes('spreadsheetml.sheet')) throw new Error('El servidor no devolvió un Excel.');
    if (id !== Number(idJornadaConciliacion)) throw new Error('La jornada cambió durante la descarga; vuelva a exportar.');
    const url = URL.createObjectURL(await r.blob());
    const a = document.createElement('a');
    a.href = url;
    a.download = `SOPORTES_CARGA_MASIVA_${String(fecha).replaceAll('-', '')}.xlsx`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 60000);
  } catch (e) {
    alert(e.message || String(e));
  } finally {
    const b = el('exportarConciliacionExcel');
    if (b) { b.disabled = false; b.textContent = texto || 'Exportar a Excel'; }
  }
}

function togglePlantillaCargaMasiva() {
  plantillaVerCargaMasiva = !plantillaVerCargaMasiva;
  renderPaginaPlantillaMaestra(contPaginaPlantilla);
}

// Vista principal de "Resultados de conciliación" (ver renderTablaResultado).
function renderPaginaPlantillaMaestra(cont) {
  if (!cont) return;
  contPaginaPlantilla = cont;
  const d = ultimoCierreCredibanco;
  const p = d?.plantilla_maestra;
  if (!p) {
    cont.innerHTML = '<div class="emptyDetail">No hay Plantilla Maestra calculada para esta jornada (falta el diagnóstico Credibanco).</div>';
    return;
  }
  const { filas } = construirPlantillaExcel(p, ultimaConciliacionVisa);
  filasPlantillaActual = filas;
  asignarBloquesPlantilla(filas);
  const ctx = { fechaRefe: fechaRefePlantilla(d.fecha_contable || fechaConciliacion), controles: p.controles };
  const total = filas.find((f) => f.tipo === 'total') || {};
  const dif = filas.find((f) => f.tipo === 'diferencia') || {};
  const lineas = filas.filter((f) => f.tipo === 'linea');
  const conValor = lineas.filter((f) => f.fuente != null && f.fuente !== 'MANUAL').length;
  const digitadas = lineas.filter((f) => f.fuente === 'MANUAL').length;
  const porDigitar = lineas.filter((f) => f.capturable && f.fuente !== 'MANUAL').length;
  const cm = plantillaVerCargaMasiva;
  const thCM = ['Centro (H)', 'Cuenta (I)', 'Moneda (J)', 'Cta. banco (K)', 'Referencia (L)', 'Valor (M)', 'Descripción (N)', 'P', 'Q', 'R']
    .map((t) => `<th class="cm">${t}</th>`).join('');
  const thead = `<thead><tr>
      <th>Fila</th><th>Cuenta (B)</th><th>Concepto (C)</th><th>NIT (D)</th><th>REFE (E)</th><th>Débito (F)</th><th>Crédito (G)</th>${thCM}<th>Fuente</th><th>Estado</th>
    </tr></thead>`;
  const opcionesBloque = filas.filter((f) => f.tituloBloque)
    .map((f, i) => `<option value="${esc(f.tituloBloque.clave)}">${String(i + 1).padStart(2, '0')} · ${esc(tituloBloquePlantilla(f.tituloBloque))}</option>`).join('');
  const cuentasUnicas = new Set(lineas.map((f) => f.cuenta).filter(Boolean)).size;
  cont.innerHTML = `
    <p class="vistaResumen">Vista Visa: Plantilla Maestra · Jornada ${Number(d.id_jornada)} · ${esc(d.fecha_contable || fechaConciliacion || '—')} · ${cuentasUnicas} cuentas únicas · ${lineas.length} líneas de plantilla · Formato: ${esc(PLANTILLA_MAESTRA_LAYOUT.fuente)}</p>
    <div class="flow summaryFlow flow5">
      <div class="fc"><small>TOTAL DÉBITO (F201)</small><b id="pmTotalDebito">${money(total.debito)}</b></div>
      <div class="fc"><small>TOTAL CRÉDITO (G201)</small><b id="pmTotalCredito">${money(total.credito)}</b></div>
      <div class="fc"><small>DIFERENCIA (F202)</small><b id="pmDiferencia">${money(dif.diferencia)}</b></div>
      <div class="fc"><small>LÍNEAS CON VALOR AUTOMÁTICO</small><b>${conValor} de ${lineas.length}</b></div>
      <div class="fc"><small>DIGITADAS / POR DIGITAR</small><b>${digitadas} / ${porDigitar}</b></div>
    </div>
    <details class="notaPlantilla"><summary>Cómo se arma la Plantilla Maestra</summary><p class="friendlyNote">Misma hoja VISA que se sube por carga masiva: filas 4 a 197 en el mismo orden, con CUENTA, CONCEPTO, NIT, REFE (fecha de la jornada en DDMMAA), DEBITO y CREDITO, y las columnas de carga masiva H-N y P-R con las fórmulas de la hoja (Valor M = Débito − Crédito). Los valores que el sistema ya calcula (Carta de Compensación, TOTALES CAET/CANT, td cuadre DEPO + HA22 y la compensación VISA) se ubican por cuenta y concepto; en los bloques Cuadre canje enviado (filas 4 a 29) y Cuadre canje manual (filas 42 a 54), las filas sin fuente automática (por ejemplo la fila 4, que sale de la consulta 3270 HA26) se <b>digitan</b> en las casillas de Débito y Crédito: los totales se recalculan al escribir y el valor se guarda solo al salir de la casilla; mientras estén vacías cuentan como 0 en los totales. En la hoja las filas 198, 199 y 201 son valores pegados; aquí se recalculan con la fórmula que se ve al lado. Pasa el cursor sobre ⓘ para ver de dónde sale cada fila.</p></details>
    ${alertasPlantillaHtml(filas)}
    ${avisosPlantillaHtml(p)}
    <div class="filtrosPlantilla">
      <label class="campoFiltro"><span>Buscar cuenta / concepto</span>
        <input type="text" id="plantillaCuentaQ" class="search" autocomplete="off" placeholder="Ej. 299095302"
          value="${esc(filtroCuentaPlantilla)}" oninput="filtrarPlantillaPorCuenta(this.value)"></label>
      <label class="campoFiltro"><span>Bloque de plantilla</span>
        <select id="plantillaBloqueSel" class="select" onchange="filtrarPlantillaPorBloque(this.value)">
          <option value="">Todos los bloques</option>${opcionesBloque}
        </select></label>
      <button type="button" class="btn" id="plantillaCuentaLimpiar" onclick="limpiarFiltroCuentaPlantilla()">Limpiar filtros</button>
      <button type="button" class="btn" id="exportarConciliacionExcel" onclick="exportarConciliacionExcel()"
        title="Soportes Carga Masiva de la jornada (hojas VISA, PMD y ESTRUCTURA), en el formato de SOPORTES_CARGA_MASIVA">Exportar a Excel</button>
      <small class="muted" id="plantillaCuentaInfo" role="status" aria-live="polite"></small>
    </div>
    <div class="accionesPlantilla">
      <label class="checkCM"><input type="checkbox" ${cm ? 'checked' : ''} onchange="togglePlantillaCargaMasiva()"> Mostrar columnas de carga masiva (H-N, P-R)</label>
      <small class="muted" id="capturaPlantillaMensaje">Los valores digitados recalculan los totales al escribir y se guardan solos al salir de la casilla.</small>
      <button type="button" class="btn" onclick="toggleTodosBloquesPlantilla(true)">Expandir bloques</button>
      <button type="button" class="btn" onclick="toggleTodosBloquesPlantilla(false)">Colapsar bloques</button>
    </div>
    ${cm ? '' : '<style>#tablaPlantillaMaestra .cm{display:none}</style>'}
    ${typeof integralPanelHtml === 'function' ? integralPanelHtml('plantilla') : ''}
    <div id="tablaPlantillaMaestra" class="bloquesPlantilla">${bloquesPlantillaHtml(filas, ctx, thead)}</div>
    <p class="filterHint">—: sin fuente automática para la fila. Las tarjetas Σ muestran subtotales agregados, el total (F201) y la diferencia (F202); el total de cada bloque va al final de su tarjeta.</p>`;
  if (filtroBloquePlantilla && filas.some((f) => f.tituloBloque?.clave === filtroBloquePlantilla)) {
    el('plantillaBloqueSel').value = filtroBloquePlantilla;
    filtrarPlantillaPorBloque(filtroBloquePlantilla);
  } else {
    filtroBloquePlantilla = '';
  }
  filtrarPlantillaPorCuenta(filtroCuentaPlantilla);
}

// ---- Vista "Mastercard · Formato PMD" ----
// Replica la hoja REDEBAN MASTER de "Soportes Carga Masiva": cada código de
// operación PMD se asigna a una cuenta contable; Débito = VLOOKUP del lado
// débito (Valor, Comisión intercambio o Comisión administrativa según el tipo
// A/B/C), Crédito = el mismo valor del lado crédito × -1, Valor neto = D + C.
// Las filas salen de /redeban-master (se pide al abrir la vista); el cuadre por
// cuenta (Valor PMD vs Host) reutiliza el cierre Redeban ya cargado.
const TIPO_OPERACION_PMD = {
  A: 'A. Valor neto de la operación', B: 'B. Comisión de intercambio',
  C: 'C. Comisión administrativa', OTRO: 'Cancelación partida Ban. Rep',
};
const ESTADO_FILA_MASTER = {
  CALCULADO: ['', ''], SIN_MOVIMIENTO_PMD: ['Sin movimiento', 'info'],
  NIVEL_DUPLICADO: ['Código duplicado en PMD', 'warn'], CAPTURA_MANUAL: ['Captura manual', 'warn'],
};
const COLUMNAS_PMD_MEDIDAS = [
  ['cantidad', 'Cantidad'], ['valor', 'Valor'], ['comision_intercambio', 'Comisión Intercambio'],
  ['comision_admin', 'Comisión Administrativa'], ['neto', 'Neto'],
];
const MASTER_POR_PAGINA = 100;
const cantidadPmd = (v) => (v != null ? Number(v).toLocaleString('es-CO') : '—');
let hojaMaster = null;          // respuesta de /redeban-master
let hojaMasterJornada = null;   // jornada de hojaMaster (o de la carga en curso)
let hojaMasterError = null;
const filtroMaster = { q: '', cuenta: '', tipo: '', soloMovimiento: true, pagina: 0 };

function reiniciarHojaMaster() {
  hojaMaster = null;
  hojaMasterJornada = null;
  hojaMasterError = null;
  Object.assign(filtroMaster, { q: '', cuenta: '', tipo: '', soloMovimiento: true, pagina: 0 });
}

async function cargarHojaMaster() {
  const jornada = idJornadaConciliacion;
  hojaMasterJornada = jornada;
  hojaMaster = null;
  hojaMasterError = null;
  try {
    const r = await apiFetch(`${API}/jornadas/${jornada}/redeban-master`);
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    const d = await r.json();
    if (hojaMasterJornada !== jornada) return; // cambió la fecha mientras tanto
    hojaMaster = d;
  } catch (e) {
    if (hojaMasterJornada !== jornada) return;
    hojaMasterError = e.message || String(e);
  }
  if (vistaResultado === 'mastercard') renderVistaMastercardPmd(el('reconVistaMastercard'));
}

function filaMasterConMovimiento(f) {
  if (f.estado !== 'CALCULADO' && f.estado !== 'SIN_MOVIMIENTO_PMD') return true; // manual o incompleta
  return [f.debito, f.credito].some((v) => v != null && Number(v) !== 0);
}

function filasMasterFiltradas() {
  const q = filtroMaster.q.toLowerCase().trim();
  return (hojaMaster?.filas || []).filter((f) => (!filtroMaster.soloMovimiento || filaMasterConMovimiento(f))
    && (!filtroMaster.cuenta || f.cuenta === filtroMaster.cuenta)
    && (!filtroMaster.tipo || f.tipo === filtroMaster.tipo)
    && (!q || [f.cuenta, f.codigo_pmd, f.nombre_operacion, f.validacion, f.dispositivo]
      .some((x) => String(x || '').toLowerCase().includes(q))));
}

function celdaHostMaster(h) {
  if (!h || h.estado === 'INSUMO_FALTANTE') return '<td class="num muted">—</td>';
  // La diferencia solo cuenta en las fuentes que se consultan para la cuenta.
  const dif = h.obligatoria && h.diferencia != null && Number(h.diferencia) !== 0
    ? `<br><small class="muted">dif. ${money(h.diferencia)}</small>` : '';
  return `<td class="num" title="${esc(h.estado)}">${h.obligatoria ? '* ' : ''}${money(h.neto)}${dif}</td>`;
}

function cuadreCuentasMasterHtml() {
  const cuentas = (ultimoCierreRedeban?.cuentas || []).filter((c) => c.neto_pmd == null || Number(c.neto_pmd) !== 0
    || FUENTES_HOST.some((tx) => c.host?.[tx]?.neto != null && Number(c.host[tx].neto) !== 0));
  if (!cuentas.length) return '<div class="emptyDetail">Sin cuentas con valor PMD ni movimientos Host.</div>';
  const filas = cuentas.map((c) => `<tr>
      <td><a href="#" onclick="filtrarHojaMasterCuenta('${esc(c.cuenta)}');return false">${esc(c.cuenta)}</a></td>
      <td class="num">${money(c.debito)}</td><td class="num">${money(c.credito)}</td><td class="num"><b>${money(c.neto_pmd)}</b></td>
      ${FUENTES_HOST.map((tx) => celdaHostMaster(c.host?.[tx])).join('')}
      <td>${tagRedeban(c.estado)}</td>
      <td><button type="button" class="btn" onclick="abrirAgenteIntegral('cuenta', ${esc(JSON.stringify(String(c.cuenta)))}, '¿Por qué cuadra o no esta cuenta contra Host?')"
        title="Abre el agente integral con las filas y el cuadre de esta cuenta">✦ IA</button></td></tr>`).join('');
  return `<div class="card" style="padding:0"><div class="tableScroll"><table class="reconTable"><thead><tr>
      <th>Cuenta</th><th class="num">Débito</th><th class="num">Crédito</th><th class="num">Valor PMD</th>
      ${FUENTES_HOST.map((tx) => `<th class="num">${tx} neto</th>`).join('')}<th>Estado</th><th>IA</th>
    </tr></thead><tbody>${filas}</tbody></table></div></div>
    <p class="filterHint">Valor PMD = SUMIF de la columna Valor neto por cuenta, como el bloque "CUADRE CTA" de la hoja. Host: neto (debe − haber) de cada fuente, sin sumarlas entre sí; * fuente que se consulta para la cuenta; dif. = Valor PMD − neto Host. Clic en la cuenta para ver sus filas.</p>`;
}

function filtrarHojaMasterCuenta(cuenta) {
  Object.assign(filtroMaster, { cuenta, pagina: 0 });
  const sel = el('mcCuenta');
  if (sel) sel.value = cuenta;
  renderHojaMasterTabla();
  el('mcHoja')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
}

function cambiarFiltroMaster(campo, valor) {
  filtroMaster[campo] = valor;
  filtroMaster.pagina = 0;
  renderHojaMasterTabla();
}

function paginaHojaMaster(delta) {
  filtroMaster.pagina += delta;
  renderHojaMasterTabla();
}

function renderHojaMasterTabla() {
  const cont = el('mcHojaTabla');
  if (!cont) return;
  const filas = filasMasterFiltradas();
  const paginas = Math.max(1, Math.ceil(filas.length / MASTER_POR_PAGINA));
  filtroMaster.pagina = Math.min(Math.max(0, filtroMaster.pagina), paginas - 1);
  const ini = filtroMaster.pagina * MASTER_POR_PAGINA;
  const cuerpo = filas.slice(ini, ini + MASTER_POR_PAGINA).map((f) => {
    const [estado, clase] = ESTADO_FILA_MASTER[f.estado] || [f.estado, 'warn'];
    return `<tr${f.estado === 'CAPTURA_MANUAL' ? ' class="pmdControl"' : ''}>
      <td>${esc(f.cuenta || '—')}</td><td>${esc(f.centro || '')}</td>
      <td>${esc(TIPO_OPERACION_PMD[f.tipo] || f.tipo)}</td><td>${esc(f.codigo_pmd || '')}</td>
      <td class="pmdProducto">${esc(f.nombre_operacion || '')}</td>
      <td class="num">${money(f.debito)}</td><td class="num">${money(f.credito)}</td><td class="num"><b>${money(f.neto)}</b></td>
      <td class="num">${cantidadPmd(f.cantidad_debito)}</td><td class="num">${cantidadPmd(f.cantidad_credito)}</td>
      <td>${estado ? `<span class="tag ${clase}">${esc(estado)}</span>` : ''}${f.tipo_inconsistente ? ' <span class="tag warn" title="El tipo de la fila no coincide con las columnas que trae la fórmula del Excel">Tipo inconsistente</span>' : ''}</td>
      <td>${esc(f.nivel_1 || '')}</td><td>${esc(f.nivel_2 || '')}</td><td>${esc(f.movimiento || '')}</td>
      <td>${esc(f.emisor_adquirente || '')}</td><td class="pmdValidacion">${esc(f.validacion || '')}</td>
      <td>${esc(f.reporte || '')}</td><td>${esc(f.grupo_movimiento || '')}</td><td>${esc(f.dispositivo || '')}</td>
    </tr>`;
  }).join('') || '<tr><td colspan="19" class="muted">Ninguna fila cumple los filtros.</td></tr>';
  cont.innerHTML = `
    <div class="card" style="padding:0"><div class="tableScroll pmdScroll"><table class="reconTable pmdTable"><thead><tr>
      <th>Cuenta contable</th><th>Centro de costos</th><th>Tipo operación</th><th>Cód. operación</th><th>Nombre operación</th>
      <th class="num">Débito</th><th class="num">Crédito</th><th class="num">Valor neto</th><th class="num">Cant. trx DB</th><th class="num">Cant. trx CR</th>
      <th>Estado</th><th>Nivel 1</th><th>Nivel 2</th><th>Mov. nal / internal</th><th>Emisor / adquirente</th>
      <th>Validación</th><th>Reporte actual comp</th><th>Movimiento</th><th>Dispositivo</th>
    </tr></thead><tbody>${cuerpo}</tbody></table></div></div>
    <div class="detailPager"><span class="pagerInfo">${filas.length ? `Filas ${ini + 1}–${Math.min(ini + MASTER_POR_PAGINA, filas.length)} de ${filas.length}` : 'Sin filas'}</span>
      <span><button type="button" class="btn" ${filtroMaster.pagina === 0 ? 'disabled' : ''} onclick="paginaHojaMaster(-1)">Anterior</button>
      <button type="button" class="btn" ${filtroMaster.pagina >= paginas - 1 ? 'disabled' : ''} onclick="paginaHojaMaster(1)">Siguiente</button></span></div>`;
}

function archivoPmdHtml(filasPmd) {
  if (!filasPmd.length) return '';
  const celdas = (f, lado) => COLUMNAS_PMD_MEDIDAS.map(([k]) => {
    const v = f[`${lado}_${k}`];
    return `<td class="num">${k === 'cantidad' ? cantidadPmd(v) : money(v)}</td>`;
  }).join('');
  const cuerpo = filasPmd.map((f) => `<tr${f.info === 'CONTROL' ? ' class="pmdControl"' : ''}>
      <td class="pmdProducto">${esc(f.producto_servicio || '—')}</td><td>${esc(f.nivel || '—')}</td>
      ${celdas(f, 'debito')}${celdas(f, 'credito')}
      <td class="num">${money(f.total)}</td><td>${f.info ? `<span class="tag info">${esc(f.info)}</span>` : ''}</td>
    </tr>`).join('');
  const medidas = COLUMNAS_PMD_MEDIDAS.map(([, t]) => `<th class="num">${t}</th>`).join('');
  return `<details class="section pmdArchivo"><summary>Archivo PMD de la jornada (hoja PMD, fuente de los VLOOKUP) · ${filasPmd.length} filas</summary>
    <div class="card" style="padding:0"><div class="tableScroll pmdScroll"><table class="reconTable pmdTable"><thead>
      <tr><th rowspan="2">Producto / Servicio</th><th rowspan="2">Nivel</th><th colspan="5" class="pmdGrupo">DÉBITO</th><th colspan="5" class="pmdGrupo">CRÉDITO</th><th rowspan="2" class="num">Total</th><th rowspan="2">INFO</th></tr>
      <tr>${medidas}${medidas}</tr>
    </thead><tbody>${cuerpo}</tbody></table></div></div></details>`;
}

function renderVistaMastercardPmd(cont) {
  if (!cont) return;
  if (hojaMasterJornada !== idJornadaConciliacion) {
    cont.innerHTML = '<div class="emptyDetail">Calculando hoja REDEBAN MASTER…</div>';
    void cargarHojaMaster();
    return;
  }
  if (hojaMasterError) {
    cont.innerHTML = `<div class="emptyDetail">No se pudo calcular la hoja REDEBAN MASTER: ${esc(hojaMasterError)}</div>`;
    return;
  }
  if (!hojaMaster) {
    cont.innerHTML = '<div class="emptyDetail">Calculando hoja REDEBAN MASTER…</div>';
    return;
  }
  const d = hojaMaster;
  if (d.estado === 'INSUMO_PMD_FALTANTE') {
    cont.innerHTML = '<div class="explain"><b>Sin archivo PMD procesado.</b> Carga el insumo PMD de esta jornada en Insumos para ver el formato PMD.</div>';
    return;
  }
  const t = d.totales || {};
  const cuentasHoja = [...new Set(d.filas.map((f) => f.cuenta).filter((c) => c && c !== 'N/A' && c !== 'None'))].sort((a, b) => a.localeCompare(b));
  cont.innerHTML = `
    <h3 class="section">Mastercard · Formato PMD</h3>
    <p class="muted">Fecha contable ${esc(d.fecha_contable || fechaConciliacion || '—')} · Jornada ${Number(d.id_jornada)} · Hoja ${esc(d.anotaciones?.hoja || 'REDEBAN MASTER')} de ${esc(d.anotaciones?.archivo || '—')} · Homologación ${esc(d.catalogo?.version || '')}</p>
    <div class="flow summaryFlow">
      <div class="fc"><small>TOTAL DÉBITO</small><b>${money(t.debito)}</b></div>
      <div class="fc"><small>TOTAL CRÉDITO</small><b>${money(t.credito)}</b></div>
      <div class="fc"><small>VALOR NETO (SUMA P)</small><b>${money(t.neto)}</b></div>
      <div class="fc"><small>FILAS CON MOVIMIENTO</small><b>${Number(t.con_movimiento || 0)} de ${Number(t.filas || 0)}</b></div>
    </div>
    <p class="friendlyNote">Misma lógica de la hoja <b>REDEBAN MASTER</b>: cada código de operación PMD tiene su cuenta contable y centro de costos. <b>Débito</b> = valor del lado débito del PMD para ese código (Valor si es tipo A, Comisión intercambio si es B, Comisión administrativa si es C); <b>Crédito</b> = el mismo valor del lado crédito × −1; <b>Valor neto</b> = Débito + Crédito. Un código que no viene en el PMD cuenta 0, como el IFERROR del Excel. Las filas de <b>captura manual</b> (G.M.F, pago compensación Redeban, etc.) se digitan en el Excel y aquí quedan sin valor.${Number(t.incompletas) ? ` <b>${Number(t.incompletas)} filas sin cifra</b> (código duplicado en el PMD): los totales no se calculan.` : ''}</p>
    ${typeof integralPanelHtml === 'function' ? integralPanelHtml('mastercard') : ''}
    <h3 class="section">Cuadre por cuenta</h3>
    ${cuadreCuentasMasterHtml()}
    <h3 class="section" id="mcHoja">Hoja REDEBAN MASTER</h3>
    <div class="toolbar">
      <input id="mcBuscar" class="search" placeholder="Buscar cuenta, código, operación, validación…" aria-label="Buscar en la hoja" value="${esc(filtroMaster.q)}" oninput="cambiarFiltroMaster('q', this.value)">
      <select id="mcCuenta" class="select" aria-label="Filtrar por cuenta" onchange="cambiarFiltroMaster('cuenta', this.value)">
        <option value="">Todas las cuentas</option>${cuentasHoja.map((c) => `<option value="${esc(c)}"${c === filtroMaster.cuenta ? ' selected' : ''}>${esc(c)}</option>`).join('')}
      </select>
      <select class="select" aria-label="Filtrar por tipo de operación" onchange="cambiarFiltroMaster('tipo', this.value)">
        <option value="">Todos los tipos</option>${Object.entries(TIPO_OPERACION_PMD).map(([k, v]) => `<option value="${k}"${k === filtroMaster.tipo ? ' selected' : ''}>${esc(v)}</option>`).join('')}
      </select>
      <label class="select" style="display:flex;align-items:center;gap:6px"><input type="checkbox" ${filtroMaster.soloMovimiento ? 'checked' : ''} onchange="cambiarFiltroMaster('soloMovimiento', this.checked)"> Solo con movimiento</label>
    </div>
    <div id="mcHojaTabla"></div>
    ${archivoPmdHtml(Array.isArray(ultimoCierreRedeban?.filas_pmd) ? ultimoCierreRedeban.filas_pmd : [])}`;
  renderHojaMasterTabla();
}

// ---- Conciliación Redeban: cuadre con la hoja ESTRUCTURA (ver cierre-redeban) ----
// Cada código de operación PMD se asigna a una cuenta con la homologación de la
// plantilla de cuadre Redeban; cada cuenta se compara contra HA22, HA26 y HA32
// por separado (nunca se suman). "*" marca las fuentes que se consultan para la cuenta.
let ultimoCierreRedeban = null;
let redebanCuentasPagina = 0;
let redebanValidadorPagina = 0;
let redebanCuentaSel = null;
const REDEBAN_PAGE_SIZE = 10;
const FUENTES_REDEBAN = ['HA22', 'HA26', 'HA32'];

const ESTADO_REDEBAN_LABEL = {
  CONCILIADO: 'Conciliado',
  CON_DIFERENCIA: 'Con diferencia',
  PENDIENTE_CONCILIACION: 'Pendiente (falta fuente Host)',
  SIN_INFORMACION: 'Sin información PMD',
  SIN_CONSULTA_HOST: 'Sin consulta Host definida',
  CUADRA: 'Cuadra',
  DESCUADRE: 'Descuadre',
  SIN_FILAS_ESTRUCTURA: 'Sin filas en ESTRUCTURA',
};

function badgeForRedeban(estado) {
  const e = String(estado || '');
  if (/^(CONCILIADO|CUADRA|COINCIDE|CALCULADO)$/.test(e)) return 'ok';
  if (/^(SIN_CONSULTA_HOST|SIN_MOVIMIENTO)/.test(e)) return 'info';
  return 'warn';
}

function tagRedeban(estado) {
  return `<span class="tag ${badgeForRedeban(estado)}" title="${esc(estado || '')}">${esc(ESTADO_REDEBAN_LABEL[estado] || estado || '—')}</span>`;
}

function paginarRedeban(lista, pagina) {
  const total = lista.length;
  const paginas = Math.max(1, Math.ceil(total / REDEBAN_PAGE_SIZE));
  const p = Math.min(Math.max(pagina, 0), paginas - 1);
  const inicio = p * REDEBAN_PAGE_SIZE;
  return { p, paginas, total, inicio, items: lista.slice(inicio, inicio + REDEBAN_PAGE_SIZE) };
}

function pagerRedeban(pg, etiqueta, idPrev, idNext) {
  return `<div class="detailPager">
      <span class="pagerInfo">${etiqueta} ${pg.total ? pg.inicio + 1 : 0}-${pg.inicio + pg.items.length} de ${pg.total} · ${REDEBAN_PAGE_SIZE} por página</span>
      <div class="pager">
        <button class="btn" id="${idPrev}" ${pg.p === 0 ? 'disabled' : ''}>‹ Anterior</button>
        <span class="muted">Página ${pg.p + 1} de ${pg.paginas}</span>
        <button class="btn" id="${idNext}" ${pg.p >= pg.paginas - 1 ? 'disabled' : ''}>Siguiente ›</button>
      </div>
    </div>`;
}

const montoRedeban = (v) => (v != null ? fmtMoney(v) : '—');

function alertasRedeban(d) {
  const bloques = [
    ['Operaciones PMD sin fila en ESTRUCTURA', d.codigos_pmd_sin_estructura, ['Código PMD', 'Producto / servicio', 'Débito neto', 'Crédito neto'],
      (x) => [esc(x.codigo_pmd), esc(x.producto_servicio || ''), montoRedeban(x.debito_neto), montoRedeban(x.credito_neto)]],
    ['Operaciones con cobertura parcial (falta algún tipo A/B/C)', d.codigos_pmd_cobertura_parcial, ['Código PMD', 'Tipos en ESTRUCTURA', 'Neto PMD', 'Neto ESTRUCTURA', 'Diferencia'],
      (x) => [esc(x.codigo_pmd), esc((x.tipos_en_estructura || []).join(', ')), montoRedeban(x.neto_pmd), montoRedeban(x.neto_estructura), montoRedeban(x.diferencia)]],
    ['Movimientos PMD en filas sin cuenta contable', d.movimientos_pmd_sin_cuenta, ['Fila', 'Código PMD', 'Tipo', 'Neto', 'Estado'],
      (x) => [x.fila, esc(x.codigo_pmd), esc(x.tipo), montoRedeban(x.neto), esc(x.estado)]],
    ['Filas de ESTRUCTURA cuyo tipo no coincide con sus índices', d.filas_tipo_inconsistente, ['Fila', 'Cuenta', 'Código PMD', 'Tipo', 'Neto'],
      (x) => [x.fila, esc(x.cuenta), esc(x.codigo_pmd), esc(x.tipo), montoRedeban(x.neto)]],
  ].filter(([, lista]) => (lista || []).length);
  const avisos = (d.advertencias || []).map((a) => `<p class="filterHint">⚠ ${esc(a)}</p>`).join('');
  if (!bloques.length && !avisos) return '';
  const detalles = bloques.map(([titulo, lista, cabeceras, fila]) => `<details class="section">
      <summary style="cursor:pointer"><b>${esc(titulo)}</b> <span class="tag warn">${lista.length}</span></summary>
      <div class="tableScroll"><table class="reconTable"><thead><tr>${cabeceras.map((c) => `<th>${c}</th>`).join('')}</tr></thead>
      <tbody>${lista.map((x) => `<tr>${fila(x).map((v) => `<td>${v}</td>`).join('')}</tr>`).join('')}</tbody></table></div>
    </details>`).join('');
  return `<div class="card section"><div class="title">Alertas del cuadre</div>${avisos}${detalles}</div>`;
}

async function cargarCierreRedeban() {
  const cont = el('cierreRedebanContent');
  if (!cont) return;
  ultimoCierreRedeban = null;
  reiniciarHojaMaster();
  if (!idJornadaConciliacion) {
    cont.innerHTML = '<div class="emptyDetail">Selecciona una fecha contable para ver el cuadre Redeban de esta jornada.</div>';
    return;
  }
  cont.innerHTML = '<div class="emptyDetail">Cargando cuadre Redeban…</div>';
  let r;
  try {
    r = await apiFetch(`${API}/jornadas/${idJornadaConciliacion}/cierre-redeban`);
  } catch (e) {
    cont.innerHTML = `<div class="emptyDetail">No se pudo cargar el cuadre Redeban: ${esc(e.message || e)}</div>`;
    return;
  }
  if (!r.ok) {
    cont.innerHTML = `<div class="emptyDetail">No se pudo cargar el cuadre Redeban (HTTP ${r.status}).</div>`;
    return;
  }
  const d = await r.json();
  ultimoCierreRedeban = d;
  redebanCuentasPagina = 0;
  redebanValidadorPagina = 0;
  redebanCuentaSel = null;

  if (d.estado === 'INSUMO_PMD_FALTANTE') {
    cont.innerHTML = '<div class="explain"><b>Sin archivo PMD procesado.</b> Carga el insumo PMD de esta jornada en Insumos para ver el cuadre Redeban.</div>';
    return;
  }

  const res = d.resumen || {};
  const cat = d.catalogo || {};
  cont.innerHTML = `
    <div class="explain">Homologación PMD → cuenta: hoja ESTRUCTURA de <b>${esc(cat.archivo || '')}</b> (${cat.filas ?? 0} filas, ${esc(cat.version || '')}). Fuentes Host procesadas: ${esc((d.fuentes_host_procesadas || []).join(', ') || 'ninguna')}. Cada cuenta se compara contra HA22, HA26 y HA32 por separado: diferencia = neto PMD − (debe − haber). <b>*</b> marca la fuente que se consulta para esa cuenta.</div>
    <div class="flow summaryFlow">
      <div class="fc"><small>CUENTAS</small><b>${res.cuentas ?? 0}</b></div>
      <div class="fc"><small>CONCILIADAS</small><b>${res.CONCILIADO ?? 0}</b></div>
      <div class="fc"><small>CON DIFERENCIA</small><b>${res.CON_DIFERENCIA ?? 0}</b></div>
      <div class="fc"><small>PENDIENTES</small><b>${res.PENDIENTE_CONCILIACION ?? 0}</b></div>
      <div class="fc"><small>SIN CONSULTA HOST</small><b>${res.SIN_CONSULTA_HOST ?? 0}</b></div>
      <div class="fc"><small>SIN INFORMACIÓN</small><b>${res.SIN_INFORMACION ?? 0}</b></div>
    </div>
    ${alertasRedeban(d)}
    <div class="card section">
      <div class="title">Cuadre por cuenta <span class="muted">(clic en la cuenta para ver sus operaciones)</span></div>
      <div id="redebanCuentasWrap"></div>
    </div>
    <div id="redebanOperacionesWrap"></div>
    <div class="card section">
      <div class="title">VALIDADOR · ESTRUCTURA vs PMD por nivel 1</div>
      <div id="redebanValidadorWrap"></div>
      <p class="filterHint">Control = neto de ESTRUCTURA + total PMD del nivel. Debe dar 0: si no, hay operaciones PMD que ESTRUCTURA no asigna completas (ver Alertas).</p>
    </div>`;
  renderRedebanCuentas();
  renderRedebanValidador();
}

function celdasHostRedeban(c) {
  return FUENTES_REDEBAN.map((f) => {
    const h = (c.host || {})[f] || {};
    const marca = h.obligatoria ? ' <b title="Fuente que se consulta para esta cuenta">*</b>' : '';
    return `<td class="num" title="${esc(h.estado || '')}">${montoRedeban(h.neto)}${marca}</td><td class="num">${montoRedeban(h.diferencia)}</td>`;
  }).join('');
}

function renderRedebanCuentas() {
  const wrap = el('redebanCuentasWrap');
  const d = ultimoCierreRedeban;
  if (!wrap || !d) return;
  const pg = paginarRedeban(d.cuentas || [], redebanCuentasPagina);
  redebanCuentasPagina = pg.p;
  const filas = pg.items.map((c) => `<tr>
      <td><a href="#" class="redebanCuentaLink" data-cuenta="${esc(c.cuenta)}">${esc(c.cuenta)}</a></td>
      <td class="num">${montoRedeban(c.neto_pmd)}</td>
      ${celdasHostRedeban(c)}
      <td>${tagRedeban(c.estado)}</td>
    </tr>`).join('');
  wrap.innerHTML = `
    <div class="tableScroll"><table class="reconTable"><thead><tr>
      <th>Cuenta</th><th>Neto PMD</th><th>HA22 Neto</th><th>HA22 Dif.</th><th>HA26 Neto</th><th>HA26 Dif.</th><th>HA32 Neto</th><th>HA32 Dif.</th><th>Estado</th>
    </tr></thead><tbody>${filas || '<tr><td colspan="9" class="muted">Sin cuentas en ESTRUCTURA.</td></tr>'}</tbody></table></div>
    ${pagerRedeban(pg, 'Cuentas', 'btnRedebanCuentasAnterior', 'btnRedebanCuentasSiguiente')}`;
  el('btnRedebanCuentasAnterior')?.addEventListener('click', () => { redebanCuentasPagina -= 1; renderRedebanCuentas(); });
  el('btnRedebanCuentasSiguiente')?.addEventListener('click', () => { redebanCuentasPagina += 1; renderRedebanCuentas(); });
  wrap.querySelectorAll('.redebanCuentaLink').forEach((a) => a.addEventListener('click', (e) => {
    e.preventDefault();
    redebanCuentaSel = a.dataset.cuenta;
    renderRedebanOperaciones();
  }));
}

function renderRedebanOperaciones() {
  const wrap = el('redebanOperacionesWrap');
  const d = ultimoCierreRedeban;
  if (!wrap || !d) return;
  const c = (d.cuentas || []).find((x) => x.cuenta === redebanCuentaSel);
  if (!c) { wrap.innerHTML = ''; return; }
  const ops = (c.operaciones || []).map((o) => `<tr>
      <td class="num">${o.fila}</td><td>${esc(o.codigo_pmd)}</td><td>${esc(o.nombre_operacion || '')}</td><td>${esc(o.tipo)}</td>
      <td class="num">${montoRedeban(o.debito)}</td><td class="num">${montoRedeban(o.credito)}</td><td class="num">${montoRedeban(o.neto)}</td>
      <td><span class="tag ${badgeForRedeban(o.estado)}">${esc(o.estado)}</span></td></tr>`).join('');
  const host = FUENTES_REDEBAN.map((f) => {
    const h = (c.host || {})[f] || {};
    return `<tr><td>${f}${h.obligatoria ? ' *' : ''}</td><td class="num">${h.movimientos ?? '—'}</td><td class="num">${montoRedeban(h.debe)}</td><td class="num">${montoRedeban(h.haber)}</td><td class="num">${montoRedeban(h.neto)}</td><td class="num">${montoRedeban(h.diferencia)}</td><td><span class="tag ${badgeForRedeban(h.estado)}">${esc(h.estado || '—')}</span></td></tr>`;
  }).join('');
  const manuales = (c.filas_captura_manual || []).length
    ? `<p class="filterHint">Filas de captura manual en ESTRUCTURA (no entran en el neto): ${c.filas_captura_manual.join(', ')}.</p>` : '';
  wrap.innerHTML = `<div class="card section">
      <div class="title">Cuenta ${esc(c.cuenta)} · ${tagRedeban(c.estado)} <button type="button" class="btn" id="btnCerrarOperacionesRedeban" style="float:right">Cerrar</button></div>
      <h3>A. Host (fuentes separadas)</h3>
      <div class="tableScroll"><table class="reconTable"><thead><tr><th>Fuente</th><th>Movimientos</th><th>Debe</th><th>Haber</th><th>Neto</th><th>Diferencia</th><th>Estado</th></tr></thead><tbody>${host}</tbody></table></div>
      <h3>B. Operaciones PMD asignadas (${(c.operaciones || []).length})</h3>
      <div class="tableScroll"><table class="reconTable"><thead><tr><th>Fila</th><th>Código PMD</th><th>Operación</th><th>Tipo</th><th>Débito (N)</th><th>Crédito (O)</th><th>Neto (P)</th><th>Estado</th></tr></thead>
      <tbody>${ops || '<tr><td colspan="8" class="muted">Sin movimiento PMD para esta cuenta en la jornada.</td></tr>'}</tbody></table></div>
      ${manuales}
    </div>`;
  el('btnCerrarOperacionesRedeban')?.addEventListener('click', () => { redebanCuentaSel = null; renderRedebanOperaciones(); });
  wrap.scrollIntoView({ behavior: 'smooth', block: 'start' });
}

function renderRedebanValidador() {
  const wrap = el('redebanValidadorWrap');
  const d = ultimoCierreRedeban;
  if (!wrap || !d) return;
  const pg = paginarRedeban(d.validador || [], redebanValidadorPagina);
  redebanValidadorPagina = pg.p;
  const filas = pg.items.map((v) => `<tr>
      <td>${esc(v.nivel_1)}</td><td class="num">${v.filas_estructura}</td>
      <td class="num">${montoRedeban(v.neto_estructura)}</td><td class="num">${montoRedeban(v.total_pmd)}</td>
      <td class="num">${montoRedeban(v.control)}</td><td>${tagRedeban(v.estado)}</td></tr>`).join('');
  wrap.innerHTML = `
    <div class="tableScroll"><table class="reconTable"><thead><tr>
      <th>Nivel 1</th><th>Filas ESTRUCTURA</th><th>Neto ESTRUCTURA</th><th>Total PMD</th><th>Control</th><th>Estado</th>
    </tr></thead><tbody>${filas || '<tr><td colspan="6" class="muted">Sin niveles.</td></tr>'}</tbody></table></div>
    ${pagerRedeban(pg, 'Niveles', 'btnRedebanValidadorAnterior', 'btnRedebanValidadorSiguiente')}`;
  el('btnRedebanValidadorAnterior')?.addEventListener('click', () => { redebanValidadorPagina -= 1; renderRedebanValidador(); });
  el('btnRedebanValidadorSiguiente')?.addEventListener('click', () => { redebanValidadorPagina += 1; renderRedebanValidador(); });
}

// ---- Conciliación VISA Internacional: liquidación de la Plantilla Maestra (ver conciliacion-visa) ----
// Fila 5 y filas 161-181 de la Plantilla: la TRM, el valor del pdf, el total del
// correo, etc. se digitan a mano (aquí se capturan y quedan versionados); el resto
// son las mismas fórmulas. El asiento resultante se compara contra Host por cuenta
// y fuente, sin sumar fuentes.
let ultimaConciliacionVisa = null;

const ESTADO_VISA_LABEL = {
  LIQUIDACION_CALCULADA: 'Liquidación calculada',
  CAPTURA_PENDIENTE: 'Captura pendiente',
  COINCIDE: 'Coincide',
  CON_DIFERENCIA: 'Con diferencia',
  SIN_LINEA_ISS: 'Sin línea en el PDF',
  INSUMO_FALTANTE: 'Insumo faltante',
  DATO_INCOMPLETO: 'Dato incompleto',
  CUADRA: 'Cuadra',
  SIN_CAPTURA_CARTA: 'Falta capturar carta (L162)',
  FALTA_TRM: 'Falta TRM',
  CAPTURADO: 'Capturado',
  DEL_ISS: 'Tomado del International SS',
  SIN_CAPTURA: 'Sin captura (vale 0)',
  CALCULADO: 'Calculado',
  ...ESTADO_REDEBAN_LABEL,
};

function tagVisa(estado) {
  const e = String(estado || '');
  const tipo = /^(CONCILIADO|CUADRA|COINCIDE|CALCULADO|CAPTURADO|DEL_ISS|LIQUIDACION_CALCULADA)$/.test(e) ? 'ok'
    : /^(SIN_CONSULTA_HOST|SIN_MOVIMIENTO|SIN_CAPTURA$)/.test(e) ? 'info' : 'warn';
  return `<span class="tag ${tipo}" title="${esc(e)}">${esc(ESTADO_VISA_LABEL[e] || e || '—')}</span>`;
}

function numVisa(v, decimales = 2) {
  if (v === null || v === undefined || v === '') return '—';
  const n = Number(v);
  if (Number.isNaN(n)) return '—';
  return n.toLocaleString('es-CO', { minimumFractionDigits: decimales, maximumFractionDigits: decimales });
}

// Referencias de los insumos para ayudar a digitar cada celda; nunca se copian solas.
// Guía por campo: de dónde sale el valor, cómo va el signo y un ejemplo.
// Los signos siguen la convención de la columna M de la plantilla
// (positivo = débito, negativo = crédito); pendientes de confirmar con Operaciones.
const AYUDA_CAPTURA_VISA = {
  M169: { donde: 'TRM que viene en el correo de VISA del día.', ejemplo: '4012.3456', signo: 'siempre positiva, hasta 4 decimales' },
  L170: { donde: 'Se toma solo del PDF International SS: monto de la FTSRE 9000737875 (Banco Bilbao Vizcaya Argentaria Colombia). Digítalo solo para corregirlo.', ejemplo: '1207465.59', signo: 'positivo si es DB (VISA cobra), negativo si es CR' },
  L169: { donde: 'Total en USD del correo de VISA.', ejemplo: '0.00' },
  L172: { donde: 'Valor TII del archivo GOF, en USD.', ejemplo: '0.00' },
  N179: { donde: 'Controversia (dispute) en USD del correo; cuenta 196095001815.', ejemplo: '223.56' },
  N180: { donde: 'Segunda controversia (dispute) en USD, si la hay; cuenta 196095001815.', ejemplo: '15.52' },
  M177: { donde: 'Valor en pesos de la cuenta 196095001829.', ejemplo: '-1458000000', signo: 'negativo si en la plantilla va a crédito' },
  L162: { donde: 'Valor en pesos de la carta (canje internacional).', ejemplo: '0.00' },
};

function referenciaCapturaVisa(campo, d) {
  if (campo === 'L170') {
    const iss = (d.iss || []).map((f) => `${esc(f.ftsre)} ${esc(f.nombre || '')}: ${numVisa(f.monto_neto)} ${esc(f.naturaleza || '')}`);
    const vss = ((d.vss || {}).liquidaciones || []).map((l) => `VSS-115 ${esc(l.entidad || '')}: ${numVisa(l.neto)}`);
    return [...iss, ...vss].join('<br>') || '—';
  }
  if (campo === 'N179' || campo === 'N180') {
    const disputas = ((d.vss || {}).vss120 || []).filter((x) => /^DISPUTE/.test(x.concepto || ''));
    return disputas.map((x) => `${esc(x.concepto)} (${esc(x.moneda_clearing || '')}): ${numVisa(x.clearing)}`).join('<br>') || '—';
  }
  return '';
}

async function cargarConciliacionVisa() {
  const cont = el('conciliacionVisaContent');
  if (!cont) return;
  ultimaConciliacionVisa = null;
  if (!idJornadaConciliacion) {
    cont.innerHTML = '<div class="emptyDetail">Selecciona una fecha contable para ver la conciliación VISA Internacional de esta jornada.</div>';
    return;
  }
  cont.innerHTML = '<div class="emptyDetail">Cargando conciliación VISA Internacional…</div>';
  let r;
  try {
    r = await apiFetch(`${API}/jornadas/${idJornadaConciliacion}/conciliacion-visa`);
  } catch (e) {
    cont.innerHTML = `<div class="emptyDetail">No se pudo cargar la conciliación VISA Internacional: ${esc(e.message || e)}</div>`;
    return;
  }
  if (!r.ok) {
    cont.innerHTML = `<div class="emptyDetail">No se pudo cargar la conciliación VISA Internacional (HTTP ${r.status}).</div>`;
    return;
  }
  ultimaConciliacionVisa = await r.json();
  renderConciliacionVisa();
}

function renderConciliacionVisa(mensaje = '') {
  const cont = el('conciliacionVisaContent');
  const d = ultimaConciliacionVisa;
  if (!cont || !d) return;
  const liq = d.liquidacion || {};
  const celdas = liq.celdas || {};
  const res = d.resumen || {};
  const valor = (c) => (celdas[c] || {}).valor;

  const controles = (d.controles || []).map((c) => `<tr>
      <td>${esc(c.entidad || '—')}</td><td class="num">${numVisa(c.vss)}</td><td class="num">${numVisa(c.iss)}</td>
      <td class="num">${numVisa(c.diferencia)}</td><td>${tagVisa(c.estado)}</td><td>${esc(c.detalle || '')}</td></tr>`).join('');

  const camposCaptura = d.campos_captura || [];
  const faltantes = camposCaptura.filter((f) => f.requerido && (celdas[f.campo] || {}).valor == null);
  const captura = camposCaptura.map((f) => {
    const c = celdas[f.campo] || {};
    const ayuda = AYUDA_CAPTURA_VISA[f.campo] || {};
    const capturado = c.valor != null;
    const falta = f.requerido && !capturado;
    const vigente = capturado
      ? `${numVisa(c.valor, f.decimales)}<br><small class="muted">v${c.version ?? '?'} · ${esc(c.usuario || '')}</small>`
      : '<span class="muted">—</span>';
    const estado = capturado ? '<span class="tag ok">Capturado</span>'
      : falta ? '<span class="tag bad">Debes llenarlo</span>'
        : '<span class="tag info">Opcional · vale 0</span>';
    const placeholder = capturado ? 'Cambiar valor' : (ayuda.ejemplo ? `ej. ${ayuda.ejemplo}` : 'Escribe el valor');
    const estiloFila = falta ? ' style="background:var(--rb)"' : '';
    const estiloInput = falta ? 'width:9rem;border:2px solid var(--red)' : 'width:9rem';
    return `<tr${estiloFila}>
      <td><b>${esc(f.campo)}</b></td>
      <td>${esc(f.etiqueta)}${f.requerido ? ' <b style="color:var(--red)" title="Obligatorio para calcular">*</b>' : ''}<br><small class="muted">${esc(f.plantilla)}</small></td>
      <td>${estado}</td>
      <td><small>${esc(ayuda.donde || '')}${ayuda.signo ? `<br><b>Signo:</b> ${esc(ayuda.signo)}` : ''}</small></td>
      <td>${esc(f.unidad)}</td>
      <td class="num">${vigente}</td>
      <td><input type="text" inputmode="decimal" class="visaCapturaInput" data-campo="${esc(f.campo)}" aria-label="${esc(f.etiqueta)}${f.requerido ? ' (obligatorio)' : ''}" placeholder="${esc(placeholder)}" style="${estiloInput}"></td>
      <td><small>${referenciaCapturaVisa(f.campo, d)}</small></td></tr>`;
  }).join('');
  const avisoCaptura = faltantes.length
    ? `<div class="alert" style="margin-bottom:10px"><b>Falta llenar ${faltantes.length === 1 ? 'un campo obligatorio' : `${faltantes.length} campos obligatorios`}:</b>
        ${faltantes.map((f) => `${esc(f.campo)} (${esc(f.etiqueta)})`).join(' y ')}.
        <p>Escríbelos en la columna «Nuevo valor» y pulsa «Guardar captura». Sin ellos no se calcula la liquidación ni se compara con Host. Los demás campos son opcionales: si no aplican, déjalos vacíos y valen 0.</p></div>`
    : '<div class="friendlyNote" style="margin-bottom:10px">Los campos obligatorios están completos. Puedes llenar los opcionales que apliquen o cambiar cualquier valor; cada cambio guarda una versión nueva.</div>';

  const formulas = ['L171', 'N169', 'N170', 'N171', 'N172', 'F5', 'L161', 'L163'].map((k) => {
    const c = celdas[k] || {};
    const usd = k === 'L171';
    return `<tr><td><b>${k}</b></td><td>${esc(c.etiqueta || '')}</td><td><code>${esc(c.formula || '')}</code></td>
      <td class="num">${usd ? numVisa(c.valor) + ' USD' : numVisa(c.valor)}</td><td>${tagVisa(c.estado)}</td></tr>`;
  }).join('');

  const asiento = (liq.asiento || []).map((a) => `<tr>
      <td class="num">${a.fila}</td><td><code>${esc(a.celda)}</code></td><td>${esc(a.cuenta || '—')}</td>
      <td>${esc(a.naturaleza_plantilla || '')}</td><td class="num">${numVisa(a.valor)}</td><td>${esc(a.naturaleza || '—')}</td></tr>`).join('');

  const cuentas = (d.cuentas || []).map((c) => `<tr>
      <td>${esc(c.cuenta)}</td><td class="num">${numVisa(c.esperado)}</td>
      ${FUENTES_REDEBAN.map((f) => {
        const h = (c.host || {})[f] || {};
        const marca = h.obligatoria ? ' <b title="Fuente que se consulta para esta cuenta">*</b>' : '';
        return `<td class="num" title="${esc(h.estado || '')}">${numVisa(h.neto)}${marca}</td><td class="num">${numVisa(h.diferencia)}</td>`;
      }).join('')}
      <td>${tagVisa(c.estado)}</td></tr>`).join('');

  const vss120 = ((d.vss || {}).vss120 || []).map((x) => `<tr><td>${esc(x.seccion || '')}</td><td>${esc(x.concepto || '')}</td>
      <td>${esc(x.moneda_clearing || '')}</td><td class="num">${x.lineas}</td><td class="num">${numVisa(x.clearing)}</td>
      <td class="num">${numVisa(x.credito)}</td><td class="num">${numVisa(x.debito)}</td></tr>`).join('');

  const avisos = (d.advertencias || []).map((a) => `<p class="filterHint">⚠ ${esc(a)}</p>`).join('');
  const pendientes = (d.pendientes || []).map((p) => `<li>${esc(p)}</li>`).join('');
  const validacion = liq.validacion_canje_internacional || {};

  cont.innerHTML = `
    <div class="explain">Liquidación VISA Internacional de la Plantilla Maestra (fila 5 y filas 161-181). Las celdas que la plantilla digita a mano se capturan abajo y quedan versionadas; el resto son las mismas fórmulas. El asiento se compara contra Host por cuenta, HA22, HA26 y HA32 por separado (positivo = débito). <b>*</b> marca la fuente que se consulta para esa cuenta.</div>
    <div class="flow summaryFlow">
      <div class="fc"><small>ESTADO</small><b>${tagVisa(d.estado)}</b></div>
      <div class="fc"><small>TRM (M169)</small><b>${numVisa(valor('M169'), 4)}</b></div>
      <div class="fc"><small>COMPENSACIÓN VISA (F5)</small><b>${numVisa(valor('F5'))}</b></div>
      <div class="fc"><small>DIF. EN CAMBIO (M181)</small><b>${numVisa(valor('M181'))}</b></div>
      <div class="fc"><small>CUENTAS CONCILIADAS</small><b>${res.CONCILIADO ?? 0} de ${res.cuentas ?? 0}</b></div>
    </div>
    ${avisos ? `<div class="card section"><div class="title">Avisos</div>${avisos}</div>` : ''}
    <div class="card section">
      <div class="title">Control VSS vs International SS</div>
      <div class="tableScroll"><table class="reconTable"><thead><tr><th>Entidad (FTSRE)</th><th>Neto VSS-115 (USD)</th><th>PDF International SS (USD)</th><th>Diferencia</th><th>Estado</th><th>Detalle</th></tr></thead>
      <tbody>${controles}</tbody></table></div>
    </div>
    <div class="card section">
      <div class="title">Captura manual · valores que debes digitar <span class="muted">(${camposCaptura.filter((f) => (celdas[f.campo] || {}).valor != null).length} de ${camposCaptura.length} con valor)</span></div>
      ${avisoCaptura}
      <div class="tableScroll"><table class="reconTable"><thead><tr><th>Celda</th><th>Concepto</th><th>Estado</th><th>De dónde sale</th><th>Unidad</th><th>Vigente</th><th>Nuevo valor</th><th>Referencia de los insumos</th></tr></thead>
      <tbody>${captura}</tbody></table></div>
      <p class="filterHint"><b style="color:var(--red)">*</b> Obligatorio. Puedes usar coma o punto decimal (ej. 4012,3456 o 4012.3456) y signo menos para valores negativos (ej. -500000). La referencia de los insumos es solo para comparar: no se copia sola.</p>
      <div class="actionbar">
        <input type="text" id="visaObservacion" maxlength="500" placeholder="Observación (opcional)" aria-label="Observación de la captura" style="flex:1;min-width:12rem">
        <button type="button" class="btn primary" id="btnGuardarCapturaVisa">Guardar captura</button>
      </div>
      <div id="visaCapturaMensaje" role="status" aria-live="polite" class="muted">${mensaje}</div>
    </div>
    <div class="card section">
      <div class="title">Liquidación · ${tagVisa(validacion.estado)} <span class="muted">validación canje internacional L163 = ${numVisa(validacion.valor)}</span></div>
      <div class="tableScroll"><table class="reconTable"><thead><tr><th>Celda</th><th>Concepto</th><th>Fórmula</th><th>Valor (COP)</th><th>Estado</th></tr></thead>
      <tbody>${formulas}</tbody></table></div>
    </div>
    <div class="card section">
      <div class="title">Asiento propuesto (columna M)</div>
      <div class="tableScroll"><table class="reconTable"><thead><tr><th>Fila</th><th>Celda</th><th>Cuenta</th><th>Plantilla</th><th>Valor (COP)</th><th>Naturaleza</th></tr></thead>
      <tbody>${asiento}</tbody></table></div>
    </div>
    <div class="card section">
      <div class="title">Asiento vs Host por cuenta</div>
      <div class="tableScroll"><table class="reconTable"><thead><tr><th>Cuenta</th><th>Esperado</th><th>HA22 Neto</th><th>HA22 Dif.</th><th>HA26 Neto</th><th>HA26 Dif.</th><th>HA32 Neto</th><th>HA32 Dif.</th><th>Estado</th></tr></thead>
      <tbody>${cuentas}</tbody></table></div>
    </div>
    <details class="card section">
      <summary style="cursor:pointer"><b>VSS-120 por concepto</b> <span class="muted">(referencia)</span></summary>
      <div class="tableScroll"><table class="reconTable"><thead><tr><th>Sección</th><th>Concepto</th><th>Moneda clearing</th><th>Líneas</th><th>Clearing</th><th>Crédito</th><th>Débito</th></tr></thead>
      <tbody>${vss120 || '<tr><td colspan="7" class="muted">Sin VSS-120 procesado.</td></tr>'}</tbody></table></div>
    </details>
    ${pendientes ? `<div class="card section"><div class="title">Pendiente</div><ul>${pendientes}</ul></div>` : ''}`;

  el('btnGuardarCapturaVisa')?.addEventListener('click', () => { void guardarCapturaVisa(); });
}

async function guardarCapturaVisa() {
  const valores = {};
  document.querySelectorAll('.visaCapturaInput').forEach((i) => {
    const v = i.value.trim();
    if (v !== '') valores[i.dataset.campo] = v;
  });
  const msg = el('visaCapturaMensaje');
  if (!Object.keys(valores).length) {
    if (msg) msg.textContent = 'No hay valores nuevos para guardar.';
    return;
  }
  const boton = el('btnGuardarCapturaVisa');
  if (boton) boton.disabled = true;
  if (msg) msg.textContent = 'Guardando…';
  const observacion = (el('visaObservacion')?.value || '').trim() || null;
  let r;
  try {
    r = await apiFetch(`${API}/jornadas/${idJornadaConciliacion}/conciliacion-visa/capturas`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ valores, observacion }),
    });
  } catch (e) {
    if (msg) msg.textContent = `No se pudo guardar: ${e.message || e}`;
    if (boton) boton.disabled = false;
    return;
  }
  if (!r.ok) {
    let detalle = `HTTP ${r.status}`;
    try { const j = await r.json(); detalle = typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail); } catch { /* sin cuerpo */ }
    if (msg) msg.textContent = `No se pudo guardar: ${errorCapturaVisa(detalle)}`;
    if (boton) boton.disabled = false;
    return;
  }
  ultimaConciliacionVisa = await r.json();
  renderConciliacionVisa(`Captura guardada (${Object.keys(valores).join(', ')}).`);
  renderReporteUnificado();
}

// Si el navegador restaura la página desde bfcache (ej. botón "atrás" tras
// cerrar sesión), el DOM vuelve tal cual quedó en memoria - ya autenticado -
// sin volver a correr bootstrapAuth() ni pedir nada al backend. Forzamos un
// reload real para que se vuelva a verificar la sesión desde cero.
window.addEventListener('pageshow', (event) => {
  if (event.persisted) window.location.reload();
});

void bootstrapAuth();
