export default function mount(params) {
  const filter = document.getElementById('status-filter');
  const tbody = document.querySelector('tbody');
  let user = null;

  for (const [value, text] of Object.entries(TEXT.status)) {
    filter.append(el('option', { value }, text));
  }

  async function load() {
    const query = filter.value ? '?status=' + filter.value : '';
    const rows = await api('GET', '/requests' + query);
    tbody.replaceChildren(...rows.map((r) => {
      const href = 'detail.html?id=' + r.id;
      return linkRow(href, [
        '#' + r.id,
        TEXT.type[r.type],
        titleCell(r.title, href),
        [statusBadge(r.status), ' ', progressText(r)],
        formatTime(r.updated_at),
      ]);
    }));
    // 一张都没有时，旁边放「新建申请」；按状态筛选后为空的，只说没有
    document.querySelector('.table-wrap').hidden = rows.length === 0;
    document.getElementById('empty').hidden = rows.length > 0;
    document.getElementById('empty-text').textContent = filter.value
      ? `没有「${TEXT.status[filter.value]}」的申请` : '还没有申请';
    document.getElementById('empty-new').hidden = Boolean(filter.value) || user.department_id === null;
  }

  filter.addEventListener('change', () => load().catch(showError));

  return initPage().then((u) => { user = u; return load(); }).catch(showError);
}
