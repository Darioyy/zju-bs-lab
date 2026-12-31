// 仅接管本站工作区页面。登录、退出、外部链接及新标签页仍走浏览器原生导航。
const pages = new Set(['index', 'todo', 'form', 'detail', 'admin', 'password', 'notifications', 'statistics']);
let navigation;
let renderedUrl = location.href;
import('./calendar.js').catch(() => { /* 加载失败时保留系统日期框。 */ });

function pageName(url) {
  const path = url.pathname === '/' ? '/index.html' : url.pathname;
  const name = /^\/([a-z]+)\.html$/.exec(path)?.[1];
  return url.origin === location.origin && !url.hash && pages.has(name) ? name : null;
}

async function navigateTo(href, mode = 'push') {
  const url = new URL(href, location.href);
  const name = pageName(url);
  if (!name) {
    location.assign(url);
    return;
  }
  navigation?.abort();
  const current = new AbortController();
  navigation = current;
  const { signal } = current;
  const loading = setTimeout(() => document.body.setAttribute('aria-busy', 'true'), 180);
  try {
    const [module, html] = await Promise.all([
      import('./' + name + '.js'),
      mode === 'initial' ? null : fetch(url, { signal }).then((res) => {
        if (!res.ok) throw new Error('页面暂不可用');
        return res.text();
      }),
    ]);
    const page = html && new DOMParser().parseFromString(html, 'text/html');
    if (page && !page.querySelector('main')) throw new Error('页面加载不完整');
    const render = async () => {
      if (signal.aborted) return;
      pageRequests.abort();
      pageRequests = new AbortController();
      clearTimeout(messageTimer);
      if (mode === 'push') {
        const from = location.pathname + location.search;
        const list = document.querySelector('.inbox') ? from : history.state?.list;
        history.pushState(['detail', 'form'].includes(name) ? { list } : null, '', url);
      }
      renderedUrl = url.href;
      if (page) {
        document.querySelector('#rail:popover-open')?.hidePopover();
        document.querySelectorAll('dialog[open]').forEach(dialog => dialog.close());
        document.title = page.title;
        document.querySelector('main').replaceWith(page.querySelector('main'));
        window.scrollTo(0, 0);
      }
      await module.default(url.searchParams);
      if (signal.aborted || !page) return;
      const main = document.querySelector('main');
      main.tabIndex = -1;
      main.focus({ preventScroll: true });
    };
    if (page && document.startViewTransition && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
      const transition = document.startViewTransition(render);
      // 旋转屏幕或调整窗口时旧画面已不再适用，直接展示新页面。
      const { innerWidth, innerHeight } = window;
      const resized = () => innerWidth !== window.innerWidth || innerHeight !== window.innerHeight;
      transition.ready.catch(err => {
        if (err.name === 'InvalidStateError' && resized()) return;
        if (err.name !== 'AbortError') console.error(err);
      });
      // 慢网时及时展示加载状态，避免长时间停在上一页。
      const timer = setTimeout(() => transition.skipTransition(), 280);
      try {
        await transition.updateCallbackDone;
      } finally {
        clearTimeout(timer);
      }
    } else {
      await render();
    }
  } catch (err) {
    if (signal.aborted) return;
    if (mode === 'pop' && location.href !== renderedUrl) location.reload();
    else showError(err);
  } finally {
    clearTimeout(loading);
    if (!signal.aborted) document.body.removeAttribute('aria-busy');
  }
}

document.addEventListener('click', (event) => {
  const link = event.target.closest('a[href]');
  if (!link || link.target || link.hasAttribute('download') || event.defaultPrevented ||
      event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
  if (!pageName(new URL(link.href))) return;
  event.preventDefault();
  navigateTo(link.href);
});
window.addEventListener('popstate', () => navigateTo(location.href, 'pop'));
window.addEventListener('pageshow', (event) => {
  if (event.persisted) location.reload();
});
navigateTo(location.href, 'initial');
