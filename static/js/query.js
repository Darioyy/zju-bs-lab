// 筛选、页码写进 URL。详情返回、刷新和复制链接都能复原同一页。
export function pageLink(params, page) {
  const next = new URLSearchParams(params);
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
  form.after(el('p', { class: 'query-note' }, '按北京时间筛选，含起止日。' + note));
  for (const field of form.elements) {
    if (field.name) field.value = params.get(field.name) || '';
  }
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    const next = new URLSearchParams(clear);
    for (const [name, value] of new FormData(form)) {
      if (value.trim()) next.set(name, value.trim());
    }
    if (next.has('start') && next.has('end') && next.get('start') > next.get('end')) {
      showMessage('结束日期不能早于开始日期');
      form.elements.end.focus();
      return;
    }
    navigateTo(pageLink(next, 1));
  });
}

export function queryError(err) {
  if (err.status === 422) showMessage('请检查筛选条件或页码，也可以重置查询。');
  else showError(err);
}

export async function requestList(params, scope, row, emptyText) {
  const loading = document.getElementById('loading');
  filters(params);
  try {
    const user = await initPage();
    const query = new URLSearchParams(params);
    query.delete('tab');
    const path = scope === 'mine' ? '/requests' : '/requests/' + scope;
    const { rows, total } = await api('GET', path + '?' + query, undefined, true);
    document.querySelector('tbody').replaceChildren(...rows.map(row));
    document.querySelector('.table-wrap').hidden = !rows.length;
    const empty = document.getElementById('empty');
    empty.hidden = rows.length > 0;
    const message = total ? '当前页没有记录' : query.size ? '没有符合条件的申请' : emptyText;
    if (scope === 'mine') {
      document.getElementById('empty-text').textContent = message;
      document.getElementById('empty-new').hidden = query.size > 0 || user.department_id === null;
    } else empty.textContent = message;
    pager(params, total);
  } catch (err) {
    queryError(err);
  } finally {
    loading.hidden = true;
  }
}
