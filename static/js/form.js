import { fileEditor } from './attachments.js';
import { customEditor } from './custom.js';
import { expenseEditor } from './expense.js';
import { purchaseEditor } from './purchase.js';

export default function mount(params) {
  // 新建和修改共用这一页：form.html 是新建，form.html?id=3 是修改 3 号草稿

  const form = document.getElementById('request-form');
  const field = (name) => form.elements[name];
  const files = fileEditor(form);
  const custom = customEditor(form, files);
  const requestType = () => custom.active() ? 'custom' : field('type').value;
  const expense = expenseEditor(form, files);
  const purchase = purchaseEditor(form, files);
  const travelFields = ['origin', 'destination', 'start_at', 'end_at', 'purpose', 'companions', 'transport', 'budget'];

  let requestId = params.get('id') ? Number(params.get('id')) : null;
  let version = null;
  // 打开页面时生成一次。连点、网络重试发出的新建请求都带同一个值，后端只会建一张单
  const clientKey = uuid4();

  function switchType() {
    const type = requestType();
    custom.show();
    document.getElementById('leave-fields').hidden = type !== 'leave';
    document.getElementById('travel-fields').hidden = type !== 'travel';
    document.getElementById('purchase-fields').hidden = type !== 'purchase';
    document.getElementById('expense-fields').hidden = type !== 'expense';
    document.getElementById('expense-total').hidden = type !== 'expense';
    form.closest('main').classList.toggle('expense-form', type === 'expense');
    const panel = form.querySelector('#attachment-panel');
    panel.open = type !== 'expense';
    if (type === 'expense') {
      form.querySelector('.ledger').append(panel);
      expense.loadLinks();
    } else form.querySelector('.submit-bar').before(panel);
  }

  function collect() {
    const type = requestType();
    const body = { title: field('title').value.trim() };
    if (type === 'leave') {
      body.leave = {
        kind: field('leave.kind').value,
        start_date: field('leave.start_date').value,
        end_date: field('leave.end_date').value,
        days: field('leave.days').value.trim(),
        reason: field('leave.reason').value.trim(),
      };
    } else if (type === 'custom') {
      body.custom = custom.collect();
    } else if (type === 'purchase') {
      body.purchase = purchase.collect();
    } else if (type === 'travel') {
      body.travel = Object.fromEntries(travelFields.map((key) => [key, field('travel.' + key).value.trim()]));
    } else {
      body.expense = expense.collect();
    }
    return body;
  }

  // 起止日期跨几天，两头都算。日期字符串按 UTC 解析，不受夏令时影响
  function daySpan(start, end) {
    return (Date.parse(end) - Date.parse(start)) / 86400000 + 1;
  }

  function travelDays() {
    const start = field('travel.start_at').value;
    const end = field('travel.end_at').value;
    const span = start && end && end >= start ? daySpan(start.slice(0, 10), end.slice(0, 10)) : null;
    document.getElementById('travel-span').textContent =
      (span ? `共 ${span} 天。\u00a0` : '') + '出差天数按自然日计算，包含出发日和返回日。';
  }

  // 改了日期就把天数填成日期跨度，请半天的再自己改
  function fillDays() {
    const start = field('leave.start_date').value;
    const end = field('leave.end_date').value;
    if (start && end && end >= start) field('leave.days').value = daySpan(start, end);
  }

  // 和后端的规则一致。前端先查一遍，用户马上能看到哪里填错；后端还会再查
  function validate(body) {
    const errors = {};
    if (!body.title) errors.title = '不能为空';

    if (body.leave) {
      const { start_date: start, end_date: end, days, reason } = body.leave;
      if (!start) errors['leave.start_date'] = '必填';
      if (!end) errors['leave.end_date'] = '必填';
      if (start && end && end < start) errors['leave.end_date'] = '结束日期不能早于开始日期';
      const n = Number(days);
      if (!days || !(n > 0)) {
        errors['leave.days'] = '必须大于 0';
      } else if ((n * 2) % 1 !== 0) {
        errors['leave.days'] = '以 0.5 天为单位';
      } else if (start && end && end >= start) {
        const span = daySpan(start, end);
        if (n > span) errors['leave.days'] = `不能超过日期跨度 ${span} 天`;
      }
      if (!reason) errors['leave.reason'] = '不能为空';
    }

    if (body.travel) {
      const { start_at, end_at, budget } = body.travel;
      for (const key of travelFields) {
        if (key !== 'companions' && !body.travel[key]) errors['travel.' + key] = '必填';
      }
      if (start_at && end_at && end_at < start_at) errors['travel.end_at'] = '结束时间不能早于开始时间';
      if (budget && !/^\d{1,10}(\.\d{1,2})?$/.test(budget)) {
        errors['travel.budget'] = '请填写非负金额，整数最多 10 位，最多两位小数';
      }
    }

    return errors;
  }

  function setBusy(busy) {
    for (const b of form.querySelectorAll('button, input, textarea, select')) b.disabled = busy;
    if (requestId !== null) field('type').disabled = true;
  }

  function reveal() {
    if (requestType() === 'expense') expense.revealError();
    const error = form.querySelector('.invalid, .error-text:not(:empty)');
    if (!error) return;
    const panel = error.closest('details');
    if (panel) panel.open = true;
    const dialog = error.closest('dialog');
    if (dialog && !dialog.open) dialog.showModal();
    const target = error.matches('.invalid') ? error : error.closest('.purchase-row')?.querySelector('.pickers input');
    target?.focus({ preventScroll: true });
    error.scrollIntoView({ block: 'center' });
  }

  async function save(andSubmit) {
    const body = collect();
    const errors = validate(body);
    if (body.custom) Object.assign(errors, custom.errors(andSubmit));
    if (body.expense) Object.assign(errors, expense.errors(body.expense, andSubmit));
    if (body.purchase) Object.assign(errors, purchase.errors(body.purchase, andSubmit));
    if (files.error()) errors.attachments = files.error();
    showFieldErrors(form, errors);
    if (Object.keys(errors).length > 0) {
      reveal();
      return;
    }

    setBusy(true);
    hideMessage();
    try {
      let detail;
      if (requestId === null) {
        const created = await api('POST', '/requests', { ...body, type: requestType(), client_key: clientKey });
        requestId = created.id; // 记下来，提交失败后再点按钮就是修改，不会再新建
        history.replaceState(history.state, '', '?id=' + requestId); // 地址栏也带上 id，刷新后还是修改这一张
        detail = await api('GET', '/requests/' + requestId);
      } else {
        // 新建后紧接着的 GET 失败过，就还没有版本号，先读一次
        if (version === null) version = (await api('GET', '/requests/' + requestId)).version;
        detail = await api('PUT', '/requests/' + requestId, { ...body, version });
      }
      version = detail.version;
      await files.save(detail, (v) => { version = v; });
      // 上传完成后再把本地文件键替换成真实附件编号。
      const type = requestType();
      const editor = { purchase, expense, custom }[type];
      if (editor) {
        const updated = editor.collect();
        if (JSON.stringify(updated) !== JSON.stringify(body[type])) {
          detail = await api('PUT', '/requests/' + requestId, { ...body, [type]: updated, version });
          version = detail.version;
        }
      }
      if (andSubmit) {
        const duplicates = detail.expense?.duplicate_attachment_ids;
        if (duplicates?.length) {
          const names = detail.attachments.filter(f => duplicates.includes(f.id)).map(f => f.filename);
          if (!await confirmAction('以下票据已在本人其他审批中或已通过的报销单使用：' + names.join('、') +
              '。草稿已保存，确定继续提交？')) {
            setBusy(false);
            showMessage('已保留草稿。请核对重复票据：' + names.join('、'));
            return;
          }
        }
        await api('POST', `/requests/${requestId}/submit`, { version });
      }
      flash(andSubmit ? '已提交，等待审批' : '草稿已保存');
      navigateTo('detail.html?id=' + requestId);
    } catch (err) {
      setBusy(false);
      showError(err);
      if (err.status === 422) {
        showFieldErrors(form, err.fields);
        reveal();
      }
    }
  }

  function fill(r) {
    files.fill(r);
    field('type').value = r.type;
    field('type').disabled = true; // 类型建好后不能改
    field('title').value = r.title;
    if (r.leave) {
      for (const key of ['kind', 'start_date', 'end_date', 'reason']) field('leave.' + key).value = r.leave[key];
      field('leave.days').value = String(r.leave.days);
    } else if (r.custom) {
      custom.fill(r.custom);
    } else if (r.purchase) {
      purchase.fill(r.purchase);
    } else if (r.travel) {
      for (const key of travelFields) field('travel.' + key).value = r.travel[key];
      travelDays();
    } else {
      expense.fill(r.expense);
      const title = document.getElementById('page-title');
      title.textContent = r.title;
      const fields = form.querySelector('#expense-fields');
      const basics = el('dialog', { class: 'draft-info', 'aria-label': '申请信息' },
        el('h2', {}, '申请信息'), form.querySelector(':scope > .row'), fields.querySelector('.field'),
        fields.querySelector('.row'), el('button', { class: 'primary', type: 'button', onclick: () => basics.close() }, '完成'));
      form.prepend(basics);
      title.before(el('div', { class: 'draft-bar' },
        el('a', { href: 'detail.html?id=' + r.id }, navIcon('back'), '返回申请'),
        el('small', {}, '报销草稿 #' + r.id),
        el('button', { class: 'link', onclick: () => basics.showModal() }, navIcon('edit'), '申请信息')));
      field('title').addEventListener('input', () => { title.textContent = field('title').value || '填写标题'; });
    }
  }

  async function init() {
    setBusy(true);
    const user = await initPage();
    if (user.department_id === null) {
      showMessage('管理员不属于任何部门，不能提交申请');
      setBusy(true);
      return;
    }
    if (requestId !== null) {
      document.getElementById('page-title').textContent = '修改申请 #' + requestId;
      const r = await api('GET', '/requests/' + requestId);
      if (!r.actions.includes('edit')) {
        showMessage(`这张单据当前是“${TEXT.status[r.status]}”，不能修改`);
        return;
      }
      version = r.version;
      fill(r);
    } else {
      for (const t of await api('GET', '/templates')) custom.add(t);
      // toISOString 是 UTC 时间，早上 8 点前会变成昨天，所以用本地日期自己拼
      const d = new Date();
      const today = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
      field('leave.start_date').value = today;
      field('leave.end_date').value = today;
      fillDays();
    }
    switchType();
    setBusy(false);
    form.inert = false;
  }

  form.addEventListener('submit', e => e.preventDefault());
  field('type').addEventListener('change', switchType);
  field('travel.start_at').addEventListener('input', travelDays);
  field('travel.end_at').addEventListener('input', travelDays);
  field('leave.start_date').addEventListener('change', fillDays);
  field('leave.end_date').addEventListener('change', fillDays);
  document.getElementById('save-btn').addEventListener('click', () => save(false));
  document.getElementById('submit-btn').addEventListener('click', () => save(true));

  return init().catch(showError);
}
