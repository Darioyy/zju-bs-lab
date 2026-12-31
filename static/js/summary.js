import { fileList } from './attachments.js';

export function infoList(r) {
  const rows = [];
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
      ['起止时间', local(t.start_at) + ' 至 ' + local(t.end_at)],
      ['出差天数', t.days + ' 天（自然日，含首尾）'],
      ['出差目的', t.purpose],
      ['同行人员', t.companions || '无'],
      ['交通方式', t.transport],
      ['费用预算', t.budget + ' 元'],
    );
  }
  if (r.purchase) {
    const p = r.purchase;
    rows.push(['采购原因', p.reason], ['期望到货', p.arrival_date],
      ['预计金额', el('strong', {}, price(p.total))], ['预算上限', price(p.budget)]);
    if (p.notes) rows.push(['备注', p.notes]);
  }
  return el('dl', { class: 'info' }, rows.map(([k, v]) => [el('dt', {}, k), el('dd', {}, v)]));
}

const price = amount => '¥' + Number(amount).toLocaleString('en-US', {
  minimumFractionDigits: 2, maximumFractionDigits: 2,
});

export function relation(link) {
  if (!link) return el('p', { class: 'solo' }, '独立报销');
  const travel = link.type === 'travel';
  const route = travel && link.origin && link.destination;
  const long = route && link.origin.length + link.destination.length > 14;
  const name = !route ? link.title : long
    ? el('span', { class: 'stops' }, el('small', {}, '出发地'), link.origin, el('small', {}, '目的地'), link.destination)
    : [link.origin, el('span', { class: 'arrow' }, ' → '), link.destination];
  function open() {
    // 只展示随报销返回的摘要，绝不借关联请求原单的附件或审批日志。
    const rows = travel ? [
      ['出发地', link.origin], ['目的地', link.destination],
      ['出发时间', link.start_at?.slice(0, 16).replace('T', ' ')],
      ['返回时间', link.end_at?.slice(0, 16).replace('T', ' ')],
      ['行程天数', link.days && link.days + ' 天'],
    ] : [['期望到货', link.arrival_date]];
    rows.push(['申请用途', link.purpose], [travel ? '差旅预算' : '预算上限', link.budget == null ? null : price(link.budget)]);
    const dialog = el('dialog', { 'aria-labelledby': 'source-heading', onclose: () => dialog.remove() },
      el('div', { class: 'toolbar' }, el('h2', { id: 'source-heading' }, TEXT.type[link.type] + '申请 #' + link.id),
        el('button', { type: 'button', class: 'link', onclick: () => dialog.close() }, '关闭')),
      el('h3', {}, link.title, '　', statusBadge('approved')),
      el('dl', { class: 'info' }, rows.map(([k, v]) => [el('dt', {}, k), el('dd', {}, v || '未提供')])));
    document.body.append(dialog);
    dialog.showModal();
  }
  return el('button', { type: 'button', class: long ? 'relation extended' : 'relation',
    onclick: open, 'aria-haspopup': 'dialog' },
    el('span', {}, '关联' + TEXT.type[link.type]), el('strong', {}, name),
    el('span', { class: 'view' }, '查看原单', navIcon('right')));
}

function timeline(r) {
  if (r.status === 'draft') return null;
  const roles = { manager: '部门经理', finance: '财务', executive: '企业负责人', user: '指定用户' };
  const records = r.approvals.filter(a => a.round === r.round);
  function event(kind, who, action, time, comment) {
    const symbol = { approve: 'done', reject: 'close', submit: 'done', withdraw: 'back' }[kind];
    return el('li', { class: kind, 'aria-current': kind === 'current' ? 'step' : null },
      el('span', { class: 'mark', 'aria-hidden': 'true' }, symbol && navIcon(symbol)),
      el('div', { class: 'event' }, el('strong', {}, who), el('span', {}, action),
        time && el('time', { datetime: time }, formatTime(time))),
      comment && el('p', {}, comment));
  }
  const rows = [event('submit', r.applicant_name, '提交申请', r.submitted_at)];
  for (const s of r.steps) {
    const a = records.find(x => x.step === s.step);
    const role = r.custom?.template.nodes[s.step - 1]?.name || roles[s.approver];
    const label = role + ' · ' + (a?.approver_name || s.approver_name || '未提供姓名');
    if (a) {
      rows.push(event(a.decision, label, a.decision === 'approve' ? '已通过' : '已驳回', a.created_at, a.comment));
      if (a.decision === 'reject') break;
    } else if (r.status === 'pending') {
      const active = r.current_step === s.step;
      rows.push(event(active ? 'current' : 'future', label, active ? '当前审批人' : '未到达'));
    }
  }
  if (r.status === 'withdrawn') rows.push(event('withdraw', r.applicant_name, '撤回申请', r.finished_at));
  return el('section', { class: 'progress' }, el('h2', {}, '审批进度', el('small', {}, progressText(r))),
    el('ol', { class: 'timeline', 'aria-label': '审批进度' }, rows));
}

