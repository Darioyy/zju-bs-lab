import { requestView } from './summary.js';

// 筛选、页码写进 URL。详情返回、刷新和复制链接都能复原同一页。
export function pageLink(params, page) {
  const next = new URLSearchParams(params);
  next.delete('preview');
  if (page === 1) next.delete('page');
  else next.set('page', page);
  return location.pathname + (next.size ? '?' + next : '');
}

export function pager(params, total) {
  const page = Number(params.get('page') || 1);
  const pages = Math.max(1, Math.ceil(total / Number(params.get('size') || 10)));
  const link = (n, label) => el('a', { href: pageLink(params, n), class: 'button' }, label);
  document.getElementById('pager').replaceChildren(el('div', { class: 'page-links' },
    el('span', {}, '共 ' + total + ' 条'),
    page > pages && link(pages, '返回末页'),
    page <= pages && pages > 1 && [
      page > 1 && link(page - 1, '上一页'),
      el('span', {}, page + ' / ' + pages),
      page < pages && link(page + 1, '下一页'),
    ],
  ));
}

function select(name, label, options) {
  return el('label', {}, label,
    el('select', { name, id: name + '-filter' }, el('option', { value: '' }, '全部' + label),
      Object.entries(options).map(([value, text]) => el('option', { value }, text))));
}

export function filters(params, datesOnly = false) {
  const form = document.getElementById('filters');
  const clear = new URLSearchParams();
  if (params.get('tab') === 'done') clear.set('tab', 'done');
  form.append(
    ...(datesOnly ? [] : [
      select('type', '类型', TEXT.type),
      select('status', '状态', TEXT.status),
      el('label', { class: 'keyword' }, '关键词',
        el('input', { name: 'q', type: 'search', maxlength: 100, placeholder: '标题、申请人或编号' })),
    ]),
    el('label', {}, '提交日期从', el('input', { type: 'date', name: 'start' })),
    el('label', {}, '至', el('input', { type: 'date', name: 'end' })),
    el('button', { class: 'primary' }, '查询'),
    el('a', { href: pageLink(clear, 1) }, '重置'),
  );
  const note = location.pathname.endsWith('/todo.html') ? '' : '草稿按创建日。';
  const hint = el('p', { class: 'query-note' }, '日期范围含起止日。' + note);
  if (datesOnly) form.after(hint);
  else {
    const more = ['type', 'status', 'start', 'end'].some(key => params.has(key));
    const keyword = form.querySelector('.keyword');
    const input = form.elements.q;
    input.setAttribute('aria-label', '搜索标题、申请人或编号');
    const search = el('button', { 'aria-label': '搜索', class: 'link' }, navIcon('search'));
    keyword.replaceWith(el('div', { class: 'search' }, search, input, el('kbd', {}, '/')));
    const reset = form.querySelector('a');
    reset.textContent = '重置筛选';
    const extra = el('dialog', { id: 'advanced', 'aria-label': '筛选申请' },
      el('div', { class: 'toolbar' }, el('h2', {}, '筛选申请'),
        el('button', { type: 'button', class: 'link', onclick: () => extra.close() }, '关闭')),
      el('div', { class: 'criteria' }, Array.from(form.querySelectorAll('label'))), hint,
      el('div', { class: 'buttons' }, reset, form.querySelector('button.primary')));
    extra.querySelector('button.primary').textContent = '应用筛选';
    form.append(extra);
    const filter = el('button', { type: 'button', class: 'link filter', 'aria-haspopup': 'dialog',
      onclick: () => extra.showModal() }, navIcon('filter'), more ? '已筛选' : '筛选');
    document.querySelector('.master > .toolbar').append(filter);
    extra.addEventListener('close', () => {
      form.elements.end.setCustomValidity('');
      for (const f of extra.querySelectorAll('[name]')) f.value = params.get(f.name) || '';
    });
    document.addEventListener('keydown', event => {
      if (event.ctrlKey || event.metaKey || event.altKey || event.isComposing ||
          document.querySelector('dialog[open], :popover-open') || event.target.matches('input,textarea,select')) return;
      if (event.key === '/') { event.preventDefault(); input.focus(); }
      const row = event.target.closest('#requests > a');
      if (row && ['ArrowDown', 'ArrowUp'].includes(event.key)) {
        event.preventDefault();
        (event.key === 'ArrowDown' ? row.nextElementSibling : row.previousElementSibling)?.focus();
      }
    }, { signal: pageRequests.signal });
  }
  for (const field of form.elements) {
    if (field.name) field.value = params.get(field.name) || '';
  }
  form.addEventListener('input', () => form.elements.end.setCustomValidity(''));
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    const next = new URLSearchParams(clear);
    for (const [name, value] of new FormData(form)) {
      if (value.trim()) next.set(name, value.trim());
    }
    if (next.has('start') && next.has('end') && next.get('start') > next.get('end')) {
      form.elements.end.setCustomValidity('结束日期不能早于开始日期');
      form.elements.end.reportValidity();
      form.elements.end.focus();
      return;
    }
    form.querySelector('dialog')?.close();
    navigateTo(pageLink(next, 1));
  });
}

