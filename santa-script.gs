// ─── Тайный Санта — Google Apps Script ───────────────────────────────────────
// 1. script.google.com → «Новый проект» → удалить всё и вставить этот файл.
// 2. «Начать развёртывание» (Deploy) → «Новое развёртывание» → тип «Веб-приложение».
//      Запуск от имени: «Я»     Доступ: «Все» (Anyone)
// 3. Скопировать URL веб-приложения (…/exec) и прислать Claude.
// Файл содержит хэши паролей — не публиковать его в репозитории.

const SALT  = '19c79e8956ee73967e7b29ea543d3310';
const ADMIN = 'Олег';
const USERS = {
  'Артем': '569c612609521aa189c8522c46d80577c21f7e3c3d97413892b57d16bb849d36',
  'Женя': 'a2a22c61d72b73e810089e226605490de9fe70cdcac1a6ef83c2b9c42f1827b6',
  'Андрей': '2cea760d63c6cbb396389249da307f51deb554edecfff2eb412af75c1e2f8729',
  'Лиза': '2780c09d43d1c03b730ec2ed0222555d2786878b323a826a05377360056423c6',
  'Карина': '59e3e1338869c6637089a6993a8b4847437383dd855aa18ac2c97750f745ea2b',
  'Олег': '37c125edd4edc4b9db1e5c8b8b6810c71193620bb6e94ce009d7939aeb5a3213'
};
const MAX_LEN = 1000;

function doGet() {
  return out({ ok: true, service: 'santa' });
}

function doPost(e) {
  let req;
  try { req = JSON.parse(e.postData.contents); }
  catch (err) { return out({ ok: false, error: 'bad_request' }); }

  const lock = LockService.getScriptLock();
  lock.waitLock(15000);
  try { return out(handle(req)); }
  catch (err) { return out({ ok: false, error: String(err.message || err) }); }
  finally { lock.releaseLock(); }
}

function out(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj))
    .setMimeType(ContentService.MimeType.JSON);
}

function hash(name, pass) {
  const bytes = Utilities.computeDigest(
    Utilities.DigestAlgorithm.SHA_256, SALT + '|' + name + '|' + pass, Utilities.Charset.UTF_8);
  return bytes.map(b => ((b + 256) % 256).toString(16).padStart(2, '0')).join('');
}

const props = () => PropertiesService.getScriptProperties();
const getJSON = (k, def) => { const v = props().getProperty(k); return v ? JSON.parse(v) : def; };
const setJSON = (k, v) => props().setProperty(k, JSON.stringify(v));
const clip = (s, n) => String(s || '').slice(0, n || MAX_LEN).trim();
const names = () => Object.keys(USERS);
// Каждое пожелание — отдельное свойство (лимит 9 КБ на значение).
const wishKey = n => 'w_' + names().indexOf(n);

function handle(r) {
  const me = String(r.name || '');
  if (!USERS[me] || hash(me, String(r.pass || '')) !== USERS[me]) return { ok: false, error: 'auth' };

  if (r.action === 'save') {
    setJSON(wishKey(me), { give: clip(r.give), avoid: clip(r.avoid), at: new Date().toISOString() });
  } else if (r.action === 'budget') {
    if (me !== ADMIN) return { ok: false, error: 'forbidden' };
    props().setProperty('budget', clip(r.budget, 80));
  } else if (r.action === 'draw') {
    if (me !== ADMIN) return { ok: false, error: 'forbidden' };
    if (getJSON('draw', null) && !r.redo) return { ok: false, error: 'already_drawn' };
    // Перемешиваем всех и замыкаем в ОДИН круг: каждый дарит следующему, последний — первому.
    const list = names().slice();
    for (let i = list.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      const t = list[i]; list[i] = list[j]; list[j] = t;
    }
    const draw = {};
    list.forEach((n, i) => { draw[n] = list[(i + 1) % list.length]; });
    setJSON('draw', draw);
    props().setProperty('drawnAt', new Date().toISOString());
  }
  return view(me);
}

function view(me) {
  const all = names();
  const wishes = {};
  all.forEach(n => { wishes[n] = getJSON(wishKey(n), null); });
  const draw = getJSON('draw', null);
  const target = draw ? draw[me] : null;
  return {
    ok: true,
    me: me,
    admin: me === ADMIN,
    names: all,
    filled: all.filter(n => wishes[n] && (wishes[n].give || wishes[n].avoid)),
    mine: wishes[me] || { give: '', avoid: '' },
    budget: props().getProperty('budget') || '',
    drawn: !!draw,
    drawnAt: props().getProperty('drawnAt') || null,
    target: target,
    targetWishes: target ? (wishes[target] || { give: '', avoid: '' }) : null
  };
}
