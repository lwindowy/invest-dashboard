// All files share one Excel-compatible encoder. Keep numbers numeric, including losses.
function csvText(head, rows) {
  function cell(value) {
    if (value == null) return '';
    if (typeof value === 'number') return Number.isFinite(value) ? String(value) : '';
    let text = String(value);
    // Some spreadsheet readers trim leading whitespace or ignore zero-width characters.
    if (/^[\s\u0000-\u001f\u200b-\u200f\u2060]*[=+@\-＝＋＠－]/u.test(text)) text = "'" + text;
    return /[",\r\n]/.test(text) ? '"' + text.replace(/"/g, '""') + '"' : text;
  }
  return '\ufeff' + [head, ...rows].map(row => row.map(cell).join(',')).join('\r\n');
}
if (typeof module !== 'undefined') module.exports = csvText;
