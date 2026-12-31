import { requestList } from './query.js';

export default function mount(params) {
  return requestList(params, 'mine', '还没有申请');
}
