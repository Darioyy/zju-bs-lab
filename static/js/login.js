const form = document.getElementById('login-form');

// 登录后跳到哪里。只跳回本站的页面，不检查的话，别人可以发一个 login.html?next=https://坏网站 的链接。
// 不能只看是不是以 / 开头：浏览器把 /\坏网站 当成 //坏网站，也是外站。所以按浏览器的规则解析，再比较 origin
// 比较通过后跳完整地址，不只取路径：/.//坏网站 规范化后路径是 //坏网站，单独拿出来又成了外站
function nextPage() {
  const next = new URLSearchParams(location.search).get('next');
  if (next) {
    try {
      const url = new URL(next, location.origin);
      if (url.origin === location.origin) return url.href;
    } catch (e) {
      // 不是合法的地址，当作没有
    }
  }
  return 'index.html';
}

form.addEventListener('submit', async (event) => {
  event.preventDefault();
  const button = form.querySelector('button');
  button.disabled = true;
  hideMessage();
  try {
    await api('POST', '/login', {
      username: form.username.value.trim(),
      password: form.password.value,
    });
    accountChannel?.postMessage('changed');
    location.href = nextPage();
  } catch (err) {
    // 登录页统一提示，不区分账号状态。限流等其他错误保留原提示。
    showMessage(err.status === 401 ? '登录失败，请核对用户名和密码。' : err.message);
    button.disabled = false;
  }
});
