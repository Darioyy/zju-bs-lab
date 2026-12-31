import { requestList } from './query.js';

export default function mount(params) {
  return requestList(params, 'mine', (r) => {
    const href = 'detail.html?id=' + r.id;
    return linkRow(href, [
      '#' + r.id,
      TEXT.type[r.type],
      titleCell(r.title, href),
      [statusBadge(r.status), ' ', progressText(r)],
      formatTime(r.updated_at),
    ]);
  }, '还没有申请');
}
