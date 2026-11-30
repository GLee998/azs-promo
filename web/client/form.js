// Мобильная форма регистрации чека: клиент заполняет её на кассе и сразу получает купон.
// Игрушку он гасит свайпом на глазах у кассира — одна на номер телефона.

const $ = id => document.getElementById(id);
const state = { photo: null, ticket: null };
const t = (key, vars) => I18n.t(key, vars);
const STATION = new URLSearchParams(location.search).get('azs') || '';
const TICKET_KEY = 'karavan_ticket';

function show(el, on = true) { el.classList.toggle('hidden', !on); }

// Поле, к которому относится сообщение об ошибке: для экранного диктора и подсветки рамки.
const ERR_FIELD = { nameErr: 'name', phoneErr: 'phone', photoErr: 'photo', consentErr: 'consent' };

function setError(id, text) {
  $(id).textContent = text || '';
  show($(id), !!text);
  const field = ERR_FIELD[id] && $(ERR_FIELD[id]);
  if (field) field.setAttribute('aria-invalid', text ? 'true' : 'false');
  if (id === 'photoErr') $('uploadBox').classList.toggle('invalid', !!text);
}

// Число поездок приходит из настроек розыгрыша (/api/config), по умолчанию 8.
let prizes = 8;
function ruPlural(n, one, few, many) {
  const m10 = n % 10, m100 = n % 100;
  if (m10 === 1 && m100 !== 11) return one;
  if (m10 >= 2 && m10 <= 4 && (m100 < 12 || m100 > 14)) return few;
  return many;
}
function renderPrizes() {
  document.querySelectorAll('.prizes').forEach(el => { el.textContent = prizes; });
  document.querySelectorAll('.prizes-word').forEach(el => {
    el.textContent = prizes + ' ' + ruPlural(prizes, 'поездка', 'поездки', 'поездок');
  });
}
api('/api/config').then(c => {
  if (Number.isInteger(c.prizes) && c.prizes > 0) { prizes = c.prizes; renderPrizes(); }
  // Сувениры закончились: предупреждаем до регистрации, что участие в розыгрыше продолжается.
  show($('soldOut'), c.souvenirs_left === 0);
}).catch(() => {});

// Номер телефона: normalizePhone и formatPhone из phone.js.
const { normalizePhone, formatPhone } = window.Phone;

const cleanName = v => v.trim().split(/\s+/).join(' ');
const nameOk = v => { const n = cleanName(v); return n.length >= 2 && n.length <= 60; };

function loadImage(file) {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = reject;
    img.src = URL.createObjectURL(file);
  });
}

function drawScaled(img, maxSide) {
  const k = Math.min(1, maxSide / Math.max(img.width, img.height));
  const c = document.createElement('canvas');
  c.width = Math.round(img.width * k);
  c.height = Math.round(img.height * k);
  c.getContext('2d').drawImage(img, 0, 0, c.width, c.height);
  return c;
}

if (STATION) {
  $('stationChip').textContent = t('station', { n: STATION });
  show($('stationChip'));
}

$('photo').addEventListener('change', async e => {
  const file = e.target.files[0];
  if (!file) return;
  setError('photoErr');
  try {
    const img = await loadImage(file);
    // Сжимаем перед отправкой: на мобильном интернете это заметно быстрее.
    const canvas = drawScaled(img, 1800);
    state.photo = await new Promise(r => canvas.toBlob(r, 'image/jpeg', 0.85));
    $('preview').src = URL.createObjectURL(state.photo);
    show($('preview'));
    show($('camIcon'), false);
    show($('uploadHint'), false);
    $('uploadBox').classList.add('has-photo');
    $('uploadText').textContent = t('replacePhoto');
    race('update');
    // Чек готов: следующий шаг — имя и телефон.
    if (!nameOk($('name').value)) {
      $('phoneField').scrollIntoView({ behavior: 'smooth', block: 'center' });
      $('name').focus({ preventScroll: true });
    }
  } catch {
    state.photo = null;
    setError('photoErr', t('fileBad'));
  }
});

$('name').addEventListener('input', () => setError('nameErr'));

$('phone').addEventListener('focus', () => {
  if (!$('phone').value) $('phone').value = '+996 ';
});

