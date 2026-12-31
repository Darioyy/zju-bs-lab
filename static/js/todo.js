import { requestList } from './query.js';

export default function mount(params) {
  // 待我审批：「待处理」是现在轮到我审的，「已处理」是我审过的。
  // 当前在哪一栏记在地址的 ?tab=done 里，从详情页返回时还停在原来那一栏。

  const EMPTY = { todo: '没有待你审批的单子', done: '还没有审批过单子' };

  const tabButtons = document.querySelectorAll('.tabs button');
  const tab = params.get('tab') === 'done' ? 'done' : 'todo';

  for (const b of tabButtons) {
    b.setAttribute('aria-pressed', String(b.dataset.tab === tab));
    b.addEventListener('click', () => {
      if (b.dataset.tab !== tab) navigateTo(tab === 'todo' ? 'todo.html?tab=done' : 'todo.html');
    });
  }
  return requestList(params, tab, EMPTY[tab]);
}
