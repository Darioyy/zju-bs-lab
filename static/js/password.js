export default function mount(params) {
  const form = document.getElementById('password-form');

  // 只在前端检查的：必填、两次输入一致。长度和原密码对不对由后端说了算
  function check(data) {
    const errors = {};
    if (!data.old_password) errors.old_password = '必填';
    if ([...data.new_password].length < 8) errors.new_password = '至少 8 个字符';
    if (data.confirm !== data.new_password) errors.confirm = '两次输入的新密码不一样';
    return errors;
  }

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    hideMessage();
    const data = {
      old_password: form.old_password.value,
      new_password: form.new_password.value,
      confirm: form.confirm.value,
    };
    const errors = check(data);
    showFieldErrors(form, errors);
    if (Object.keys(errors).length) return;

    const button = form.querySelector('button');
    button.disabled = true;
    try {
      await api('POST', '/me/password', { old_password: data.old_password, new_password: data.new_password });
      form.reset();
      showMessage('密码已修改。在其他地方登录的需要用新密码重新登录。', 'ok');
    } catch (err) {
      if (err.status === 422) showFieldErrors(form, err.fields);
      showError(err);
    } finally {
      button.disabled = false;
    }
  });

  return initPage().then((user) => {
    const profile = document.getElementById('profile');
    for (const [label, value] of Object.entries({
      姓名: user.display_name, 账号: user.username, 邮箱: user.email,
      部门: user.department_name, 角色: roleText(user),
    })) profile.append(el('dt', {}, label), el('dd', {}, value || '未设置'));
  }).catch(showError);
}