$('phone').addEventListener('input', e => {
  // Не мешаем стирать: группируем цифры только при наборе.
  if (!e.inputType || !e.inputType.startsWith('delete')) $('phone').value = formatPhone($('phone').value);
  setError('phoneErr');
  // Галочка: номер набран полностью и в верном формате.
  show($('phoneOk'), !!normalizePhone($('phone').value));
});

$('form').addEventListener('submit', async e => {
  e.preventDefault();
  const phone = normalizePhone($('phone').value);
  const name = nameOk($('name').value) ? cleanName($('name').value) : '';
  const consent = $('consent').checked;
  setError('nameErr', name ? '' : t('nameErr'));
  setError('phoneErr', phone ? '' : t('phoneErr'));
  setError('photoErr', state.photo ? '' : t('photoErr'));
  setError('consentErr', consent ? '' : t('consentErr'));
  setError('submitErr');
  // Ошибки выше кнопки: ведём к первой, иначе кажется, что кнопка не сработала.
  const firstBad = !state.photo ? 'photo' : !name ? 'name' : !phone ? 'phone' : !consent ? 'consent' : null;
  if (firstBad) {
    const box = firstBad === 'photo' ? $('uploadBox') : $(firstBad);
    box.scrollIntoView({ behavior: 'smooth', block: 'center' });
    $(firstBad).focus({ preventScroll: true });
    return;
  }

  $('submit').disabled = true;
  $('submit').textContent = t('checking');
  try {
    const fd = new FormData();
    fd.append('name', name);
    fd.append('phone', phone);
    fd.append('consent', 'true');
    fd.append('station', STATION);
    fd.append('photo', state.photo, 'receipt.jpg');
    const r = await api('/api/registrations', { method: 'POST', form: fd });
    saveTicket(r.token);
    openTicket(r);
  } catch (err) {
    setError('submitErr', I18n.server(err.message));
  } finally {
    $('submit').disabled = false;
    $('submit').textContent = t('submit');
  }
});

// ---------- экран заявки: его клиент показывает кассиру ----------

function saveTicket(token) {
  try { localStorage.setItem(TICKET_KEY, token); } catch {}
}

function loadTicket() {
  try { return localStorage.getItem(TICKET_KEY); } catch { return null; }
}

function forgetTicket() {
  try { localStorage.removeItem(TICKET_KEY); } catch {}
}

function openTicket(r, scroll = true) {
  show($('formCard'), false);
  show($('ticket'));
  race('arrive');
  renderStatus(r, false);
  if (r.toy !== 'due') race('finish', true);
  // К самой заявке, а не к полосе прогресса: иначе липкая полоса закрывает заголовок.
  if (scroll) $('ticket').scrollIntoView({ behavior: 'smooth', block: 'start' });
}

const hhmm = iso => new Date(iso).toLocaleTimeString('ru-RU', { hour: '2-digit', minute: '2-digit' });

function renderStatus(r, celebrate) {
  state.ticket = r;
  const active = r.status === 'issued';
  show($('stIssued'), active);
  show($('stCancelled'), !active);
  if (!active) { stopClock(); $('cancelReason').textContent = I18n.server(r.reason || ''); return; }
  $('ticketName').textContent = r.name || '';
  $('entryNum').textContent = r.entry || '';
  show($('entryNumber'), !!r.entry);
  show($('toyDue'), r.toy === 'due');
  show($('toyGiven'), r.toy === 'given');
  show($('toyOther'), r.toy === 'given_other');
  show($('toySoldOut'), r.toy === 'sold_out');
  if (r.toy === 'given') {
    $('toyGivenMeta').textContent = r.issued_station
      ? t('givenAt', { n: r.issued_station, time: hhmm(r.issued_at) }) : hhmm(r.issued_at);
  }
  if (r.toy === 'due') { startClock(); keepScreenOn(); } else stopClock();
  if (celebrate) race('finish');
}

// Живые часы на экране выдачи: по ним кассир отличает экран от скриншота.
let clockTimer = null;
function tick() { $('liveClock').textContent = new Date().toLocaleTimeString('ru-RU'); }
function startClock() { tick(); if (!clockTimer) clockTimer = setInterval(tick, 1000); }
function stopClock() { clearInterval(clockTimer); clockTimer = null; }

// Экран не гаснет, пока клиент идёт к кассе с телефоном.
let wakeLock = null;
async function keepScreenOn() {
  if (wakeLock) return;
  try { wakeLock = await navigator.wakeLock?.request('screen'); } catch { wakeLock = null; }
}
document.addEventListener('visibilitychange', () => {
  if (document.visibilityState === 'visible' && state.ticket && state.ticket.toy === 'due') { wakeLock = null; keepScreenOn(); }
});