function expenseDetail(r) {
  const e = r.expense;
  const years = new Set(e.items.map(item => item.incurred_on.slice(0, 4)));
  return el('div', { class: 'expense-detail' }, el('p', { class: 'reason' }, e.reason),
    relation(e.linked),
    el('div', { class: 'subhead' }, el('h2', {}, '费用明细'), el('strong', {}, el('small', {}, '合计'), price(e.amount))),
    e.items.map(item => {
      const day = years.size > 1 ? item.incurred_on : item.incurred_on.slice(5);
      const duplicate = t => e.duplicate_attachment_ids.includes(t.attachment_id);
      const tickets = item.receipts.length > 0 && el('details', { open: item.receipts.some(duplicate) },
        el('summary', {}, item.receipts.length + ' 张票据'),
        item.receipts.map(t => {
          const file = r.attachments.find(f => f.id === t.attachment_id);
          return el('div', {}, t.number && el('small', {}, '票据号码 ' + t.number),
            duplicate(t) && el('p', { class: 'purchase-alert' }, '重复票据提醒：另一张审批中或已通过的报销单已使用相同文件，请核对。'),
            file && fileList(r.id, [file]));
        }));
      return el('div', { class: 'expense-line' },
        navIcon(TEXT.category[item.category]), el('strong', {}, item.purpose), el('b', {}, price(item.amount)),
        el('div', { class: 'proof' }, el('small', {}, TEXT.category[item.category] + '　' + day.replaceAll('-', '/')),
          item.no_receipt ? el('small', { class: 'warn' }, '无票支出 · ' + (item.exception_reason || '待补充无票原因'))
            : tickets || el('small', { class: 'warn' }, '待关联票据')));
    }), e.notes && el('p', {}, '备注　' + e.notes));
}

export function requestView(r, viewer, preview = false) {
  const detail = 'detail.html?id=' + r.id;
  const current = r.steps.find(s => s.step === r.current_step);
  const rejection = r.approvals.find(a => a.round === r.round && a.decision === 'reject');
  const back = history.state?.list || 'index.html';
  const edit = r.actions.includes('edit');
  const evidence = new Set(r.purchase?.quotes.map(q => q.attachment_id));
  for (const f of r.custom?.template.fields || []) {
    if (f.kind === 'file') evidence.add(r.custom.values[f.key]);
  }
  for (const item of r.expense?.items || []) {
    for (const t of item.receipts) evidence.add(t.attachment_id);
  }
  const files = r.attachments.filter(f => !evidence.has(f.id));
  return el('article', { class: 'request-view' },
    el('div', { class: 'topline' },
      !preview && el('a', { href: back, 'aria-label': '返回列表' }, navIcon('back')),
      el('span', {}, TEXT.type[r.type] + '申请 #' + r.id), statusBadge(r.status),
      edit && el('a', { class: 'button primary edit-draft', href: 'form.html?id=' + r.id, 'aria-label': '编辑草稿' },
        navIcon('edit'), el('span', {}, '编辑草稿')),
      preview && !edit && el('a', { class: r.actions.includes('approve') ? 'button primary' : '', href: detail },
        r.actions.includes('approve') ? '去审批' : '查看详情')),
    el(preview ? 'h2' : 'h1', { class: 'request-title' }, preview ? el('a', { href: detail }, r.title) : r.title),
    el('div', { class: 'byline' }, r.applicant_name + '　' + r.department_name,
      el('time', { datetime: r.updated_at }, formatTime(r.updated_at) + ' 更新')),
    r.status === 'pending' && current && el('p', { class: 'current-step' },
      '当前审批人　', el('strong', {}, current.approver_name), '　', progressText(r)),
    r.status === 'rejected' && rejection && el('p', { class: 'rejection' },
      el('strong', {}, '驳回理由　'), rejection.comment),
    r.source_request_id && r.applicant_id === viewer
      ? el('a', { href: 'detail.html?id=' + r.source_request_id }, '查看原申请 #' + r.source_request_id) : null,
    r.expense ? expenseDetail(r) : infoList(r),
    r.purchase && purchaseDetail(r),
    files.length > 0 && el('details', { class: 'other-files' },
      el('summary', {}, navIcon('clip'), '补充附件（' + files.length + '）'), fileList(r.id, files)),
    timeline(r),
    el('details', { class: 'more' }, el('summary', {}, '单据信息'),
      el('p', {}, '创建于 ' + formatTime(r.created_at) + '　版本 ' + r.version),
      preview && el('a', { href: detail }, '查看完整详情')));
}

export function purchaseDetail(r) {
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
