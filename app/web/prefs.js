/* Product name and browser preferences. Loaded in <head>, before the stylesheet and before the page paints, so the
   theme, font size, density and motion settings are applied with no flash of the wrong theme.
   Preferences live in this browser only (localStorage key "appeal.prefs"). Every read and write is wrapped in
   try/catch; a missing, blocked or invalid value falls back to its default. Nothing here is sent to the server. */
"use strict";

var PRODUCT_NAME = "SNF Appeal Review";  // the one place the product name is written

var Prefs = (function () {
  var KEY = "appeal.prefs";
  var LEGACY_REVIEWER_KEY = "appeal.reviewer";  // the earlier Settings page stored only the name here

  var CHOICES = {
    theme: ["light", "dark", "system"],
    fontSize: ["small", "default", "large", "xl"],
    density: ["comfortable", "compact"],
    dateFormat: ["medium", "numeric"],      // "Nov 6, 2026" / "11/06/2026"
    defaultExport: ["pdf", "docx"]          // "PDF + Trust Receipt" / "DOCX"
  };
  var DEADLINE_MIN = 1, DEADLINE_MAX = 365;

  function defaults() {
    return { theme: "light", fontSize: "default", density: "comfortable", reduceMotion: false,
             reviewerName: "", reviewerTitle: "", reviewerInitials: "",
             deadlineDays: 45, dateFormat: "medium", defaultExport: "pdf" };
  }

  function cleanText(v, max) {
    return typeof v === "string" ? v.replace(/\s+/g, " ").trim().slice(0, max) : "";
  }

  /* Any object (or junk) -> a complete, valid preferences object. Unknown keys are dropped. */
  function sanitize(raw) {
    var d = defaults(), out = defaults();
    if (!raw || typeof raw !== "object" || Array.isArray(raw)) return out;
    Object.keys(CHOICES).forEach(function (k) {
      out[k] = CHOICES[k].indexOf(raw[k]) >= 0 ? raw[k] : d[k];
    });
    out.reduceMotion = raw.reduceMotion === true;
    out.reviewerName = cleanText(raw.reviewerName, 80);
    out.reviewerTitle = cleanText(raw.reviewerTitle, 80);
    var ini = cleanText(raw.reviewerInitials, 20).replace(/[^\p{L}]/gu, "").toUpperCase();
    out.reviewerInitials = ini.slice(0, 3);
    var n = typeof raw.deadlineDays === "string" && /^\d+$/.test(raw.deadlineDays.trim())
      ? Number(raw.deadlineDays) : raw.deadlineDays;
    out.deadlineDays = Number.isInteger(n) && n >= DEADLINE_MIN && n <= DEADLINE_MAX ? n : d.deadlineDays;
    return out;
  }

  function storage() {
    try { return typeof localStorage !== "undefined" ? localStorage : null; } catch (e) { return null; }
  }

  function load() {
    var s = storage(), raw = null;
    try { raw = s ? JSON.parse(s.getItem(KEY) || "null") : null; } catch (e) { raw = null; }
    var p = sanitize(raw);
    if (!p.reviewerName) {
      try { p.reviewerName = cleanText(s ? s.getItem(LEGACY_REVIEWER_KEY) : "", 80); } catch (e) { /* keep default */ }
    }
    return p;
  }

  /* Merge `changes` into the stored preferences. Returns the saved object, or null if storage is unavailable. */
  function save(changes) {
    var p = sanitize(Object.assign(load(), changes || {}));
    var s = storage();
    try {
      if (!s) return null;
      s.setItem(KEY, JSON.stringify(p));
      if (p.reviewerName) s.setItem(LEGACY_REVIEWER_KEY, p.reviewerName); else s.removeItem(LEGACY_REVIEWER_KEY);
      return p;
    } catch (e) { return null; }
  }

  function reset() {
    var s = storage();
    try { if (s) { s.removeItem(KEY); s.removeItem(LEGACY_REVIEWER_KEY); } } catch (e) { /* defaults apply anyway */ }
    return defaults();
  }

  /* Initials for the avatar: the ones set in Settings, else the first letters of the name's first and last words. */
  function initials(p) {
    if (p.reviewerInitials) return p.reviewerInitials;
    var words = p.reviewerName.split(" ").filter(Boolean);
    if (!words.length) return "";
    var first = words[0][0], last = words.length > 1 ? words[words.length - 1][0] : "";
    return (first + last).toUpperCase();
  }

  /* ISO date (YYYY-MM-DD, or the date part of a timestamp) -> "Nov 6, 2026" or "11/06/2026". */
  var MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  function formatDate(iso, fmt) {
    var m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso || "");
    if (!m) return iso || "";
    var y = m[1], mo = Number(m[2]), d = Number(m[3]);
    if (mo < 1 || mo > 12) return iso;
    return fmt === "numeric" ? m[2] + "/" + m[3] + "/" + y : MONTHS[mo - 1] + " " + d + ", " + y;
  }

  var media = null;
  function systemDark() {
    try { return !!(typeof matchMedia === "function" && matchMedia("(prefers-color-scheme: dark)").matches); }
    catch (e) { return false; }
  }

  /* Set the <html> attributes the stylesheet reads. Safe to call again after a change. */
  function apply(p, root) {
    p = sanitize(p);
    root = root || (typeof document !== "undefined" ? document.documentElement : null);
    if (!root) return p;
    var theme = p.theme === "system" ? (systemDark() ? "dark" : "light") : p.theme;
    root.setAttribute("data-theme", theme);
    root.setAttribute("data-theme-pref", p.theme);
    root.setAttribute("data-font", p.fontSize);
    root.setAttribute("data-density", p.density);
    root.setAttribute("data-motion", p.reduceMotion ? "reduce" : "normal");
    if (!media && typeof matchMedia === "function") {
      try {  // "Match system": follow the system theme while the page is open
        media = matchMedia("(prefers-color-scheme: dark)");
        media.addEventListener("change", function () {
          if (load().theme === "system") root.setAttribute("data-theme", systemDark() ? "dark" : "light");
        });
      } catch (e) { media = null; }
    }
    return p;
  }

  return { KEY: KEY, CHOICES: CHOICES, DEADLINE_MIN: DEADLINE_MIN, DEADLINE_MAX: DEADLINE_MAX,
           defaults: defaults, sanitize: sanitize, load: load, save: save, reset: reset, apply: apply,
           initials: initials, formatDate: formatDate };
})();

if (typeof document !== "undefined") {
  Prefs.apply(Prefs.load());
  // Page titles: "<page> · <product>". Each page's <title> holds only the page name.
  if (document.title.indexOf(PRODUCT_NAME) < 0) document.title = document.title + " · " + PRODUCT_NAME;
}
if (typeof module !== "undefined" && module.exports) module.exports = { PRODUCT_NAME: PRODUCT_NAME, Prefs: Prefs };
