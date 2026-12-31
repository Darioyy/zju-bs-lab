// 在窄屏 Chromium 中，系统日期弹窗可能脱离设备预览的缩放。
// 只接管弹窗，保留原 input、手动键入、表单校验以及现有的 input/change 联动。
const compact = matchMedia('(max-width: 860px), (pointer: coarse)');
const pad = n => String(n).padStart(2, '0');
const iso = d => [String(d.getFullYear()).padStart(4, '0'), pad(d.getMonth() + 1), pad(d.getDate())].join('-');
const button = (text, onclick, attrs) => el('button', { type: 'button', onclick, ...attrs }, text);

function openCalendar(input) {
  const today = new Date();
  const timed = input.type === 'datetime-local';
  const [value, time] = input.value.split('T');
  // 以本地中午计算日期，避免按 UTC 解析日期字符串引起跨日。
  const cursor = new Date((value || iso(today)) + 'T12:00');
  const dialog = el('dialog', { class: 'calendar', 'aria-label': timed ? '选择日期与时间' : '选择日期' });
  const month = el('strong', { 'aria-live': 'polite' });
  const days = el('div', { class: 'days' });
  const clock = (name, count, value) => {
    const select = el('select', { 'aria-label': name },
      Array.from({ length: count }, (_, n) => el('option', { value: pad(n) }, pad(n))));
    select.value = value || '00';
    return select;
  };
  const hour = timed && clock('小时', 24, time?.slice(0, 2));
  const minute = timed && clock('分钟', 60, time?.slice(3, 5));

  function finish(next) {
    dialog.close();
    if (next === input.value) return;
    input.value = next;
    for (const type of ['input', 'change']) input.dispatchEvent(new Event(type, { bubbles: true }));
  }

  function draw() {
    const y = cursor.getFullYear(), m = cursor.getMonth(), day = cursor.getDate();
    month.textContent = y + ' 年 ' + (m + 1) + ' 月';
    const start = new Date(cursor);
    start.setDate(1);
    const offset = (start.getDay() + 6) % 7;
    start.setMonth(m + 1, 0);
    const cells = Array.from({ length: offset }, () => el('span'));
    for (let i = 1; i <= start.getDate(); i++) {
      const date = new Date(cursor);
      date.setDate(i);
      const key = iso(date);
      cells.push(button(i, () => {
        cursor.setDate(i);
        if (timed) draw();
        else finish(key);
      }, { 'aria-label': key, 'aria-pressed': String(i === day),
        'aria-current': key === iso(today) ? 'date' : null, tabindex: i === day ? 0 : -1 }));
    }
    days.replaceChildren(...cells);
    if (dialog.open) days.querySelector('[tabindex="0"]').focus();
  }

  function move(delta) {
    const day = cursor.getDate();
    cursor.setMonth(cursor.getMonth() + delta + 1, 0);
    cursor.setDate(Math.min(day, cursor.getDate()));
    draw();
  }

  days.addEventListener('keydown', e => {
    const delta = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 }[e.key];
    if (!delta) return;
    e.preventDefault();
    cursor.setDate(cursor.getDate() + delta);
    draw();
  });
  dialog.append(
    el('div', { class: 'buttons' }, button('‹', () => move(-1), { 'aria-label': '上个月' }), month,
      button('›', () => move(1), { 'aria-label': '下个月' })),
    el('div', { class: 'week', 'aria-hidden': 'true' }, [...'一二三四五六日'].map(d => el('span', {}, d))),
    days);
  if (timed) dialog.append(el('div', { class: 'buttons' }, '时间', hour, '时', minute, '分'));
  dialog.append(el('div', { class: 'buttons' },
    button('清除', () => finish(''), { class: 'link' }),
    button('取消', () => dialog.close()),
    timed && button('确定', () => finish(iso(cursor) + 'T' + hour.value + ':' + minute.value), { class: 'primary' })));
  dialog.addEventListener('close', () => dialog.remove(), { once: true });
  draw();
  document.body.append(dialog);
  dialog.showModal();
  days.querySelector('[tabindex="0"]').focus();
}

function pick(event) {
  const input = event.target;
  if (!compact.matches || event.defaultPrevented ||
      !input.matches('input[type=date],input[type=datetime-local]') || input.disabled || input.readOnly) return;
  event.preventDefault();
  input.focus({ preventScroll: true });
  openCalendar(input);
}

if (CSS.supports('appearance: base-select') && CSS.supports('selector(input::-webkit-calendar-picker-indicator)')) {
  document.documentElement.classList.add('has-calendar');
  document.addEventListener('click', pick);
  document.addEventListener('keydown', e => {
    if (e.key === 'F4' || (e.altKey && e.key === 'ArrowDown')) pick(e);
  });
}
