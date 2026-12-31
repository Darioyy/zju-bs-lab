import { filters, queryError } from './query.js';

function total(counts) {
  return Object.values(counts).reduce((a, b) => a + b, 0);
}

function distribution(title, counts, labels) {
  const sum = total(counts);
  return el('section', {}, el('h2', {}, title),
    Object.entries(labels).map(([key, label]) => {
      const value = counts[key] || 0;
      return el('div', { class: 'distribution' },
        el('span', {}, label),
        el('progress', { value, max: sum || 1, 'aria-label': label, 'aria-valuetext': value + ' 件' }),
        el('span', {}, value));
    }));
}

function department(data) {
  const titles = { purchase: '采购预计总额', travel: '差旅预算', expense: '报销金额' };
  const statuses = { ...TEXT.status };
  delete statuses.draft;
  return el('section', { class: 'department-stats' },
    el('h2', {}, data.name + ' · 已提交 ' + total(data.types) + ' 件'),
    el('div', { class: 'charts' },
      distribution('按类型', data.types, TEXT.type),
      distribution('按当前状态', data.statuses, statuses)),
    el('h2', {}, '已通过金额（元）'),
    el('dl', { class: 'amounts' }, Object.entries(titles).map(([key, title]) =>
      el('div', {}, el('dt', {}, title), el('dd', {}, data.amounts[key])))),
    el('p', { class: 'query-note' }, '按提交日期统计当前已通过的申请。采购、差旅和报销可能关联，三项分列，不相加。'));
}

export default async function mount(params) {
  const loading = document.getElementById('loading');
  filters(params, true);
  try {
    await initPage();
    const data = await api('GET', '/statistics?' + params);
    const report = document.getElementById('report');
    report.append(
      el('h2', {}, '个人'),
      el('div', { class: 'personal-stats' },
        el('a', { href: 'index.html?' + params }, '我的申请 ' + total(data.mine) + ' 件'),
        el('a', { href: 'todo.html?' + params }, '待我审批 ' + data.todo + ' 件')),
      distribution('我的申请状态', data.mine, TEXT.status));
    if (data.department) report.append(department(data.department));
  } catch (err) {
    queryError(err);
  } finally {
    loading.hidden = true;
  }
}
