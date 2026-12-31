const KINDS = { text: '单行文本', textarea: '多行文本', number: '金额', date: '日期', choice: '单选', file: '附件' };
const option = (value, name) => el('option', { value }, name);
const input = (value = '', attrs = {}) => el('input', { value, required: true, maxlength: 60, ...attrs });
const control = (label, node) => el('label', {}, label, node);
const button = (text, onclick) => el('button', { type: 'button', class: 'link', onclick }, text);

// 字段顺序也决定哪些条件可引用。删除或改名后保留失效提示，不静默取消必填规则。
function fieldRow(field = {}) {
  const label = input(field.label);
  const key = input(field.key, { maxlength: 32, pattern: '[a-z][a-z0-9_]{0,31}', placeholder: '如 seal' });
  const kind = el('select', {}, Object.entries(KINDS).map(([v, name]) => option(v, name)));
  kind.value = field.kind || 'text';
  const options = input(field.options?.join('，'), { maxlength: 1900, placeholder: '用逗号分隔' });
  const limit = input(field.limit ?? '', { type: 'number', min: 1, max: 2000, required: false, placeholder: '默认 2000' });
  const choices = control('选项', options);
  const length = control('字数上限', limit);
  const condition = el('select', {});
  const initial = field.required_if ? JSON.stringify(field.required_if) : field.required ? 'always' : 'never';
  const element = el('div', { class: 'template-row' },
    control('字段名称', label), control('标识', key), control('类型', kind),
    choices, length, control('何时必填', condition));

  function refresh(previous) {
    choices.hidden = options.disabled = kind.value !== 'choice';
    length.hidden = limit.disabled = !['text', 'textarea'].includes(kind.value);
    const selected = condition.value || initial;
    condition.replaceChildren(option('never', '选填'), option('always', '始终必填'));
    for (const f of previous) {
      if (f.kind !== 'choice' || !f.key) continue;
      for (const value of f.options) {
        condition.append(option(JSON.stringify({ key: f.key, equals: value }), (f.label || f.key) + '选“' + value + '”'));
      }
    }
    condition.value = selected;
    if (!condition.value) {
      condition.append(option(selected, '原条件失效，请重选'));
      condition.value = selected;
    }
  }

  function read() {
    const required = condition.value === 'always';
    return {
      key: key.value.trim(), label: label.value.trim(), kind: kind.value, required,
      required_if: !required && condition.value !== 'never' ? JSON.parse(condition.value) : null,
      options: options.disabled ? [] : options.value.split(/[,，]/).map((v) => v.trim()).filter(Boolean),
      limit: limit.disabled || !limit.value ? null : Number(limit.value),
    };
  }
  return { element, refresh, read };
}

function nodeRow(users, node = {}) {
  const name = input(node.name);
  const person = el('select', { required: true }, option('', '请选择'), option('manager', '申请部门负责人'),
    users.filter((u) => u.is_active && u.role !== 'admin').map((u) =>
      option(u.id, u.display_name + '（' + u.username + '）')));
  person.value = node.user_id || node.rule || '';
  const element = el('div', { class: 'template-row' }, control('节点名称', name), control('审批人', person));
  function read() {
    return { name: name.value.trim(), rule: person.value === 'manager' ? 'manager' : 'user',
      user_id: person.value === 'manager' ? null : Number(person.value) };
  }
  return { element, read };
}