export function queryError(err) {
  if (err.status === 422) showMessage('请检查筛选条件或页码，也可以重置查询。');
  else showError(err);
}

export async function requestList(params, scope, emptyText) {
  const signal = pageRequests.signal;
  const narrow = matchMedia('(max-width: 860px)');
  const loading = document.getElementById('loading');
  const list = document.getElementById('requests');
  const preview = document.getElementById('preview');
  const empty = document.getElementById('empty');
  const count = el('small', { class: 'result-count' });
  document.querySelector('.master h1').append(count);
  filters(params);
  const input = document.getElementById('filters').elements.q;
  const path = scope === 'mine' ? '/requests' : '/requests/' + scope;
  let viewer;
  let selected;
  let generation = 0;
  let selection = 0;

  async function inspect(r) {
    const turn = ++selection;
    selected = r;
    for (const a of list.children) a.setAttribute('aria-current', String(Number(a.dataset.id) === r.id));
    if (narrow.matches) return;
    preview.replaceChildren(el('p', { role: 'status' }, '加载中…'));
    preview.scrollTop = 0;
    try {
      const d = await api('GET', '/requests/' + r.id);
      if (turn === selection && !signal.aborted) preview.replaceChildren(requestView(d, viewer.id, true));
    } catch (err) {
      if (turn === selection && !signal.aborted) preview.replaceChildren(err.message, '　',
        el('a', { href: 'detail.html?id=' + r.id }, '打开详情'));
    }
  }

  function row(r) {
    const time = scope === 'done' ? r.my_decided_at : scope === 'todo' ? r.submitted_at : r.updated_at;
    const who = scope === 'mine' ? '' : r.applicant_name + ' · ' + r.department_name;
    const decision = scope === 'done' ? '　我已' + TEXT.decision[r.my_decision] : '';
    return el('a', { href: 'detail.html?id=' + r.id, 'data-id': r.id, title: '#' + r.id + '　' + r.title,
      onclick: event => {
        if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
        const url = new URL(location.href);
        url.searchParams.set('preview', r.id);
        const state = { scroll: list.scrollTop };
        if (narrow.matches) {
          history.replaceState(state, '', url);
          return;
        }
        event.preventDefault();
        if (url.href !== location.href) {
          history.replaceState(state, '', location.href);
          history.pushState(state, '', url);
        }
        inspect(r);
      } },
      el('strong', { class: 'subject' }, r.title),
      el('time', { datetime: time, title: formatTime(time) }, formatTime(time).slice(5, 10)),
      el('span', { class: 'meta' }, TEXT.type[r.type], ' · ', statusBadge(r.status), decision),
      who && el('small', { class: 'owner' }, who));
  }

  async function load() {
    const turn = ++generation;
    const query = new URLSearchParams(params);
    query.delete('tab');
    query.delete('preview');
    loading.hidden = false;
    try {
      const { rows, total } = await api('GET', path + '?' + query, undefined, true);
      if (turn !== generation || signal.aborted) return;
      count.textContent = total;
      list.replaceChildren(...rows.map(row));
      loading.hidden = true;
      empty.hidden = !!rows.length;
      pager(params, total);
      const message = total ? '当前页没有记录' : query.size ? '没有符合条件的申请' : emptyText;
      if (scope === 'mine') {
        document.getElementById('empty-text').textContent = message;
        document.getElementById('empty-new').hidden = query.size > 0 || viewer.department_id === null;
      } else empty.textContent = message;
      selected = rows.find(r => r.id === Number(params.get('preview'))) || rows[0];
      if (!selected) {
        ++selection;
        preview.replaceChildren();
        return;
      }
      inspect(selected);
      list.scrollTop = history.state?.scroll || 0;
      if (params.has('preview')) list.querySelector('[aria-current=true]')?.scrollIntoView({ block: 'nearest' });
    } catch (err) {
      if (turn === generation && !signal.aborted) queryError(err);
    } finally {
      if (turn === generation) loading.hidden = true;
    }
  }

  try {
    let timer;
    signal.addEventListener('abort', () => clearTimeout(timer), { once: true });
    input.addEventListener('input', event => {
      clearTimeout(timer);
      if (event.isComposing) return;
      // 先记住关键词，快速进入详情再返回也能还原。仅延迟网络请求。
      params.delete('preview');
      params.delete('page');
      if (input.value.trim()) params.set('q', input.value.trim());
      else params.delete('q');
      history.replaceState(null, '', pageLink(params, 1));
      // 获取用户期间输入的关键词会随首次加载提交。
      if (viewer) timer = setTimeout(load, 220);
    }, { signal });
    viewer = await initPage();
    if (signal.aborted) return;
    narrow.addEventListener('change', () => { if (selected) inspect(selected); }, { signal });
    await load();
  } catch (err) {
    loading.hidden = true;
    queryError(err);
  }
}
