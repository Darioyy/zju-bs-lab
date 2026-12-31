import { relation } from './summary.js';
import { cents, money } from './money.js';

export function expenseEditor(form, files) {
  const box = form.querySelector('#expense-items');
  const list = form.querySelector('#expense-list');
  const add = form.querySelector('#add-expense');
  const field = (key) => form.elements['expense.' + key];
  const link = field('linked_request_id');
  const hint = form.querySelector('#expense-link-hint');
  const cards = () => Array.from(box.children);
  const control = (card, key) => card.querySelector('[data-key="' + key + '"]');
  const value = (card, key) => control(card, key).value.trim();
  const mobile = matchMedia('(max-width: 860px)');
  const buttons = () => Array.from(list.querySelectorAll(':scope > button'));
  const layout = box.parentElement;
  const links = new Map();
  const origin = form.querySelector('#expense-origin');
  let loaded = false;
  let active;

  function showOrigin() {
    const selected = links.get(link.value);
    origin.replaceChildren(link.value && !selected
      ? el('p', { class: 'warn' }, '原申请不可用，请重新选择') : relation(selected));
  }
  link.addEventListener('change', showOrigin);

  function linkOption(d) {
    return el('option', { value: d.id }, '#' + d.id + ' · ' + TEXT.type[d.type] + ' · ' + d.title);
  }

  async function loadLinks() {
    showOrigin();
    if (loaded) return;
    loaded = true;
    hint.textContent = '正在查询已通过的申请…';
    try {
      const list = await api('GET', '/requests/expense-links');
      const selected = link.value;
      link.replaceChildren(el('option', { value: '' }, '独立报销'), ...list.map(linkOption));
      links.clear();
      for (const item of list) links.set(String(item.id), item);
      if (selected && !links.has(selected)) link.append(el('option', { value: selected }, '原申请不可用，请重新选择'));
      link.value = selected;
      showOrigin();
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

  // 同一组控件在桌面右栏和手机当前行下方移动，保留未保存的值与文件。
  function choose(card, scroll = false) {
    active = card;
    const tabs = buttons();
    const rows = cards();
    if (mobile.matches && card) tabs[rows.indexOf(card)].after(box);
    else if (box.parentElement !== layout) layout.append(box);
    rows.forEach((row, i) => {
      row.hidden = row !== card;
      tabs[i].setAttribute('aria-pressed', String(row === card));
      if (mobile.matches) tabs[i].setAttribute('aria-expanded', String(row === card));
      else tabs[i].removeAttribute('aria-expanded');
    });
    if (scroll && card) {
      const selected = tabs[rows.indexOf(card)];
      selected.scrollIntoView({ block: mobile.matches ? 'start' : 'nearest' });
    }
  }

  mobile.addEventListener('change', () => choose(active || (mobile.matches ? null : box.firstElementChild)),
    { signal: pageRequests.signal });
  list.addEventListener('keydown', e => {
    if (e.target.parentElement !== list || !['ArrowUp', 'ArrowDown'].includes(e.key)) return;
    e.preventDefault();
    const tabs = buttons();
    tabs[tabs.indexOf(e.target) + (e.key === 'ArrowUp' ? -1 : 1)]?.focus();
  });

  function revealError() {
    const first = box.querySelector('.invalid, .error-text:not(:empty)')?.closest('section');
    if (first) choose(first, true);
    update();
  }

  function renumber() {
    if (box.parentElement === list) layout.append(box);
    const n = cards().length;
    form.querySelector('#expense-count').textContent = n + ' 笔';
    add.hidden = n >= 100;
    list.replaceChildren(...cards().map((card, i) =>
      el('button', { type: 'button', 'aria-controls': 'expense-row-' + i, onclick: () => choose(mobile.matches && card === active ? null : card, true) },
        el('span'), el('b'), el('small'), navIcon('down'))));
    cards().forEach((card, i) => {
      card.id = 'expense-row-' + i;
      const title = '费用 ' + (i + 1);
      const prefix = 'expense.items.' + i + '.';
      card.querySelector('strong').textContent = '编辑费用　第 ' + (i + 1) + ' 笔';
      card.querySelector('button').hidden = n === 1;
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
    let complete = true;
    const tabs = buttons();
    const years = new Set(cards().map(card => value(card, 'incurred_on').slice(0, 4)).filter(Boolean));
    const yuan = amount => '¥' + money(amount).split(' ')[0].replace(/\B(?=(\d{3})+\.)/g, ',');
    cards().forEach((card, i) => {
      const amount = cents(value(card, 'amount'));
      const valid = amount > 0n && amount <= 10000000n;
      if (valid) total += amount;
      else complete = false;
      const button = tabs[i];
      const count = card.querySelectorAll('[data-ticket]').length;
      const proof = card.querySelector('[type=checkbox]').checked ? '无票支出' : count + ' 张票据';
      const date = value(card, 'incurred_on').slice(years.size > 1 ? 0 : 5).replaceAll('-', '/');
      button.querySelector('span').textContent = value(card, 'purpose') || '费用 ' + (i + 1);
      button.querySelector('b').textContent = valid ? yuan(amount) : '—';
      button.querySelector('small').replaceChildren(TEXT.category[value(card, 'category')] + '　' + (date || '未选日期') + '　',
        el('span', { class: card.querySelector('[type=checkbox]').checked ? 'warn' : '' }, proof));
      button.classList.toggle('has-error', !!card.querySelector('.error-text:not(:empty)'));
    });
    form.querySelector('#expense-total').replaceChildren(el('small', {}, '合计'), complete ? yuan(total) : '待补全');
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
        update();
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
    update();
  });

  function append(data = {}, activate = true) {
    const card = el('section', { class: 'purchase-row', hidden: true });
    const remove = el('button', { type: 'button', class: 'link danger', onclick: async () => {
      if (!await confirmAction('确定删除这条费用？已选文件仍保留在下方附件中。')) return;
      const neighbor = card.nextElementSibling || card.previousElementSibling;
      card.remove();
      renumber();
      choose(neighbor);
      buttons()[cards().indexOf(neighbor)]?.focus();
    } }, '删除');
    const free = el('input', { type: 'checkbox', checked: data.no_receipt });
    function attach(event) {
      for (const f of event.target.files) bind(card, files.add(f));
      event.target.value = '';
      refresh(card);
      update();
    }
    const file = el('input', { type: 'file', accept: '.png,.jpg,.jpeg,.pdf', multiple: true, onchange: attach });
    const camera = el('input', { type: 'file', accept: 'image/jpeg,image/png', capture: 'environment', onchange: attach });
    const select = el('select', { class: 'choose-ticket', 'aria-label': '关联本单已有附件', onchange: () => {
      bind(card, select.value);
      refresh(card);
      update();
    } });
    const proof = el('div', {}, el('div', { class: 'pickers' },
      el('label', {}, '选择票据', file), el('label', { class: 'camera' }, '拍照', camera)),
      el('div', { class: 'tickets' }), select);
    const exception = input('exception_reason', '无票说明', { maxlength: 500 }, 'textarea');
    function toggle() {
      proof.hidden = free.checked;
      exception.hidden = !free.checked;
    }
    free.addEventListener('change', async () => {
      if (free.checked && card.querySelector('[data-ticket]') &&
          !await confirmAction('改为无票支出后将解除本行票据关联，文件仍保留在附件中。确定继续？')) {
        free.checked = false;
      }
      if (free.checked) {
        card.querySelector('.tickets').replaceChildren();
        refresh(card);
      }
      toggle();
      update();
    });
    card.append(el('div', { class: 'toolbar' }, el('strong'), remove),
      el('div', { class: 'row' }, input('category', '费用类型', {}, 'select'),
        input('incurred_on', '发生日期', { type: 'date' }),
        input('amount', '金额（元）', { inputmode: 'decimal', maxlength: 13 })),
      input('purpose', '用途说明', { maxlength: 500 }),
      el('div', { class: 'buttons' }, el('strong', {}, '票据'), el('label', {}, free, '无票支出')),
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
    if (activate) { renumber(); choose(card); }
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
    if (loaded && link.value && !links.has(link.value)) out['expense.linked_request_id'] = '请选择可用的关联申请';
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
      links.set(String(data.linked.id), data.linked);
      link.append(linkOption(data.linked));
      link.value = data.linked.id;
    }
    box.replaceChildren();
    data.items.forEach(item => append(item, false));
    renumber();
    choose(mobile.matches ? null : box.firstElementChild);
  }

  add.addEventListener('click', () => {
    if (cards().length >= 100) return;
    const last = active || box.lastElementChild;
    const item = append({ incurred_on: value(last, 'incurred_on') });
    choose(item, true);
    control(item, 'category').focus({ preventScroll: true });
  });
  box.addEventListener('focusout', e => {
    if (e.target.dataset.key !== 'amount') return;
    const n = cents(e.target.value.trim());
    if (n > 0n && n <= 10000000n) e.target.value = money(n).split(' ')[0];
  });
  box.addEventListener('input', update);
  box.addEventListener('change', update);
  append();
  return { collect, fill, errors, loadLinks, revealError };
}
