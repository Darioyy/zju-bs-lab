// 十进制字符串直接转整数分。即使行金额超预算也能准确显示。
export function cents(value) {
  if (!/^\d{1,10}(\.\d{1,2})?$/.test(value)) return 0n;
  const [whole, fraction = ''] = value.split('.');
  return BigInt(whole + fraction.padEnd(2, '0'));
}

export function money(n) {
  return (n / 100n) + '.' + String(n % 100n).padStart(2, '0') + ' 元';
}
