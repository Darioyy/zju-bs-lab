// 十进制字符串直接转整数分。即使行金额超预算也能准确显示。
function cents(value) {
  if (!/^\d{1,10}(\.\d{1,2})?$/.test(value)) return 0n;
  const [whole, fraction = ''] = value.split('.');
  return BigInt(whole + fraction.padEnd(2, '0'));
}

function money(n) {
  return (n / 100n) + '.' + String(n % 100n).padStart(2, '0') + ' 元';
}

function subtotal(item) {
  return /^\d{1,6}$/.test(item.quantity) ? BigInt(item.quantity) * cents(item.unit_price) : 0n;
}

export function purchaseEditor(form, files) {
  const root = form.querySelector('#purchase-fields');
  const field = (name) => form.elements['purchase.' + name];
  const items = root.querySelector('#purchase-items');
  const quotes = root.querySelector('#purchase-quotes');
  const head = ['arrival_date', 'reason', 'budget', 'choice_reason', 'notes', 'single_reason'];
  const row = (...children) => el('div', { class: 'row' }, children);
  const rows = (box) => Array.from(box.children);
  const control = (card, key) => card.querySelector('[data-key="' + key + '"]');

  function input(key, label, attrs = {}, tag = 'input') {
    return el('div', { class: 'field' },
      el('label', {}, label),
      el(tag, { 'data-key': key, ...attrs }),
      el('div', { class: 'error-text' }));
  }

  function refreshFiles(select, key) {
    select.replaceChildren(el('option', { value: '' }, '未关联'),
      ...files.choices().map((f) => el('option', { value: f.key }, f.label)));
    select.value = key || '';
    if (select.selectedIndex < 0) select.value = '';
  }

  form.addEventListener('fileschanged', (event) => {
    for (const card of rows(quotes)) {
      const select = control(card, 'attachment_id');
      refreshFiles(select, event.detail.get(select.value) || select.value);
    }
  });

  function renumber(box, start = 0) {
    const item = box === items;
    rows(box).forEach((card, index) => {
      if (index < start) return;
      const title = (item ? '明细 ' : '报价 ') + (index + 1);
      card.querySelector('strong').textContent = title;
      card.querySelector('button').setAttribute('aria-label', '删除' + title);
      for (const node of card.querySelectorAll('[data-key]')) {
        node.name = ['purchase', item ? 'items' : 'quotes', index, node.dataset.key].join('.');
        node.id = node.name.replaceAll('.', '-');
        node.previousElementSibling.htmlFor = node.id;
        node.nextElementSibling.dataset.error = node.name;
        node.nextElementSibling.id = node.id + '-error';
        if (node.hasAttribute('aria-invalid')) node.setAttribute('aria-describedby', node.id + '-error');
      }
    });
  }

  function append(box, data = {}) {
    const item = box === items;
    const card = el('section', { class: 'purchase-row' });
    const remove = el('button', { type: 'button', class: 'link danger', onclick: () => {
      if (!confirm('确定删除这条' + (item ? '明细？' : '报价？已选文件仍在下方附件中。'))) return;
      card.remove();
      renumber(box);
      update();
      root.querySelector(item ? '#add-item' : '#add-quote').focus();
    } }, '删除');
    card.append(el('div', { class: 'toolbar' }, el('strong'), remove));
    const price = { inputmode: 'decimal', maxlength: 13 };
    if (item) {
      card.append(
        row(input('name', '物品或服务名称', { maxlength: 100 }), input('spec', '规格', { maxlength: 100 })),
        row(input('quantity', '数量', { inputmode: 'numeric', maxlength: 6 }),
          input('unit', '单位', { maxlength: 20 }), input('unit_price', '预计单价（元）', price)),
        el('output'));
    } else {
      const file = el('input', { type: 'file', accept: '.png,.jpg,.jpeg,.pdf', onchange: () => {
        if (file.files.length) control(card, 'attachment_id').value = files.add(file.files[0]);
        file.value = '';
      } });
      card.append(
        row(input('supplier', '供应商名称', { maxlength: 100 }), input('quoted_on', '报价日期', { type: 'date' }),
          input('amount', '报价金额（元）', price)),
        row(input('basis', '报价依据', { maxlength: 500, placeholder: '如电话询价、门店报价' }),
          input('attachment_id', '关联本单附件', {}, 'select')),
        el('label', { class: 'upload-quote' }, '上传并关联报价或截图', file),
        el('div', { class: 'buttons' },
          el('label', {}, el('input', { type: 'radio', name: 'chosen', checked: data.selected }), '拟选供应商'),
          el('label', {}, el('input', { type: 'checkbox', checked: data.online || !!data.url }), '线上购买')),
        input('url', '购买链接', { type: 'url', maxlength: 2048, placeholder: 'https://' }));
      refreshFiles(control(card, 'attachment_id'), data.attachment_id);
    }
    for (const node of card.querySelectorAll('input[data-key]')) node.value = data[node.dataset.key] ?? '';
    box.append(card);
    renumber(box, box.childElementCount - 1);
    return card;
  }

  function read(card) {
    const inputs = Array.from(card.querySelectorAll('[data-key]'));
    return Object.fromEntries(inputs.map((node) => [node.dataset.key, node.value.trim()]));
  }

  function collect() {
    const result = Object.fromEntries(head.map((k) => [k, field(k).value.trim()]));
    result.items = rows(items).map((card) => {
      const i = read(card);
      return { ...i, quantity: Number(i.quantity) };
    });
    result.quotes = rows(quotes).map((card) => {
      const q = read(card);
      const online = card.querySelector('[type=checkbox]').checked;
      return { ...q, selected: card.querySelector('[type=radio]').checked,
        online, url: online ? q.url : '', attachment_id: Number(q.attachment_id) || null };
    });
    if (result.quotes.length !== 1) result.single_reason = '';
    return result;
  }

  function update() {
    let total = 0n;
    let complete = items.childElementCount > 0;
    for (const card of rows(items)) {
      const value = subtotal(read(card));
      card.querySelector('output').textContent = '小计 ' + (value ? money(value) : '待填写');
      total += value;
      if (!value) complete = false;
    }
    root.querySelector('#purchase-total').textContent =
      '预计采购总额 ' + (complete ? money(total) : '待填写');
    let chosen = 0n;
    const prices = [];
    for (const card of rows(quotes)) {
      const amount = cents(control(card, 'amount').value.trim());
      if (amount) prices.push(amount);
      if (card.querySelector('[type=radio]').checked) chosen = amount;
      control(card, 'url').parentElement.hidden = !card.querySelector('[type=checkbox]').checked;
    }
    root.querySelector('#single-source').hidden = quotes.childElementCount !== 1;
    root.querySelector('#choice-label').textContent =
      prices.some((n) => n < chosen) ? '选择理由（未选最低价，请说明原因）' : '选择理由';
  }

  function errors(p, submit) {
    const messages = {};
    function fail(key, text) { messages['purchase.' + key] = text; }
    const priceHint = '请输入正金额，整数最多 10 位，小数最多 2 位';
    if (!p.arrival_date) fail('arrival_date', '请选择到货日期');
    if (!p.reason) fail('reason', '请填写采购原因与用途');
    if (!cents(p.budget)) fail('budget', priceHint);
    if (!p.items.length || p.items.length > 100) fail('items', '请添加 1 至 100 条明细');
    let total = 0n;
    rows(items).forEach((card, i) => {
      const item = read(card);
      const prefix = 'items.' + i + '.';
      for (const k of ['name', 'spec', 'unit']) if (!item[k]) fail(prefix + k, '必填');
      if (!/^\d{1,6}$/.test(item.quantity) || !Number(item.quantity)) fail(prefix + 'quantity', '请填 1 至 999999 的整数');
      if (!cents(item.unit_price)) fail(prefix + 'unit_price', priceHint);
      total += subtotal(item);
    });
    if (p.quotes.length > 20) fail('quotes', '最多 20 家报价');
    const seen = new Set();
    p.quotes.forEach((q, i) => {
      const prefix = 'quotes.' + i + '.';
      const key = q.supplier.normalize('NFKC').toLowerCase().replace(/\s/g, '');
      if (!key) fail(prefix + 'supplier', '请填写供应商名称');
      else if (submit && seen.has(key)) fail(prefix + 'supplier', '供应商重复');
      seen.add(key);
      if (!q.quoted_on) fail(prefix + 'quoted_on', '请选择报价日期');
      if (!cents(q.amount)) fail(prefix + 'amount', priceHint);
      if (q.url && (!/^https?:\/\/[^/\s]/i.test(q.url) || /[\s\\]/.test(q.url) || !URL.canParse(q.url))) {
        fail(prefix + 'url', '请填写完整的 HTTP 或 HTTPS 链接');
      }
      if (!submit) return;
      const selected = control(quotes.children[i], 'attachment_id').value;
      if (q.online) {
        if (!q.url) fail(prefix + 'url', '网购请填写购买链接');
        if (!files.choices().some((f) => f.key === selected && f.image)) {
          fail(prefix + 'attachment_id', '网购请关联 PNG 或 JPEG 截图');
        }
      } else if (!q.basis && !selected) fail(prefix + 'basis', '请填写报价依据或关联附件');
    });
    if (submit) {
      const chosen = p.quotes.find((q) => q.selected);
      if (!chosen) fail('quotes', '请提供报价并选择一家拟选供应商');
      if (p.quotes.length === 1 && !p.single_reason) fail('single_reason', '请补充第二家报价或填写单一来源说明');
      if (!p.choice_reason) fail('choice_reason', '请填写选择理由');
      if (cents(p.budget) && (total > cents(p.budget) || (chosen && cents(chosen.amount) > cents(p.budget)))) {
        fail('budget', '预计总额和拟选报价均不可超过预算上限');
      }
    }
    return messages;
  }

  function fill(data) {
    for (const k of head) field(k).value = data[k] || '';
    items.replaceChildren();
    quotes.replaceChildren();
    for (const item of data.items) append(items, item);
    for (const quote of data.quotes) append(quotes, quote);
    update();
  }

  for (const [button, box] of [['#add-item', items], ['#add-quote', quotes]]) {
    root.querySelector(button).addEventListener('click', () => {
      const card = append(box);
      update();
      card.querySelector('input').focus();
    });
  }
  root.addEventListener('input', update);
  fill({ items: [{}], quotes: [{}, {}] });
  return { collect, fill, errors };
}
