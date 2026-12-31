// 模板和普通类型共用“类型”下拉框。草稿始终按自己的版本回填。
export function customEditor(form, files) {
  const select = form.elements.type;
  const box = form.querySelector('#custom-fields');
  const templates = new Map();
  const controls = new Map();
  let current;

  // 条件改变或补齐附件时立即移除不再适用的报错，保留其他字段的提示。
  function clearCorrected() {
    const remaining = errors(true);
    for (const { input } of controls.values()) {
      if (!input.classList.contains('invalid') || remaining[input.name]) continue;
      input.classList.remove('invalid');
      input.removeAttribute('aria-invalid');
      input.removeAttribute('aria-describedby');
      input.closest('.field').querySelector('.error-text').textContent = '';
    }
  }

  function add(template) {
    const key = 'custom-' + template.id;
    templates.set(key, template);
    select.append(el('option', { value: key }, template.name + ' · v' + template.revision));
    return key;
  }

  function updateFiles(uploaded = new Map()) {
    for (const { field, input } of controls.values()) {
      if (field.kind !== 'file') continue;
      const selected = uploaded.get(input.value) || input.value;
      input.replaceChildren(el('option', { value: '' }, '选择已有附件'),
        ...files.choices().map((f) => el('option', { value: f.key }, f.label)));
      input.value = selected;
    }
  }

  function required(field) {
    const cond = field.required_if;
    return field.required || Boolean(cond && controls.get(cond.key).input.value === cond.equals);
  }

  function markRequired() {
    for (const { field, input, label } of controls.values()) {
      input.required = required(field);
      label.textContent = field.label + (input.required ? ' *' : '（选填）');
    }
  }

  function row(field, value) {
    const name = 'custom.values.' + field.key;
    const label = el('label', { for: name });
    const attrs = { name, id: name };
    let input;
    if (field.kind === 'choice') {
      input = el('select', attrs, el('option', { value: '' }, '请选择'),
        field.options.map((v) => el('option', { value: v }, v)));
      input.onchange = () => { markRequired(); clearCorrected(); };
    } else if (field.kind === 'file') {
      input = el('select', attrs);
    } else if (field.kind === 'date') {
      input = el('input', { ...attrs, type: 'date' });
    } else if (field.kind === 'number') {
      input = el('input', { ...attrs, inputmode: 'decimal', placeholder: '非负金额，最多两位小数' });
    } else {
      input = el(field.kind === 'textarea' ? 'textarea' : 'input', { ...attrs, maxlength: field.limit || 2000 });
    }
    controls.set(field.key, { field, input, label });
    let upload;
    if (field.kind === 'file') {
      upload = el('input', { type: 'file', accept: '.jpg,.jpeg,.png,.pdf', 'aria-label': '上传' + field.label });
      upload.onchange = () => {
        if (upload.files.length) input.value = files.add(upload.files[0]);
        clearCorrected();
        upload.value = '';
      };
    } else {
      input.value = value ?? '';
    }
    return el('div', { class: 'field' }, label, input, upload, el('div', { class: 'error-text', 'data-error': name }));
  }

  function show(values = {}) {
    const template = templates.get(select.value);
    box.hidden = !template;
    if (!template || current === template) return;
    current = template;
    controls.clear();
    box.replaceChildren(el('p', { class: 'muted' }, template.description + '（* 为提交必填）'),
      ...template.fields.map((f) => row(f, Object.hasOwn(values, f.key) ? values[f.key] : '')),
      el('p', { class: 'muted' }, '审批顺序　' + template.nodes.map((n) => n.name).join(' → ')));
    updateFiles();
    for (const [key, { field, input }] of controls) {
      if (field.kind === 'file' && Object.hasOwn(values, key)) input.value = values[key];
    }
    markRequired();
  }

  function collect() {
    const values = {};
    for (const [key, { field, input }] of controls) {
      const value = input.value.trim();
      if (field.kind === 'file') {
        if (value && !value.startsWith('local-')) values[key] = Number(value);
      } else if (value) values[key] = value;
    }
    return { template_id: current.id, revision: current.revision, values };
  }

  function errors(submit) {
    const result = {};
    for (const { field, input } of controls.values()) {
      const value = input.value.trim();
      if (submit && required(field) && !value) result[input.name] = '必填';
      if (value && field.kind === 'number' && !/^\d{1,10}(\.\d{1,2})?$/.test(value)) {
        result[input.name] = '请填写非负金额，整数最多 10 位，最多两位小数';
      }
    }
    return result;
  }

  function fill(detail) {
    select.value = add({ ...detail.template, id: detail.template_id, revision: detail.revision });
    show(detail.values);
  }

  box.addEventListener('input', clearCorrected);
  form.addEventListener('fileschanged', (event) => updateFiles(event.detail));
  return { add, fill, show, collect, errors, active: () => templates.has(select.value) };
}
