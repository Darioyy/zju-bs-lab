import { pager, pageLink, queryError } from './query.js';

function notice(n) {
  const href = 'detail.html?id=' + n.request_id;
  const label = n.kind === 'todo'
    ? (n.active ? '待我审批' : '待办已结束') + ' · 第 ' + n.step + ' 级'
    : '申请' + TEXT.status[n.kind];

  async function read(event, open) {
    if (open && (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey)) return;
    event.preventDefault();
    const target = event.currentTarget;
    target.disabled = true;
    try {
      await api('POST', '/notifications/' + n.id + '/read');
      await navigateTo(open ? href : location.href, open ? 'push' : 'refresh');
    } catch (err) {
      target.disabled = false;
      showError(err);
    }
  }

  return el('li', { class: n.read_at ? '' : 'unread' },
    el('div', {},
      el('span', { class: 'notice-kind' }, label),
      el('a', { href, onclick: !n.read_at && ((e) => read(e, true)) }, '#' + n.request_id + ' ' + n.title)),
    el('time', { datetime: n.created_at }, formatTime(n.created_at)),
    n.read_at ? el('span', {}, '已读') :
      el('button', { class: 'link', onclick: (e) => read(e, false) }, '标为已读'));
}

export default async function mount(params) {
  const loading = document.getElementById('loading');
  const unread = params.get('unread') === 'true';
  const view = unread ? 'unread' : 'all';
  for (const b of document.querySelectorAll('[data-view]')) {
    b.setAttribute('aria-pressed', String(view === b.dataset.view));
    b.onclick = () => navigateTo('notifications.html' + (b.dataset.view === 'unread' ? '?unread=true' : ''));
  }
  try {
    await initPage();
    const signal = pageRequests.signal;
    let signature;
    function draw(data) {
      const key = JSON.stringify(data);
      if (key === signature || signal.aborted) return;
      signature = key;
      setUnreadCount(data.unread);
      document.querySelector('[data-view="unread"]').textContent = '未读 ' + data.unread;
      document.getElementById('notices').replaceChildren(...data.items.map(notice));
      const empty = document.getElementById('empty');
      empty.hidden = data.items.length > 0;
      if (!data.items.length && Number(params.get('page')) > 1) {
        empty.replaceChildren(el('a', { href: pageLink(params, 1) }, '本页已空，返回第一页'));
      } else {
        empty.textContent = unread ? '没有未读通知' : '还没有通知';
      }
      pager(params, data.total);
    }
    draw(await api('GET', '/notifications?' + params));
    document.addEventListener('inboxupdate', (event) => {
      const { items, total, unread: count } = event.detail;
      if (!params.size) draw({ items, total, unread: count });
      else if (document.querySelector('[data-view="unread"]').textContent !== '未读 ' + count) {
        api('GET', '/notifications?' + params).then(draw).catch(queryError);
      }
    }, { signal });
  } catch (err) {
    queryError(err);
  } finally {
    loading.hidden = true;
  }
}