export function templateManager(done) {
  const byId = (id) => document.getElementById(id);
  const section = byId('templates');
  const form = byId('template-form');
  const list = byId('template-list');
  const error = byId('template-error');
  const path = '/admin/templates';
  let departments, users, editing, fields, nodes;

  function refreshFields() {
    const previous = [];
    for (const row of fields) {
      row.refresh(previous);
      previous.push(row.read());
    }
  }

  function draw() {
    function rows(items, target, minimum) {
      target.replaceChildren(...items.map((row, i) => {
        const move = (pos) => {
          items.splice(i, 1);
          if (pos !== null) items.splice(pos, 0, row);
          draw();
          items[pos ?? Math.min(i, items.length - 1)].element.querySelector('input').focus();
        };
        row.element.querySelector('.row-actions')?.remove();
        row.element.append(el('div', { class: 'row-actions' },
          i > 0 && button('上移', () => move(i - 1)),
          i < items.length - 1 && button('下移', () => move(i + 1)),
          items.length > minimum && button('移除', () => move(null))));
        return row.element;
      }));
    }
    rows(fields, byId('template-fields'), 1);
    rows(nodes, byId('template-nodes'), 2);
    refreshFields();
    byId('add-field').disabled = fields.length >= 40;
    byId('add-node').disabled = nodes.length >= 10;
  }

  function edit(t) {
    editing = t;
    error.textContent = '';
    byId('template-heading').textContent = t ? '编辑 ' + t.name + ' · v' + t.revision : '新建模板';
    byId('publish-template').textContent = t ? '发布 v' + (t.revision + 1) : '发布并启用';
    const f = form.elements;
    f.name.value = t?.name || '';
    f.description.value = t?.description || '';
    f.department_id.replaceChildren(option('', '请选择'), ...departments.map((d) => option(d.id, d.name)));
    f.department_id.value = t?.department_id || '';
    fields = (t?.fields || [{}]).map(fieldRow);
    nodes = (t?.nodes || [{ rule: 'manager' }, {}]).map((n) => nodeRow(users, n));
    draw();
    form.hidden = false;
    list.hidden = byId('template-new').hidden = true;
    f.name.focus();
  }

  function close() {
    form.hidden = true;
    list.hidden = byId('template-new').hidden = false;
  }

  async function publish(event) {
    event.preventDefault();
    const f = form.elements;
    const data = { name: f.name.value, description: f.description.value, department_id: Number(f.department_id.value),
      fields: fields.map((row) => row.read()), nodes: nodes.map((row) => row.read()) };
    if (editing) data.version = editing.version;
    form.inert = true;
    error.textContent = '';
    try {
      await api(editing ? 'PUT' : 'POST', editing ? path + '/' + editing.id : path, data);
      close();
      await done(editing?.enabled === false ? '已发布新版本，模板仍停用' : '模板已发布');
    } catch (err) {
      if (err.status !== 422) return showError(err);
      const [key, message] = Object.entries(err.fields)[0];
      const [group, i] = key.split('.');
      const row = { fields, nodes }[group]?.[i];
      const prefix = group === 'fields' ? '字段' : '节点';
      error.textContent = (row ? '第 ' + (Number(i) + 1) + ' 个' + prefix + ' · ' : '') + message;
      error.scrollIntoView({ block: 'nearest' });
    } finally {
      form.inert = false;
    }
  }

  async function toggle(t) {
    if (t.enabled && !await confirmAction('停用“' + t.name + '”？暂停新申请和草稿提交，已提交的申请继续审批。')) return;
    list.inert = true;
    try {
      await api('PUT', path + '/' + t.id + '/status', { version: t.version, enabled: !t.enabled });
      await done(t.enabled ? '模板已停用' : '模板已启用');
    } catch (err) {
      if (err.status === 422) showMessage(Object.values(err.fields).join('。'));
      else showError(err);
    } finally {
      list.inert = false;
    }
  }

  function render(templates, depts, accounts) {
    departments = depts;
    users = accounts;
    section.hidden = false;
    list.replaceChildren(...templates.map((t) => el('div', { class: 'template-summary' },
      el('strong', {}, t.name + ' · v' + t.revision),
      el('span', { class: 'muted' }, departments.find((d) => d.id === t.department_id).name +
        ' · ' + t.nodes.length + ' 级 · ' + (t.enabled ? '已启用' : '已停用')),
      button('编辑', () => edit(t)), button(t.enabled ? '停用' : '启用', () => toggle(t)))));
    if (!templates.length) list.append(el('span', { class: 'muted' }, '还没有流程模板'));
  }

  byId('template-new').onclick = () => edit(null);
  byId('cancel-template').onclick = close;
  byId('add-field').onclick = () => { fields.push(fieldRow()); draw(); fields.at(-1).element.querySelector('input').focus(); };
  byId('add-node').onclick = () => { nodes.push(nodeRow(users)); draw(); nodes.at(-1).element.querySelector('input').focus(); };
  byId('template-fields').addEventListener('change', refreshFields);
  form.addEventListener('submit', publish);
  return { render };
}
