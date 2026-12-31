// 每个页面都先引入这个文件：请求后端、生成 DOM、导航栏、提示信息。

const TEXT = {
  type: { leave: '请假', purchase: '采购', travel: '差旅', expense: '报销', custom: '自定义' },
  status: { draft: '草稿', pending: '审批中', approved: '已通过', rejected: '已驳回', withdrawn: '已撤回' },
  kind: { annual: '年假', sick: '病假', personal: '事假' },
  category: { transport: '交通', lodging: '住宿', meal: '餐饮', office: '办公', other: '其他' },
  decision: { approve: '通过', reject: '驳回' },
  role: { staff: '普通员工', finance: '财务', executive: '企业负责人', admin: '管理员' },
};

function roleText(user) {
  return [user.role, ...user.extra_roles].map((r) => TEXT.role[r]).join('、');
}

let pageRequests = new AbortController();

// 窄屏录制只包含页面。确认框留在当前视口，取消、Esc 和切页一律不执行操作。
function confirmAction(message) {
  if (!matchMedia('(max-width: 860px), (pointer: coarse)').matches) return confirm(message);
  const { signal } = pageRequests;
  return new Promise(resolve => {
    const dialog = el('dialog', { class: 'confirmation', 'aria-label': '确认操作' },
      el('p', {}, message),
      el('div', { class: 'buttons' },
        el('button', { type: 'button', autofocus: true, onclick: () => dialog.close() }, '取消'),
        el('button', { type: 'button', class: 'primary', onclick: () => dialog.close('ok') }, '确定')));
    dialog.onclose = () => {
      dialog.remove();
      resolve(!signal.aborted && dialog.returnValue === 'ok');
    };
    document.body.append(dialog);
    dialog.showModal();
  });
}

class ApiError extends Error {
  // detail 是一句话，或者是字段错误的列表（422），见后端 handlers.py
  constructor(status, detail) {
    let message = typeof detail === 'string' ? detail : `请求失败（${status}）`;
    if (Array.isArray(detail)) message = '输入有误，请检查标红的地方';
    super(message);
    this.status = status;
    this.fields = {};
    if (Array.isArray(detail)) {
      for (const e of detail) this.fields[e.loc.slice(1).join('.')] = e.msg;
    }
  }
}

async function api(method, path, body, withTotal = false) {
  const options = { method, headers: {}, signal: pageRequests.signal };
  if (body instanceof File) {
    options.headers['Content-Type'] = 'application/octet-stream';
    options.headers['X-Filename'] = encodeURIComponent(body.name);
    options.body = body;
  } else if (body !== undefined) {
    options.headers['Content-Type'] = 'application/json';
    options.body = JSON.stringify(body);
  }
  let res;
  try {
    res = await fetch('/api' + path, options);
  } catch (e) {
    if (options.signal.aborted) throw options.signal.reason;
    throw new ApiError(0, '连不上服务器');
  }
  const data = res.status === 204 ? null : await res.json().catch(() => null);
  if (options.signal.aborted) throw options.signal.reason;
  if (res.status === 401 && path !== '/login') {
    // 没登录或过期了，去登录，登录完再回到这一页
    location.href = 'login.html?next=' + encodeURIComponent(location.pathname + location.search);
  }
  if (!res.ok) throw new ApiError(res.status, data && data.detail);
  if (withTotal) return { rows: data, total: Number(res.headers.get('X-Total-Count')) };
  return data;
}

// el('a', { href: 'x.html', class: 'active' }, '文字', 子节点...)
// 文字一律作为文本节点插入，不会被当成 HTML 解析，用户填的内容里有 <script> 也只是显示出来
function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value === null || value === undefined || value === false) continue;
    if (key === 'class') node.className = value;
    else if (key.startsWith('on')) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value === true ? '' : value);
  }
  for (const child of children.flat(Infinity)) {
    if (child === null || child === undefined || child === false) continue;
    node.append(child instanceof Node ? child : String(child));
  }
  return node;
}

// 页面顶部的提示条（#message 带 role="status"，读屏软件会念出来）。
// 成功的提示 3 秒后自动消失；出错的一直留着，等下一次操作再清掉
let messageTimer = null;

function showMessage(text, kind = 'error') {
  const box = document.getElementById('message');
  clearTimeout(messageTimer);
  box.textContent = text;
  box.className = kind;
  if (kind === 'ok') messageTimer = setTimeout(hideMessage, 3000);
  window.scrollTo(0, 0);
}

function hideMessage() {
  clearTimeout(messageTimer);
  document.getElementById('message').className = '';
}

// 操作成功后要跳到别的页面时，提示放进 sessionStorage，下一页的 initPage 取出来显示
function flash(text) {
  sessionStorage.setItem('flash', text);
}

