/* Temporary lang mga kosah backend palitanniyo na lang */


const LABS = [1, 2, 3, 4, 5, 6].map(n => ({ id: n, name: 'Comp Lab ' + n, room: 'S-' + (499 + n * 2), cap: 60 }));
const KEY = 'r4_reservations';
// One booking by someone else, so you can test the "unavailable" popup (Comp Lab 1, 20/12/2026, 8:00-10:00 AM).
const SEED = [{ lab: 1, date: '2026-12-20', start: '08:00', end: '10:00', students: 30, mine: false, status: 'Confirmed' }];

function load() {
  try {
    const data = JSON.parse(localStorage.getItem(KEY));
    if (Array.isArray(data)) return data;
  } catch (e) {}
  return SEED.slice();
}

function save(list) {
  try { localStorage.setItem(KEY, JSON.stringify(list)); } catch (e) {}
}

const $ = id => document.getElementById(id);
const query = new URLSearchParams(location.search);
const lab = LABS.find(l => l.id === Number(query.get('lab')));
const page = document.body.dataset.page;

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

// ---------- booking rules ----------
function isFree(labId, date, start, end) {
  return !load().some(r => r.lab === labId && r.date === date && r.status === 'Confirmed' && start < r.end && end > r.start);
}

function isValid(v) {
  return /^\d{4}-\d{2}-\d{2}$/.test(v.date) && /^\d{2}:\d{2}$/.test(v.start) && /^\d{2}:\d{2}$/.test(v.end) &&
         v.end > v.start && v.students >= 1 && v.students <= 60;
}

function fillLab() {
  $('lab-name').textContent = lab.name;
  $('lab-room').textContent = lab.room;
  $('lab-cap').textContent = lab.cap;
}

// ---------- Page 2: availability checker ----------
if (page === 'availability') {
  if (!lab) {
    location.replace('labs.html');
  } else {
    fillLab();
    $('date').min = todayIso();
    $('popup-title').textContent = lab.name + ' is unavailable';
    $('another-time').href = 'availability.html?lab=' + lab.id;

    $('check-form').addEventListener('submit', e => {
      e.preventDefault();
      const v = { date: $('date').value, start: $('start').value, end: $('end').value, students: Number($('students').value) };
      let error = '';
      if (!v.date || !v.start || !v.end || !v.students) error = 'Fill in the date, start time, end time and number of students.';
      else if (v.date < todayIso()) error = 'Pick today or a future date.';
      else if (v.end <= v.start) error = 'End time must be later than start time.';
      else if (v.students < 1 || v.students > 60) error = 'Number of students must be between 1 and 60.';
      $('error').textContent = error;
      if (error) return;

      if (isFree(lab.id, v.date, v.start, v.end)) {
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
  if (!lab || !isValid(v)) {
    location.replace('labs.html');
  } else {
    fillLab();
    $('result-title').textContent = lab.name + ' is available!';
    $('r-date').value = fmtDate(v.date);
    $('r-start').value = t12(v.start);
    $('r-end').value = t12(v.end);
    $('r-students').value = v.students + ' students';

    $('reserve').addEventListener('click', e => {
      e.preventDefault();
      if (!isFree(lab.id, v.date, v.start, v.end)) {   // someone may have booked it in the meantime
        location.href = 'availability.html?lab=' + lab.id + '#unavailable';
        return;
      }
      const list = load();
      list.push({ lab: lab.id, ...v, mine: true, status: 'Confirmed' });
      save(list);
      location.href = 'reservations.html';
    });
  }
}

// ---------- Page 4: my reservations ----------
if (page === 'reservations') {
  const draw = () => {
    const rows = load()
      .map((r, i) => ({ ...r, i }))
      .filter(r => r.mine && r.status === 'Confirmed')
      .sort((a, b) => (a.date + a.start).localeCompare(b.date + b.start));
    $('rows').innerHTML = rows.length
      ? rows.map(r => `<tr><td>${LABS.find(l => l.id === r.lab).name.toUpperCase()}</td><td>${fmtDate(r.date)}</td>` +
          `<td>${timeRange(r.start, r.end)}</td><td>${r.status}</td><td><a href="#" data-i="${r.i}">Cancel</a></td></tr>`).join('')
      : '<tr><td colspan="5" class="empty">No reservations yet. Reserve a laboratory from the Laboratories page.</td></tr>';
  };

  $('rows').addEventListener('click', e => {
    const link = e.target.closest('a[data-i]');
    if (!link) return;
    e.preventDefault();
    if (!confirm('Cancel this reservation?')) return;
    const list = load();
    list[link.dataset.i].status = 'Cancelled';
    save(list);
    draw();
  });
  draw();
}
