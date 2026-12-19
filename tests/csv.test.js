const test = require('node:test');
const assert = require('node:assert/strict');
const csvText = require('../site/csv.js');

test('UTF-8 BOM, line endings and quoting survive Korean names and embedded data', () => {
  assert.equal(csvText(['이름', '지표'], [['가,나', '1"'], ['두\n줄','한글']]),
    '\ufeff이름,지표\r\n"가,나","1"""\r\n"두\n줄",한글');
});

test('preserve large KRW integers, fractional values, zeros and missing data', () => {
  assert.equal(csvText(['금액'], [[300870903000001], [-120], [0.00000011], [0], [null], [NaN], [Infinity]]),
    '\ufeff금액\r\n300870903000001\r\n-120\r\n1.1e-7\r\n0\r\n\r\n\r\n');
});

test('formula-like titles, whitespace and invisible prefixes stay text', () => {
  for (const value of ['=1', '   +1', '\t@1', ' -0', '\u200b＝2', '\ufeff+1', '－1']) {
    assert.equal(csvText([value], [[value]]), "\ufeff'" + value + "\r\n'" + value);
  }
  assert.equal(csvText(['손실'], [['-30'], [-30]]), "\ufeff손실\r\n'-30\r\n-30");
});
