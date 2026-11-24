// Known page furniture of the MCIT documents (headers, footers, running heads, page numbers).
// Used to highlight boilerplate in the chunk inspector and to measure "context noise" in the
// evaluation. The "Remove boilerplate" fix does NOT use this list, so the metric measures the fix.
const words = (sentence) => sentence.split(" ").map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("\\s+");
const BOILERPLATE = [
  /MCIT Consulting GmbH · [^·\n]+ · INTERN – VERTRAULICH/g,
  new RegExp(words("Dieses Dokument ist ausschließlich für den internen Gebrauch bestimmt."), "g"),
  new RegExp(words("Eine Weitergabe an"), "g"),
  new RegExp(words("Dritte ist nur mit schriftlicher Zustimmung der Geschäftsführung zulässig."), "g"),
  /Seite\s+\d+\s+von\s+\d+/g,
  /IT-Leitfaden – Export aus WikiPro 4\.2 – \d{2}\.\d{2}\.\d{4} \d{2}:\d{2}/g,
  // Would also match number ranges like "1 - 2 - 3"; acceptable for this corpus.
  /(?<=^|\s)- \d+ -(?=\s|$)/g,
];

function boilerplateRanges(text) {
  const ranges = [];
  for (const pattern of BOILERPLATE) {
    for (const m of text.matchAll(pattern)) ranges.push([m.index, m.index + m[0].length]);
  }
  ranges.sort((a, b) => a[0] - b[0]);
  const merged = [];
  for (const r of ranges) {
    const last = merged[merged.length - 1];
    if (last && r[0] <= last[1]) last[1] = Math.max(last[1], r[1]);
    else merged.push([...r]);
  }
  return merged;
}

const boilerplateChars = (text) => boilerplateRanges(text).reduce((n, [s, e]) => n + e - s, 0);

const escapeHtml = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

function markBoilerplate(text) {
  let html = "", at = 0;
  for (const [s, e] of boilerplateRanges(text)) {
    html += escapeHtml(text.slice(at, s)) + "<mark>" + escapeHtml(text.slice(s, e)) + "</mark>";
    at = e;
  }
  return html + escapeHtml(text.slice(at));
}
