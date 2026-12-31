import { cents, money } from './money.js';

export function expenseEditor(form, files) {
  const box = form.querySelector('#expense-items');
  const add = form.querySelector('#add-expense');
  const field = (key) => form.elements['expense.' + key];
  const link = field('linked_request_id');
  const hint = form.querySelector('#expense-link-hint');
  const cards = () => Array.from(box.children);
  const control = (card, key) => card.querySelector('[data-key="' + key + '"]');
  const value = (card, key) => control(card, key).value.trim();
  let loaded = false;

  function linkOption(d) {
    return el('option', { value: d.id }, '#' + d.id + ' · ' + TEXT.type[d.type] + ' · ' + d.title);
  }

  async function loadLinks() {
    if (loaded) return;
    loaded = true;
    hint.textContent = '正在查询已通过的申请…';
    try {
      const list = await api('GET', '/requests/expense-links');
      const selected = link.value;
      link.replaceChildren(el('option', { value: '' }, '独立报销'), ...list.map(linkOption));
      link.value = selected;
      hint.textContent = list.length ? '' : '暂无可关联的申请，可直接填写独立报销说明。';
    } catch (err) {
      loaded = false;
      hint.textContent = '关联列表未加载，请刷新后重试。';
      showError(err);
    }
  }

  function input(key, title, attrs = {}, tag = 'input') {
    return el('div', { class: 'field' }, el('label', {}, title),
      el(tag, { 'data-key': key, ...attrs }), el('div', { class: 'error-text' }));
  }

  function renumber() {
    cards().forEach((card, i) => {
      const title = '费用 ' + (i + 1);
      const prefix = 'expense.items.' + i + '.';
      card.querySelector('strong').textContent = title;
      card.querySelector('button').setAttribute('aria-label', '删除' + title);
      card.querySelector('.ticket-error').dataset.error = prefix + 'receipts';
      for (const node of card.querySelectorAll('[data-key]')) {
        node.name = prefix + node.dataset.key;
        node.id = node.name.replaceAll('.', '-');
        node.previousElementSibling.htmlFor = node.id;
        const msg = node.nextElementSibling;
        msg.dataset.error = node.name;
        msg.id = node.id + '-error';
        if (node.hasAttribute('aria-invalid')) node.setAttribute('aria-describedby', msg.id);
      }
    });
    update();
  }

  function update() {
    let total = 0n;
    for (const card of cards()) {
      const amount = cents(value(card, 'amount'));
      if (amount <= 10000000n) total += amount;
    }
    form.querySelector('#expense-total').textContent = '报销合计 ' + money(total);
  }

  // 票据按本地键或附件编号绑定，文件重名、删行和部分上传成功都不依赖数组位置。
  function bind(card, key, number = '') {
    const file = files.choices().find((f) => f.key === key);
    if (!file || card.querySelector('[data-ticket="' + key + '"]')) return;
    const row = el('div', { class: 'ticket', 'data-ticket': key },
      el('span', {}, file.label),
      el('input', { type: 'text', maxlength: 80, value: number, placeholder: '票据号码（选填）',
        'aria-label': file.label + ' 票据号码' }),
      el('button', { type: 'button', class: 'link', onclick: () => {
        row.remove();
        refresh(card);
      } }, '解除关联'));
    card.querySelector('.tickets').append(row);
  }

  function refresh(card, uploaded = new Map()) {
    const options = files.choices();
    const used = new Set();
    for (const row of card.querySelectorAll('[data-ticket]')) {
      const key = uploaded.get(row.dataset.ticket) || row.dataset.ticket;
      const file = options.find((f) => f.key === key);
      if (!file) {
        row.remove();
        continue;
      }
      used.add(key);
      row.dataset.ticket = key;
      row.querySelector('span').textContent = file.label;
      row.querySelector('input').setAttribute('aria-label', file.label + ' 票据号码');
    }
    const select = card.querySelector('.choose-ticket');
    const available = options.filter((f) => !used.has(f.key));
    select.hidden = !available.length;
    select.replaceChildren(el('option', { value: '' }, '从本单已有附件中选择…'),
      ...available.map((f) => el('option', { value: f.key }, f.label)));
  }

  form.addEventListener('fileschanged', (event) => {
    for (const card of cards()) refresh(card, event.detail);
  });

  function append(data = {}) {
    const card = el('section', { class: 'purchase-row' });
    const remove = el('button', { type: 'button', class: 'link danger', onclick: () => {
      if (!confirm('确定删除这条费用？已选文件仍保留在下方附件中。')) return;
      card.remove();
      renumber();
      add.focus();
    } }, '删除');
    const free = el('input', { type: 'checkbox', checked: data.no_receipt });
    const file = el('input', { type: 'file', accept: '.png,.jpg,.jpeg,.pdf', multiple: true, onchange: () => {
      for (const f of file.files) bind(card, files.add(f));
      file.value = '';
      refresh(card);
    } });
    const select = el('select', { class: 'choose-ticket', 'aria-label': '关联本单已有附件', onchange: () => {
      bind(card, select.value);
      refresh(card);
    } });
    const proof = el('div', {}, el('label', { class: 'upload-quote' }, '上传并关联票据（可多选）', file),
      el('div', { class: 'tickets' }), select);
    const exception = input('exception_reason', '无票原因', { maxlength: 500 });
    function toggle() {
      proof.hidden = free.checked;
      exception.hidden = !free.checked;
    }
    free.addEventListener('change', () => {
      if (free.checked && card.querySelector('[data-ticket]') &&
          !confirm('改为无票支出后将解除本行票据关联，文件仍保留在附件中。确定继续？')) {
        free.checked = false;
      }
      if (free.checked) {
        card.querySelector('.tickets').replaceChildren();
        refresh(card);
      }
      toggle();
    });
    card.append(el('div', { class: 'toolbar' }, el('strong'), remove),
      el('div', { class: 'row' }, input('category', '费用类型', {}, 'select'),
        input('incurred_on', '发生日期', { type: 'date' }),
        input('amount', '金额（元）', { inputmode: 'decimal', maxlength: 13 })),
      input('purpose', '用途说明', { maxlength: 500 }),
      el('div', { class: 'buttons' }, el('label', {}, free, '无票支出')),
      proof, el('div', { class: 'ticket-error error-text' }), exception);
    for (const [key, label] of Object.entries(TEXT.category)) {
      control(card, 'category').append(el('option', { value: key }, label));
    }
    for (const node of card.querySelectorAll('[data-key]')) {
      if (data[node.dataset.key] != null) node.value = data[node.dataset.key];
    }
    for (const t of data.receipts || []) bind(card, String(t.attachment_id), t.number);
    toggle();
    refresh(card);
    box.append(card);
    renumber();
    return card;
  }

  function tickets(card) {
    return Array.from(card.querySelectorAll('[data-ticket]'), (row) => ({
      key: row.dataset.ticket, number: row.querySelector('input').value.trim(),
    }));
  }

  function collect() {
    return {
      reason: field('reason').value.trim(), notes: field('notes').value.trim(),
      linked_request_id: Number(link.value) || null,
      items: cards().map((card) => {
        const no_receipt = card.querySelector('[type=checkbox]').checked;
        return {
          category: value(card, 'category'), incurred_on: value(card, 'incurred_on'),
          purpose: value(card, 'purpose'), amount: value(card, 'amount'), no_receipt,
          exception_reason: no_receipt ? value(card, 'exception_reason') : '',
          receipts: tickets(card).filter((t) => Number(t.key))
            .map((t) => ({ attachment_id: Number(t.key), number: t.number })),
        };
      }),
    };
  }

  function errors(data, submit) {
    const out = {};
    if (!data.reason) out['expense.reason'] = '请填写报销说明';
    if (!data.items.length || data.items.length > 100) out['expense.items'] = '请填写 1 至 100 条费用明细';
    const seen = new Set();
    const numbers = new Set();
    const rows = cards();
    data.items.forEach((item, i) => {
      const prefix = 'expense.items.' + i + '.';
      const amount = cents(item.amount);
      if (!amount || amount > 10000000n) out[prefix + 'amount'] = '金额应在 0.01 至 100000 元之间，最多两位小数';
      if (!item.incurred_on) out[prefix + 'incurred_on'] = '请选择发生日期';
      if (!item.purpose) out[prefix + 'purpose'] = '请填写用途';
      const list = tickets(rows[i]);
      if (submit && item.no_receipt && !item.exception_reason) out[prefix + 'exception_reason'] = '请说明无票原因';
      if (submit && !item.no_receipt && !list.length) out[prefix + 'receipts'] = '请关联票据，或勾选无票支出并填写原因';
      for (const t of list) {
        const num = t.number.toLowerCase();
        if (seen.has(t.key) || (num && numbers.has(num))) out[prefix + 'receipts'] = '同单不能重复使用票据文件或号码';
        seen.add(t.key);
        numbers.add(num);
      }
    });
    return out;
  }

  function fill(data) {
    field('reason').value = data.reason;
    field('notes').value = data.notes;
    if (data.linked) {
      link.append(linkOption(data.linked));
      link.value = data.linked.id;
    }
    box.replaceChildren();
    data.items.forEach(append);
  }

  add.addEventListener('click', () => control(append(), 'category').focus());
  box.addEventListener('input', update);
  append();
  return { collect, fill, errors, loadLinks };
}
