// Display only. All checking and saving happens in app.py.
let LABS = [];   // loaded from the database

// Sends a request to Python. Goes to the login page if the session has ended.
async function api(url, body) {
  const res = await fetch(url, body && {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  if (res.status === 401) location.href = 'login.html';
  return { status: res.status, data: await res.json() };
}

// "Log out" links must end the session on the server.
document.querySelectorAll('.site-nav a[href="login.html"]').forEach(link => {
  link.addEventListener('click', e => {
    e.preventDefault();
    const form = document.createElement('form');
    form.method = 'post';
    form.action = '/logout';
    document.body.append(form);
    form.submit();
  });
});
const $ = id => document.getElementById(id);
const query = new URLSearchParams(location.search);
const page = document.body.dataset.page;
let lab;

// ---------- formatting ----------
const fmtDate = iso => iso.split('-').reverse().join('/');   // D/M/Y

function t12(t) {
  let [h, m] = t.split(':').map(Number);
  const suffix = h >= 12 ? 'PM' : 'AM';
  h = h % 12 || 12;
  return h + ':' + String(m).padStart(2, '0') + ' ' + suffix;
}

function timeRange(start, end) {
  const a = t12(start), b = t12(end);
  return a.slice(-2) === b.slice(-2) ? a.slice(0, -3) + ' – ' + b : a + ' – ' + b;
}

const todayIso = () => new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10);

function fillLab() {
  $('lab-name').textContent = lab.name;
  $('lab-room').textContent = lab.room;
  $('lab-cap').textContent = lab.cap;
  if ($('students')) $('students').max = lab.cap;
}

async function start() {
if (!['labs', 'availability', 'result', 'reservations'].includes(page)) return;
LABS = (await api('/api/labs')).data;
lab = LABS.find(l => l.id === Number(query.get('lab')));

// ---------- Page 1: laboratories and scheduling options ----------
if (page === 'labs') {
  $('rows').innerHTML = LABS.map(l => `<tr><td data-label="Laboratory">${l.name.toUpperCase()}</td>` +
    `<td data-label="Room">${l.room}</td><td data-label="Capacity">${l.cap}</td>` +
    `<td data-label="Status">${l.reserved ? 'Reserved' : 'Available'}</td>` +
    `<td data-label="Action"><a href="availability.html?lab=${l.id}">View</a></td></tr>`).join('');

  $('from').min = $('to').min = todayIso();

  const add = (parent, tag, text) => {
    const el = document.createElement(tag);
    el.textContent = text;
    parent.append(el);
    return el;
  };

  $('options-form').addEventListener('submit', async e => {
    e.preventDefault();
    const { data } = await api('/api/options?' + new URLSearchParams(new FormData(e.target)));
    $('options-error').textContent = data.error || '';
    $('options-output').hidden = !data.results;
    $('options-result').replaceChildren();
    $('options-explanation').replaceChildren();
    (data.results || []).forEach(result => {
      add($('options-result'), 'h3', result.title);
      if (result.examples.length) {
        const list = add($('options-result'), 'ul', '');
        result.examples.forEach(item => add(list, 'li', item));
      }
      add($('options-explanation'), 'h3', result.title);
      result.work.forEach(line => add($('options-explanation'), 'p', line));
    });
  });
}

// ---------- Page 2: availability checker ----------
if (page === 'availability') {
  if (!lab) {
    location.replace('labs.html');
  } else {
    fillLab();
    $('date').min = todayIso();
    $('popup-title').textContent = lab.name + ' is unavailable';

    $('check-form').addEventListener('submit', async e => {
      e.preventDefault();
      const v = { date: $('date').value, start: $('start').value, end: $('end').value, students: Number($('students').value) };
      const { data } = await api('/api/availability?' + new URLSearchParams({ lab: lab.id, ...v }));
      $('error').textContent = data.error || '';
      if (data.error) return;

      if (data.free) {
        location.href = 'result.html?' + new URLSearchParams({ lab: lab.id, ...v });
      } else {
        $('popup-msg').textContent = lab.name + ' is already reserved on ' + fmtDate(v.date) + ', ' + timeRange(v.start, v.end) +
                                     '. Choose another time or pick a different laboratory.';
        location.hash = 'unavailable';   // opens the popup panel
      }
    });
  }
}

// ---------- Page 3: result (available) ----------
if (page === 'result') {
  const v = { date: query.get('date') || '', start: query.get('start') || '', end: query.get('end') || '', students: Number(query.get('students')) };
  if (!lab || !v.date || !v.start || !v.end || !v.students) {
    location.replace('labs.html');
  } else {
    fillLab();
    $('result-title').textContent = lab.name + ' is available!';
    $('r-date').value = fmtDate(v.date);
    $('r-start').value = t12(v.start);
    $('r-end').value = t12(v.end);
    $('r-students').value = v.students + ' students';

    $('reserve').addEventListener('click', async e => {
      e.preventDefault();
      const { status, data } = await api('/api/reservations', { lab: lab.id, ...v });
      if (status === 201) location.href = 'reservations.html';
      else if (status === 409) location.href = 'availability.html?lab=' + lab.id + '#unavailable';
      else alert(data.error);
    });
  }
}

// ---------- Page 4: my reservations ----------
if (page === 'reservations') {
  const draw = async () => {
    const { data: rows } = await api('/api/reservations');
    $('rows').innerHTML = rows.length
      ? rows.map(r => `<tr><td>${LABS.find(l => l.id === r.lab).name.toUpperCase()}</td><td>${fmtDate(r.date)}</td>` +
          `<td>${timeRange(r.start, r.end)}</td><td>${r.status}</td><td><a href="#" data-id="${r.id}">Cancel</a></td></tr>`).join('')
      : '<tr><td colspan="5" class="empty">No reservations yet. Reserve a laboratory from the Laboratories page.</td></tr>';
  };

  $('rows').addEventListener('click', async e => {
    const link = e.target.closest('a[data-id]');
    if (!link) return;
    e.preventDefault();
    if (!confirm('Cancel this reservation?')) return;
    await api('/api/reservations/' + link.dataset.id + '/cancel', {});
    draw();
  });
  draw();
}
}

start();
