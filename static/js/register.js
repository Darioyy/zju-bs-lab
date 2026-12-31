const form = document.getElementById('register-form');
api('GET', '/register/departments').then((departments) => {
  for (const d of departments) form.elements.department_id.append(new Option(d.name, d.id));
}).catch(showError);

form.addEventListener('submit', async (event) => {
  event.preventDefault();
  const data = Object.fromEntries(new FormData(form));
  data.display_name = data.display_name.trim();
  data.department_id = Number(data.department_id);
  const errors = {};
  if (!data.display_name) errors.display_name = '请填写姓名';
  if (!/^[^\s@]+@[^\s@.]+(\.[^\s@.]+)+$/.test(data.email)) errors.email = '请填写完整邮箱';
  if ([...data.password].length < 8) errors.password = '至少 8 个字符';
  showFieldErrors(form, errors);
  if (Object.keys(errors).length) return;
  const button = form.querySelector('button');
  button.disabled = true;
  try {
    await api('POST', '/register', data);
    form.reset();
    form.hidden = true;
    document.querySelector('.subtitle').textContent = '注册申请已提交，请等待管理员确认部门。';
    document.querySelector('.subtitle').setAttribute('role', 'status');
    hideMessage();
  } catch (err) {
    showFieldErrors(form, err.fields || {});
    showError(err);
  } finally {
    button.disabled = false;
  }
});
