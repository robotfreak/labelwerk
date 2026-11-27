// Lädt die Kontakt-Parser (vCard / Google CSV) aus index.html, damit sie in Node testbar sind.
const fs = require("fs"), path = require("path");
const html = fs.readFileSync(path.join(__dirname, "..", "index.html"), "utf8");
const scripts = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(m => m[1]);
const src = scripts[scripts.length - 1];
const code = src.slice(src.indexOf("const ADR_LABELS"), src.indexOf("function entryCountry"));
module.exports = new Function(code + "\nreturn { parseVCF, parseCSV };")();
