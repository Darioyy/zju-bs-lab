import { fileList } from './attachments.js';

export default function mount(params) {
  const requestId = params.get('id');
  const box = document.getElementById('detail');
  let current = null; // 当前显示的单据，操作时要用它的 version

  function infoList(r) {
    const rows = [
      ['类型', TEXT.type[r.type]],
      ['申请人', `${r.applicant_name}（${r.department_name}）`],
      ['创建时间', formatTime(r.created_at)],
    ];
    if (r.submitted_at) rows.push(['提交时间', formatTime(r.submitted_at)]);
    if (r.custom) {
      const { template, revision, values } = r.custom;
      rows.push(['流程模板', template.name + ' · v' + revision], ['使用说明', template.description]);
      for (const field of template.fields) {
        const value = Object.hasOwn(values, field.key) ? values[field.key] : null;
        if (field.kind === 'file') {
          const file = r.attachments.find((f) => f.id === value);
          rows.push([field.label, file ? fileList(r.id, [file]) : '未上传']);
        } else {
          rows.push([field.label, value === null ? '未填写' : value + (field.kind === 'number' ? ' 元' : '')]);
        }
      }
    }
    if (r.leave) {
      rows.push(
        ['请假类型', TEXT.kind[r.leave.kind]],
        ['日期', `${r.leave.start_date} 至 ${r.leave.end_date}`],
        ['天数', `${r.leave.days} 天`],
        ['事由', r.leave.reason],
      );
    }
    if (r.travel) {
      const t = r.travel;
      const local = (time) => time.slice(0, 16).replace('T', ' ');
      rows.push(
        ['行程', t.origin + ' → ' + t.destination],
        ['北京时间', local(t.start_at) + ' 至 ' + local(t.end_at)],
        ['出差天数', t.days + ' 天（自然日，含首尾）'],
        ['出差目的', t.purpose],
        ['同行人员', t.companions || '无'],
        ['交通方式', t.transport],
        ['费用预算', t.budget + ' 元'],
      );
    }
    if (r.expense) {
      const e = r.expense;
      const link = e.linked;
      rows.push(['报销合计', e.amount + ' 元'], ['报销说明', e.reason], ['备注', e.notes || '无'],
        ['关联申请', link ? TEXT.type[link.type] + ' #' + link.id + ' · ' + link.title + '（已通过）' : '独立报销']);
      if (link) {
        if (link.type === 'travel') {
          const local = (time) => time.slice(0, 16).replace('T', ' ');
          rows.push(['关联行程', link.origin + ' → ' + link.destination + ' · ' + link.days + ' 天'],
            ['北京时间', local(link.start_at) + ' 至 ' + local(link.end_at)]);
        } else {
          rows.push(['期望到货', link.arrival_date]);
        }
        rows.push(['申请用途', link.purpose], ['原单预算', link.budget + ' 元']);
      }
    }
    if (r.purchase) {
      const p = r.purchase;
      rows.push(['采购原因', p.reason], ['期望到货', p.arrival_date], ['预算上限', p.budget + ' 元'],
        ['预计总额', p.total + ' 元'], ['备注', p.notes || '无']);
    }
    return el('dl', { class: 'info' }, rows.map(([k, v]) => [el('dt', {}, k), el('dd', {}, v)]));
  }

  const APPROVER = { manager: '部门经理', finance: '财务', executive: '企业负责人', user: '指定用户' };

  function expenseDetail(r) {
    return el('section', { class: 'card purchase-detail' }, el('h2', {}, '费用明细'),
      r.expense.items.map((item, i) => el('div', { class: 'purchase-row' },
        el('div', { class: 'purchase-line' },
          el('strong', {}, (i + 1) + ' · ' + TEXT.category[item.category] + ' · ' + item.incurred_on),
          el('strong', {}, item.amount + ' 元')),
        el('div', { class: 'expense-purpose' }, item.purpose),
        item.no_receipt && el('div', { class: 'purchase-alert' },
          el('strong', {}, '无票支出'), el('div', {}, item.exception_reason || '待补充无票原因')),
        !item.no_receipt && !item.receipts.length && el('div', { class: 'muted' }, '待关联票据'),
        item.receipts.map((t) => {
          const file = r.attachments.find((f) => f.id === t.attachment_id);
          return el('div', {}, t.number && el('small', {}, '票据号码 ' + t.number),
            file && fileList(r.id, [file]));
        }))));
  }

  function purchaseDetail(r) {
    const p = r.purchase;
    const chosen = p.quotes.find((q) => q.selected);
    // 数据库金额固定两位小数，按整数分比较。
    const price = (q) => BigInt(q.amount.replace('.', ''));
    const higher = chosen && p.quotes.some((q) => price(q) < price(chosen));
    return el('section', { class: 'card purchase-detail' },
      p.quotes.length === 1 && el('div', { class: 'purchase-alert' },
        el('strong', {}, '单一来源采购'), el('div', {}, p.single_reason || '待补充单一来源说明')),
      el('h2', {}, '采购明细'),
      p.items.map((i) => el('div', { class: 'purchase-line' },
        el('strong', {}, i.name + ' · ' + i.spec),
        el('span', {}, i.quantity + ' ' + i.unit + ' × ' + i.unit_price + ' 元 = ' + i.subtotal + ' 元'))),
      el('h2', {}, '供应商比价'),
      el('div', { class: higher ? 'purchase-alert' : 'purchase-choice' },
        el('strong', {}, chosen ? '拟选 ' + chosen.supplier + ' · ' + chosen.amount + ' 元' : '暂未选择供应商'),
        el('div', {}, (higher ? '未选最低价 · ' : '选择理由 · ') + (p.choice_reason || '待填写'))),
      p.quotes.map((q) => {
        const file = r.attachments.find((f) => f.id === q.attachment_id);
        return el('div', { class: 'purchase-row' },
          el('div', { class: 'purchase-line' }, el('strong', {}, q.supplier),
            el('span', {}, q.quoted_on + ' · ' + q.amount + ' 元')),
          q.basis && el('div', {}, q.basis),
          q.url && el('a', { href: q.url, target: '_blank', rel: 'noopener noreferrer' }, '购买链接 · ' + q.url),
          q.online && !q.url && el('div', {}, '待补充购买链接'),
          file && fileList(r.id, [file]),
          q.online && !file?.media_type.startsWith('image/') && el('div', {}, '待关联网购截图'));
      }));
  }

  function approverText(s) {
    return s.approver_name
      ? [APPROVER[s.approver] + ' ', el('span', { class: 'approver-name' }, s.approver_name)]
      : APPROVER[s.approver];
  }

  // 流程条上的一个节点：圆点、名称，下面一行写谁。
  // state 是 done（绿色对勾）、current（蓝色实心）、rejected（红色叉）或 todo（灰色空心），
  // 对勾和叉由 CSS 画。圆点读屏软件不念，改念 STATE_TEXT 里的文字
  const STATE_TEXT = { done: '已完成', current: '进行中', rejected: '已驳回', todo: '未开始' };

  function flowNode(state, name, who) {
    return el('li', { class: state },
      el('span', { class: 'dot', 'aria-hidden': 'true' }),
      el('span', { class: 'name' }, name, el('span', { class: 'sr-only' }, `，${STATE_TEXT[state]}`)),
      el('span', { class: 'who' }, who));
  }

  // 每一级该谁审由后端按 workflow.py 算好放在 steps 里，
  // 这里只根据状态和这一轮的审批记录标出哪一级审完了、停在哪一级
  function flowBar(r) {
    // 旧申请单独保留，当前页只显示本单记录。
    const records = r.status === 'draft' ? [] : r.approvals.filter((a) => a.round === r.round);
    const nodes = [flowNode(r.status === 'draft' ? 'current' : 'done', '提交', r.applicant_name)];
    for (const s of r.steps) {
      const record = records.find((a) => a.step === s.step);
      const name = r.custom?.template.nodes[s.step - 1].name || `第 ${s.step} 级`;
      if (record) {
        // 已办节点展示提交时冻结的人员姓名
        nodes.push(flowNode(record.decision === 'approve' ? 'done' : 'rejected', name, record.approver_name));
      } else if (r.status === 'pending' && s.step === r.current_step) {
        nodes.push(flowNode('current', name, approverText(s)));
      } else {
        nodes.push(flowNode('todo', name, approverText(s)));
      }
    }
    return el('ol', { class: 'flow card', 'aria-label': '审批流程' }, nodes);
  }

  function historyTable(r) {
    if (r.approvals.length === 0) return el('div', { class: 'empty' }, '还没有审批记录');
    return el('table', {},
      el('thead', {}, el('tr', {}, ['提交', '级', '审批人', '结果', '意见', '时间'].map((h) => el('th', {}, h)))),
      el('tbody', {}, r.approvals.map((a) => el('tr', {},
        el('td', {}, `第 ${a.round} 次`),
        el('td', {}, `第 ${a.step} 级`),
        el('td', {}, a.approver_name),
        el('td', {}, el('span', { class: 'badge ' + (a.decision === 'approve' ? 'approved' : 'rejected') },
          TEXT.decision[a.decision])),
        el('td', {}, a.comment || '-'),
        el('td', {}, formatTime(a.created_at)),
      ))));
  }

  // 按后端给的 actions 决定显示哪些按钮
  function actionArea(r) {
    const has = (action) => r.actions.includes(action);
    const parts = [];

    const buttons = el('div', { class: 'buttons' },
      has('submit') && el('button', { class: 'primary', onclick: () => act('submit') }, '提交审批'),
      has('edit') && el('button', { onclick: () => { navigateTo('form.html?id=' + r.id); } }, '修改'),
      has('delete') && el('button', { class: 'danger', onclick: removeDraft }, '删除'),
      has('withdraw') && el('button', { onclick: () => act('withdraw', {}, '确定撤回这张申请？') }, '撤回'),
      has('reopen') && el('button', { onclick: reopen }, '复制为新草稿'),
    );
    if (buttons.children.length > 0) parts.push(buttons);

    if (has('approve')) {
      parts.push(
        el('h2', {}, '审批'),
        el('form', { id: 'decision-form', class: 'card', onsubmit: (e) => e.preventDefault() },
          el('div', { class: 'field' },
            el('label', { for: 'comment' }, '审批意见'),
            el('textarea', { id: 'comment', name: 'comment', maxlength: 500, placeholder: '驳回时必填' }),
            el('div', { class: 'error-text', 'data-error': 'comment' })),
          el('div', { class: 'buttons' },
            el('button', { type: 'button', class: 'primary', onclick: () => decide('approve') }, '通过'),
            el('button', { type: 'button', class: 'danger', onclick: () => decide('reject') }, '驳回'))),
      );
    }
    return parts;
  }

  function render(r) {
    current = r;
    const evidence = new Set(r.purchase?.quotes.map((q) => q.attachment_id));
    for (const f of r.custom?.template.fields || []) {
      if (f.kind === 'file') evidence.add(r.custom.values[f.key]);
    }
    for (const item of r.expense?.items || []) {
      for (const receipt of item.receipts) evidence.add(receipt.attachment_id);
    }
    const otherFiles = r.attachments.filter((f) => !evidence.has(f.id));
    box.replaceChildren(
      el('div', { class: 'toolbar' },
        el('h1', {}, `#${r.id} ${r.title}`),
        statusBadge(r.status)),
      ...(r.source_request_id && r.applicant_id === viewerId
        ? [el('a', { href: 'detail.html?id=' + r.source_request_id }, '查看原申请 #' + r.source_request_id)] : []),
      flowBar(r),
      el('div', { class: 'card' }, infoList(r)),
      ...(r.expense ? [expenseDetail(r)] : []),
      ...(r.purchase ? [purchaseDetail(r)] : []),
      ...(otherFiles.length ? [el('section', { class: 'card' },
        el('h2', {}, r.purchase || r.expense ? '补充附件' : '附件'), fileList(r.id, otherFiles))] : []),
      el('h2', {}, '审批记录'),
      el('div', { class: 'table-wrap' }, historyTable(r)),
      ...actionArea(r), // 返回的是数组，要展开；直接传数组会被当成文字显示
    );
  }

  async function reload() {
    render(await api('GET', '/requests/' + requestId));
  }

  function setBusy(busy) {
    for (const b of box.querySelectorAll('button')) b.disabled = busy;
  }

  async function handleError(err) {
    if (err.status === 409) {
      // 单子被别人改过了：刷新成最新的样子，按钮也跟着变
      await reload().catch(() => {});
      showMessage(err.message);
      return;
    }
    const form = document.getElementById('decision-form');
    if (err.status === 422 && !form && (current?.purchase || current?.expense || current?.custom) && err.fields) {
      showMessage('请修改草稿后提交。' + Object.values(err.fields).join('。'));
      setBusy(false);
      return;
    }
    if (err.status === 422 && form) showFieldErrors(form, err.fields);
    showError(err);
    setBusy(false);
  }

  // 操作成功后的提示，r 是操作后的单据
  const DONE_TEXT = {
    submit: () => '已提交，等待审批',
    withdraw: () => '已撤回',
    reopen: () => '已复制为新草稿',
    approve: (r) => (r.status === 'approved' ? '已通过，审批完成' : `已通过，转到第 ${r.current_step} 级`),
    reject: () => '已驳回',
  };

  async function act(action, extra = {}, confirmText = null) {
    if (confirmText && !confirm(confirmText)) return false;
    setBusy(true);
    hideMessage();
    try {
      const r = await api('POST', `/requests/${requestId}/${action}`, { version: current.version, ...extra });
      render(r);
      if (action === 'withdraw') loadUnreadCount();
      showMessage(DONE_TEXT[action](r), 'ok');
      return true;
    } catch (err) {
      await handleError(err);
      return false;
    }
  }

  function decide(decision) {
    const form = document.getElementById('decision-form');
    const comment = form.elements.comment.value.trim();
    if (decision === 'reject' && !comment) {
      showFieldErrors(form, { comment: '驳回必须填写理由' });
      return;
    }
    // 审完一张，导航栏的待审数量跟着变
    act(decision, { comment }, decision === 'approve' ? '确定通过？' : '确定驳回？')
      .then((ok) => ok && loadTodoCount());
  }

  async function reopen() {
    if (await act('reopen')) {
      flash('已复制原单，请修改后提交');
      navigateTo('form.html?id=' + current.id);
    }
  }

  async function removeDraft() {
    if (!confirm('确定删除这张草稿？删除后不能恢复。')) return;
    setBusy(true);
    try {
      await api('DELETE', `/requests/${requestId}?version=${current.version}`);
      flash(`已删除草稿 #${requestId}`);
      navigateTo('index.html');
    } catch (err) {
      await handleError(err);
    }
  }

  let viewerId;
  return initPage()
    .then((user) => {
      viewerId = user.id;
      return requestId ? reload() : showMessage('缺少单据编号');
    })
    .catch(showError);
}