// ---------- свайп «Проведите у кассы» ----------

async function redeem() {
  const token = loadTicket();
  if (!token) return;
  $('swipe').classList.add('busy');
  setError('redeemErr');
  try {
    const r = await api('/api/registrations/redeem/' + encodeURIComponent(token), { method: 'POST' });
    renderStatus(r, true);
  } catch (err) {
    // Игрушку уже выдали (двойной тап, другая заявка номера) или запас кончился: показываем актуальный статус.
    try { renderStatus(await api('/api/registrations/status/' + encodeURIComponent(token)), false); } catch {}
    if (state.ticket && state.ticket.toy === 'due') setError('redeemErr', I18n.server(err.message));
  } finally {
    $('swipe').classList.remove('busy');
    knobTo(0);
  }
}

const knob = $('swipeKnob');
let drag = null;
function maxX() { return $('swipe').clientWidth - knob.offsetWidth - 8; }
function knobTo(x) { knob.style.transform = `translateX(${x}px)`; }
knob.addEventListener('pointerdown', e => {
  drag = { start: e.clientX, x: 0 };
  knob.setPointerCapture(e.pointerId);
});
knob.addEventListener('pointermove', e => {
  if (!drag) return;
  drag.x = Math.max(0, Math.min(maxX(), e.clientX - drag.start));
  knobTo(drag.x);
});
function endDrag() {
  if (!drag) return;
  const done = drag.x >= maxX() * 0.85;
  drag = null;
  if (done) { knobTo(maxX()); redeem(); } else knobTo(0);
}
knob.addEventListener('pointerup', endDrag);
knob.addEventListener('pointercancel', endDrag);
// С клавиатуры и экранного диктора — обычное нажатие (свайпом их пользователи не воспользуются).
knob.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); redeem(); } });

function newReceipt() {
  forgetTicket();
  $('form').reset();
  Object.assign(state, { photo: null, ticket: null });
  stopClock();
  show($('preview'), false);
  show($('phoneOk'), false);
  show($('camIcon'));
  show($('uploadHint'));
  $('uploadBox').classList.remove('has-photo');
  $('uploadText').textContent = t('takePhoto');
  show($('ticket'), false);
  show($('formCard'));
  race('reset');
}

$('again').addEventListener('click', newReceipt);
// Ещё один чек тем же номером: номер оставляем в поле, чтобы не набирать заново.
$('another').addEventListener('click', () => {
  const phone = $('phone').value;
  const name = $('name').value || (state.ticket && state.ticket.name) || '';
  newReceipt();
  if (phone) { $('phone').value = phone; show($('phoneOk'), !!normalizePhone(phone)); }
  if (name) $('name').value = name;
  $('formCard').scrollIntoView({ behavior: 'smooth', block: 'start' });
});

// Клиент обновил страницу или вернулся позже: показываем его заявку снова, в любом статусе.
// После выдачи здесь остаётся номер участника для розыгрыша. Заявку забываем, только если её нет на сервере;
// при сбое сети токен сохраняем, заявка покажется при следующем открытии.
(async () => {
  const token = loadTicket();
  if (!token) return;
  try {
    const r = await api('/api/registrations/status/' + encodeURIComponent(token));
    openTicket(r, r.toy === 'due');
  } catch (err) {
    if (err.status === 404) forgetTicket();
  }
})();

// Смена языка: переводим всё, что form.js подставил сам. Ошибки проверки скрываем,
// они появятся снова на нужном языке при следующей отправке.
function applyLang() {
  if (STATION) $('stationChip').textContent = t('station', { n: STATION });
  $('uploadText').textContent = t(state.photo ? 'replacePhoto' : 'takePhoto');
  if (!$('submit').disabled) $('submit').textContent = t('submit');
  ['nameErr', 'phoneErr', 'photoErr', 'consentErr', 'submitErr', 'redeemErr'].forEach(id => setError(id));
  renderPrizes();
  if (state.ticket) renderStatus(state.ticket, false);
}
document.addEventListener('langchange', applyLang);
applyLang();

// Машинка на дороге-прогрессе (fx.js). Без анимаций форма работает так же.
function race(action, arg) {
  if (typeof Race !== 'undefined') Race[action](arg);
}
