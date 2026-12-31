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

// 列表的一行。标题是真正的链接：Tab 键能走到，回车打开；用鼠标点这一行的任何地方也能打开。
// cells 里的每一项是单元格的内容，已经是 <td> 的原样放进去。href 为 null 时这一行不能点
function linkRow(href, cells, attrs = {}) {
  const tds = cells.map((c) => (c instanceof HTMLTableCellElement ? c : el('td', {}, c)));
  if (!href) return el('tr', attrs, tds);
  return el('tr', {
    ...attrs,
    class: ((attrs.class || '') + ' link').trim(),
    onclick: (e) => { if (!e.target.closest('a, button')) navigateTo(href); },
  }, tds);
}

// 放标题的单元格：窄屏时别的列不折行，只有标题折行
function titleCell(text, href) {
  return el('td', { class: 'title' }, href ? el('a', { href }, text) : text);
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
  location.href = 'login.html';
}

// 取当前用户并画导航栏，没登录会被 api() 带到登录页
async function initPage() {
  const user = await api('GET', '/me');
  const here = location.pathname.split('/').pop() || 'index.html';
  const link = (href, ...text) => el('a', { href, class: href === here ? 'active' : null, 'aria-current': href === here ? 'page' : null }, text);
  // 导航按最新登录用户生成，避免跨账号复用权限。
  document.getElementById('nav').replaceChildren(...[
    el('span', { class: 'brand' }, '审批系统'),
    link('index.html', '我的申请'),
    link('todo.html', '待我审批', el('span', { id: 'todo-count', class: 'count', hidden: true })),
    user.department_id !== null && link('form.html', '新建申请'),
    link('notifications.html', '通知', el('span', { id: 'unread-count', class: 'count', hidden: true })),
    link('statistics.html', '统计'),
    user.role === 'admin' && link('admin.html', '管理'),
    // 姓名和退出放在一起，窄屏折行时一起换到第二行
    el('span', { class: 'account' },
      el('span', { class: 'who' }, user.display_name),
      link('password.html', '个人信息'),
      el('button', { class: 'link', onclick: logout }, '退出')),
  ].filter(Boolean));
  // 筛选结果和分页长度都不能代替全量待办数。
  loadTodoCount();
  if (here !== 'notifications.html') loadUnreadCount();
  showFlash();
  return user;
}