function showFlash() {
  const text = sessionStorage.getItem('flash');
  if (!text) return;
  sessionStorage.removeItem('flash');
  showMessage(text, 'ok');
}

function showError(err) {
  if (err.name === 'AbortError' || err.status === 401) return; // 已经在跳登录页了
  showMessage(err.message || String(err));
}

// 表单里每个输入框下面有 <div class="error-text" data-error="字段名">。
// 出错的输入框标红，并加上 aria-invalid 和 aria-describedby，读屏软件念到输入框时会连同原因一起念
function showFieldErrors(form, fields) {
  for (const box of form.querySelectorAll('[data-error]')) box.textContent = '';
  for (const input of form.querySelectorAll('.invalid')) {
    input.classList.remove('invalid');
    input.removeAttribute('aria-invalid');
    input.removeAttribute('aria-describedby');
  }
  for (const [name, msg] of Object.entries(fields)) {
    const box = form.querySelector(`[data-error="${name}"]`);
    if (box) {
      box.textContent = msg;
      if (!box.id) box.id = `${form.id}-${name.replace('.', '-')}-error`;
    }
    const input = form.elements[name];
    if (input && input.classList) {
      input.classList.add('invalid');
      input.setAttribute('aria-invalid', 'true');
      if (box) input.setAttribute('aria-describedby', box.id);
    }
  }
}

function statusBadge(status) {
  return el('span', { class: 'badge ' + status }, TEXT.status[status]);
}

function progressText(r) {
  if (r.status !== 'pending') return '';
  return `第 ${r.current_step}/${r.total_steps} 级`;
}

function formatTime(iso) {
  if (!iso) return '';
  return new Date(iso).toLocaleString('zh-CN', {
    timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false,
  });
}

function formatMoney(amount) {
  return Number(amount).toFixed(2) + ' 元';
}

