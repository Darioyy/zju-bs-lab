// 本地待上传的文件与已保存的附件分开，链接只指向受权限检查的接口。
export function fileList(rid, files, remove) {
  return el('div', {}, files.map((f) => {
    const path = `/api/requests/${rid}/attachments/${f.id}`;
    const info = f.id ? `${f.uploader_name} · ${formatTime(f.uploaded_at)}` : '待上传';
    return el('div', { class: 'file-row' },
      el('div', {}, f.filename || f.name,
        el('small', { class: 'muted' }, `${Math.ceil(f.size / 1024)} KiB · ${info}`)),
      f.id && el('a', { href: path + '/preview', target: '_blank', rel: 'noopener' }, '预览'),
      f.id && el('a', { href: path + '/download', download: f.filename }, '下载'),
      remove && el('button', { type: 'button', onclick: () => remove(f) }, '移除'));
  }));
}

export function fileEditor(form) {
  const input = form.elements.attachments;
  const box = form.querySelector('#files');
  const progress = form.querySelector('#upload-progress');
  let rid;
  let files = [];
  const deleted = new Set();
  // 本地文件在上传前没有数据库编号。用独立键保存行内选择，同名文件也能区分。
  const keys = new WeakMap();
  let serial = 0;
  function key(f) {
    if (f.id) return String(f.id);
    if (!keys.has(f)) keys.set(f, 'local-' + ++serial);
    return keys.get(f);
  }

  function add(file) {
    files.push(file);
    render();
    return key(file);
  }

  function choices() {
    return files.map((f, i) => ({
      key: key(f), label: (i + 1) + ' · ' + (f.filename || f.name),
      image: f.id ? f.media_type.startsWith('image/') : /\.(png|jpe?g)$/i.test(f.name),
    }));
  }

  function error() {
    if (files.length > 10) return '最多 10 个附件';
    if (files.some((f) => !f.size || f.size > 10 * 1024 ** 2)) return '单个文件不能为空或超过 10 MiB';
    if (files.reduce((n, f) => n + f.size, 0) > 30 * 1024 ** 2) return '附件合计不能超过 30 MiB';
    if (files.some((f) => !/\.(jpe?g|png|pdf)$/i.test(f.filename || f.name))) return '仅支持 JPEG、PNG 和 PDF';
    return '';
  }

  function render(uploaded = new Map()) {
    form.querySelector('#file-count').textContent = '（' + files.length + '）';
    if (error()) form.querySelector('#attachment-panel').open = true;
    box.replaceChildren(fileList(rid, files, async (f) => {
      if (f.id) {
        if (!await confirmAction('保存时移除“' + f.filename + '”？')) return;
        deleted.add(f.id);
      }
      files = files.filter((item) => item !== f);
      progress.textContent = '';
      render();
    }));
    form.querySelector('[data-error="attachments"]').textContent = error();
    form.dispatchEvent(new CustomEvent('fileschanged', { detail: uploaded }));
  }

  input.addEventListener('change', () => {
    files.push(...input.files);
    input.value = '';
    render();
  });

  function fill(detail) {
    rid = detail.id;
    files = detail.attachments;
    render();
  }

  async function save(detail, onVersion) {
    rid = detail.id;
    const path = `/requests/${rid}/attachments`;
    const pending = files.filter((f) => !f.id);
    const uploaded = new Map();
    try {
      for (const id of deleted) {
        detail = await api('DELETE', `${path}/${id}?version=${detail.version}`);
        onVersion(detail.version);
        deleted.delete(id);
      }
      while (pending.length) {
        progress.textContent = '正在上传 ' + pending[0].name;
        const old = new Set(detail.attachments.map((f) => f.id));
        detail = await api('POST', `${path}?version=${detail.version}`, pending[0]);
        onVersion(detail.version);
        uploaded.set(key(pending[0]), key(detail.attachments.find((f) => !old.has(f.id))));
        pending.shift();
      }
      progress.textContent = '';
    } catch (err) {
      progress.textContent = '附件未全部保存，未提交审批。请检查列表，版本冲突时请刷新。';
      throw err;
    } finally {
      files = [...detail.attachments.filter((f) => !deleted.has(f.id)), ...pending];
      render(uploaded);
      for (const button of box.querySelectorAll('button')) button.disabled = true;
    }
  }

  return { error, fill, save, add, choices };
}
