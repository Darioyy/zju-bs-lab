import { requestView } from './summary.js';

export default function mount(params) {
  const requestId = params.get('id');
  const box = document.getElementById('detail');
  let current = null; // 当前显示的单据，操作时要用它的 version

  // 按后端给的 actions 决定显示哪些按钮
  function actionArea(r) {
    const has = (action) => r.actions.includes(action);
    const parts = [];

    const buttons = el('div', { class: 'buttons' },
      has('submit') && el('button', { class: 'primary', onclick: () => act('submit') }, '提交审批'),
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
    box.replaceChildren(requestView(r, viewerId), ...actionArea(r));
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
    if (action === 'submit' && current.expense?.duplicate_attachment_ids.length) {
      confirmText = '有票据与其他报销单相同，确定继续提交？';
    }
    if (confirmText && !await confirmAction(confirmText)) return false;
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
    if (!await confirmAction('确定删除这张草稿？删除后不能恢复。')) return;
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
