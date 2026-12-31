export default function mount(params) {
  // 待我审批：「待处理」是现在轮到我审的，「已处理」是我审过的。
  // 当前在哪一栏记在地址的 ?tab=done 里，从详情页返回时还停在原来那一栏。

  const COLUMNS = {
    todo: ['编号', '类型', '标题', '申请人', '进度', '提交时间'],
    done: ['编号', '类型', '标题', '申请人', '我的处理', '处理时间', '当前状态'],
  };
  const EMPTY = { todo: '没有待你审批的单子', done: '还没有审批过单子' };

  const tabButtons = document.querySelectorAll('.tabs button');
  let tab = params.get('tab') === 'done' ? 'done' : 'todo';

  function todoCells(r) {
    return [progressText(r), formatTime(r.submitted_at)];
  }

  function doneCells(r) {
    return [
      el('span', { class: 'decision ' + r.my_decision }, TEXT.decision[r.my_decision]),
      formatTime(r.my_decided_at),
      [statusBadge(r.status), ' ', progressText(r)],
    ];
  }

  function row(r) {
    const href = 'detail.html?id=' + r.id;
    const cells = [
      '#' + r.id,
      TEXT.type[r.type],
      titleCell(r.title, href),
      `${r.applicant_name}（${r.department_name}）`,
      ...(tab === 'todo' ? todoCells(r) : doneCells(r)),
    ];
    return linkRow(href, cells);
  }

  let sequence = 0;
  async function load() {
    const request = ++sequence;
    for (const b of tabButtons) b.setAttribute('aria-pressed', String(b.dataset.tab === tab));

    const rows = await api('GET', tab === 'todo' ? '/requests/todo' : '/requests/done');
    if (request !== sequence) return;
    document.querySelector('thead tr').replaceChildren(...COLUMNS[tab].map((t) => el('th', {}, t)));
    document.querySelector('tbody').replaceChildren(...rows.map(row));
    const empty = document.getElementById('empty');
    empty.textContent = EMPTY[tab];
    empty.hidden = rows.length > 0;
    document.querySelector('.table-wrap').hidden = rows.length === 0;
    // 待处理的列表长度就是导航栏上的数字；在已处理这一栏时单独取一次
    if (tab === 'todo') setTodoCount(rows.length);
    else loadTodoCount();
  }

  for (const b of tabButtons) {
    b.addEventListener('click', () => {
      if (b.dataset.tab === tab) return;
      tab = b.dataset.tab;
      history.replaceState(null, '', tab === 'done' ? '?tab=done' : location.pathname);
      hideMessage();
      load().then(() => {
        if (!matchMedia('(prefers-reduced-motion: reduce)').matches) {
          document.querySelector('tbody').animate([{ opacity: 0.4 }, { opacity: 1 }], 140);
        }
      }).catch(showError);
    });
  }

  return initPage().then(load).catch(showError);
}
