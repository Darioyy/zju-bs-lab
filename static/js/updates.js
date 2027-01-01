// 一个标签页只保留一个轮询。新页面取消旧请求，隐藏时暂停，回来立即校对账号。
let viewer;
let previous;
let banner;

function announce(notices) {
  const n = notices[0];
  const title = n.kind === 'todo' ? '待我审批' : '申请' + TEXT.status[n.kind];
  const href = 'detail.html?id=' + n.request_id;
  banner?.remove();
  banner = el('aside', { class: 'reminder', role: 'status', 'aria-live': 'polite' });
  document.body.append(banner);
  banner.append(el('a', { href, onclick: () => banner.remove() }, el('strong', {}, title), '　', n.title));
  if (notices.length > 1) banner.append(el('a', { href: 'notifications.html' }, '查看全部'));
  banner.append(el('button', { type: 'button', class: 'link', onclick: () => banner.remove() }, '关闭'));
  banner.dataset.id = n.id;
}

export function watch(user, signal) {
  const uid = user.id;
  if (viewer !== uid) {
    banner?.remove();
    previous = null;
    viewer = uid;
  }
  let timer;
  let busy = false;
  async function poll() {
    if (signal.aborted || busy || document.hidden) return;
    clearTimeout(timer);
    busy = true;
    try {
      const data = await api('GET', '/notifications/updates');
      if (signal.aborted) return;
      if (data.user_id !== uid) {
        location.reload();
        return;
      }
      setTodoCount(data.todo);
      setUnreadCount(data.unread);
      const ids = new Set(data.items.map(n => n.id));
      const visible = data.items.filter(n => !n.read_at && (n.kind !== 'todo' || n.active));
      if (banner && !visible.some(n => String(n.id) === banner.dataset.id)) banner.remove();
      if (previous) {
        const fresh = visible.filter(n => !previous.has(n.id));
        if (fresh.length) announce(fresh);
      }
      previous = ids;
      document.dispatchEvent(new CustomEvent('inboxupdate', { detail: data }));
    } catch {
      // 网络恢复后继续。保留已显示的计数，不能打断正在编辑的表单。
    } finally {
      busy = false;
      if (!signal.aborted && !document.hidden) timer = setTimeout(poll, 5000);
    }
  }
  signal.addEventListener('abort', () => clearTimeout(timer), { once: true });
  document.addEventListener('visibilitychange', poll, { signal });
  window.addEventListener('focus', poll, { signal });
  poll();
}