// 防重复提交用的随机 id。crypto.randomUUID 只在 https 或 localhost 下能用，这里自己拼一个 v4 UUID
function uuid4() {
  const b = crypto.getRandomValues(new Uint8Array(16));
  b[6] = (b[6] & 0x0f) | 0x40;
  b[8] = (b[8] & 0x3f) | 0x80;
  const h = Array.from(b, (x) => x.toString(16).padStart(2, '0')).join('');
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`;
}

// 导航栏「待我审批」后面的数字，为 0 时不显示
function setTodoCount(n) {
  const badge = document.getElementById('todo-count');
  if (!badge) return;
  badge.textContent = n;
  badge.hidden = n === 0;
}

// 只取一个数字。不等它返回，页面照常显示，取不到就不显示数字
function loadTodoCount() {
  api('GET', '/requests/todo/count').then((d) => setTodoCount(d.count)).catch(() => {});
}

function setUnreadCount(n) {
  const mobile = document.getElementById('mobile-count');
  if (mobile) { mobile.textContent = n; mobile.hidden = !n; }
  const badge = document.getElementById('unread-count');
  if (!badge) return;
  badge.textContent = n;
  badge.hidden = n === 0;
}

function loadUnreadCount() {
  api('GET', '/notifications/count').then((d) => setUnreadCount(d.count)).catch(() => {});
}

async function logout() {
  await api('POST', '/logout').catch(() => {});
  accountChannel?.postMessage('logout');
  location.href = 'login.html';
}

// 同源标签页共用登录 cookie。换号后立即丢弃旧界面和未完成的请求。
const accountChannel = 'BroadcastChannel' in window ? new BroadcastChannel('approval-account') : null;
accountChannel?.addEventListener('message', ({ data }) => {
  if (!document.getElementById('nav')) return;
  pageRequests.abort();
  document.body.replaceChildren();
  if (data === 'logout') location.replace('login.html');
  else location.reload();
});

const icons = {
  admin:'M3 7h8m4 0h6M3 17h5m4 0h9M11 4v6M12 14v6',
  done:'M4 12l5 5L20 6',
  index:'M6 3h12a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2ZM8 8h8M8 12h8M8 16h5',
  todo:'M9 5H6a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7a2 2 0 0 0-2-2h-3M9 3h6v4H9zM8 14l3 3 5-6',
  notifications:'M5 10a7 7 0 0 1 14 0v4l2 3H3l2-3zM10 20q2 3 4 0M12 2v1',
  statistics:'M4 20V9h4v11zM10 20V4h4v16zM16 20v-7h4v7z',
  form:'M12 5v14M5 12h14', search:'M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 1 1 15 0ZM16 16l5 5',
  filter:'M3 6h4m4 0h10M3 17h10m4 0h4M11 6a2 2 0 1 1-4 0 2 2 0 1 1 4 0Zm6 11a2 2 0 1 1-4 0 2 2 0 1 1 4 0Z',
  edit:'m4 16 13-13 4 4-13 13-5 1zM14 6l4 4M14 20h7',
  back:'M20 12H4m7-7-7 7 7 7',right:'m9 5 7 7-7 7',down:'m5 9 7 7 7-7',
  close:'M6 6l12 12M6 18 18 6', trash:'M3 6h18M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7M14 10v7',
  交通:'M6 18h12a2 2 0 0 0 2-2V7q0-4-8-4T4 7v9a2 2 0 0 0 2 2ZM4 11h16M12 4v7M8 15h.1m7.9 0h.1M8 18l-3 3m11-3 3 3',
  住宿:'M3 19V5m0 10h18v4M3 12h18v3m-9-3V7h6q3 0 3 3v2M10 9a2 2 0 1 1-4 0 2 2 0 1 1 4 0Z',
  餐饮:'M4 3v6q0 3 3 3t3-3V3M7 3v18m12 0V3q-5 3-5 11h5',
  办公:'M3 7h18v13H3zM9 7V4h6v3M3 12h18m-9-1v3',
  其他:'M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z',
  clip:'m9 13 7-7q3-2 3 2L9 18Q3 22 3 15L14 4q7-5 8 3 0 2-3 5L9 22',
  menu:'M3 5h18M3 12h18M3 19h18'
};

function navIcon(key) {
  const path = icons[key];
  if (!path) return null;
  const ns = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(ns, 'svg');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('width', '18');
  svg.setAttribute('height', '18');
  svg.setAttribute('aria-hidden', 'true');
  const line = document.createElementNS(ns, 'path');
  line.setAttribute('d', path);
  line.setAttribute('fill', 'none');
  line.setAttribute('stroke', 'currentColor');
  line.setAttribute('stroke-width', '1.6');
  line.setAttribute('stroke-linejoin', 'round');
  line.setAttribute('stroke-linecap', 'round');
  svg.append(line);
  return svg;
}

// 侧栏的生命周期跟随工作区，不跟随每一页的请求。
const mobileNav = matchMedia('(max-width: 860px)');
let navIdentity;

function buildNav(nav, user) {
  const link = (key, label, count) => el('a', { href: key + '.html' },
    navIcon(key), el('span', {}, label), count && el('b', { id: count, class: 'count', hidden: true }));
  const panel = el('nav', { id: 'rail', 'aria-label': '工作区' },
    el('div', { class: 'brand' }, el('img', { src: 'icon.svg', alt: '' }), el('span', {}, '审批系统')),
    user.department_id !== null && link('form', '新建申请'),
    link('index', '我的申请'), link('todo', '待我审批', 'todo-count'),
    link('notifications', '通知', 'unread-count'), link('statistics', '统计'),
    user.role === 'admin' && link('admin', '管理'),
    el('div', { class: 'account' },
      el('a', { href: 'password.html', 'aria-label': '个人信息' },
        el('b', {}, Array.from(user.display_name)[0]),
        el('span', {}, user.display_name, el('small', {}, user.department_name || '系统管理'))),
      el('div', {}, el('a', { href: 'password.html' }, '个人信息'),
        el('button', { class: 'link', onclick: logout }, '退出'))));
  const sync = () => {
    if (mobileNav.matches) panel.setAttribute('popover', 'auto');
    else panel.removeAttribute('popover');
  };
  sync();
  mobileNav.onchange = sync;
  nav.replaceChildren(el('button', { popovertarget: 'rail', 'aria-label': '导航' }, navIcon('menu')),
    el('span', {}, '审批系统'), el('a', { href: 'notifications.html', 'aria-label': '通知' },
      navIcon('notifications'), el('b', { id: 'mobile-count', hidden: true })), panel);
}

async function initPage() {
  const signal = pageRequests.signal;
  const user = await api('GET', '/me');
  signal.throwIfAborted();
  const nav = document.getElementById('nav');
  const identity = JSON.stringify([user.id, user.role, user.department_id, user.department_name, user.display_name]);
  if (identity !== navIdentity || !nav.querySelector('#rail')) {
    buildNav(nav, user);
    navIdentity = identity;
  }
  const here = location.pathname.split('/').pop() || 'index.html';
  for (const link of nav.querySelectorAll('#rail > a')) {
    const active = link.getAttribute('href') === here;
    link.classList.toggle('active', active);
    if (active) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  }
  import('./updates.js').then(({ watch }) => {
    if (!signal.aborted) watch(user, signal);
  }).catch(() => {
    if (!signal.aborted) { loadTodoCount(); loadUnreadCount(); }
  });
  showFlash();
  return user;
}
