(function () {
  "use strict";
  var $ = function (s) { return document.querySelector(s); };
  var toast = $("#toast");
  function say(msg) {
    if (!toast) return;
    toast.textContent = msg; toast.classList.add("show");
    clearTimeout(say.t); say.t = setTimeout(function () { toast.classList.remove("show"); }, 2200);
  }

  // Copy buttons (citations, LinkedIn post text)
  document.addEventListener("click", function (e) {
    var b = e.target.closest("[data-copy]");
    if (!b) return;
    var text = b.getAttribute("data-copy");
    var done = function () { say(b.getAttribute("data-msg") || "Copied"); };
    if (navigator.clipboard) navigator.clipboard.writeText(text).then(done, fallback); else fallback();
    function fallback() {
      var t = document.createElement("textarea"); t.value = text; document.body.appendChild(t);
      t.select(); try { document.execCommand("copy"); done(); } catch (_) {} t.remove();
    }
  });

  var grid = $("#grid");
  if (!grid) return; // article page

  var cards = Array.prototype.slice.call(grid.querySelectorAll(".card"));
  var q = $("#q"), fc = $("#f-college"), fd = $("#f-discipline"), fy = $("#f-year"), fs = $("#f-sort"),
      ft = $("#f-type"), fl = $("#f-lang"),
      foa = $("#f-oa"), frv = $("#f-review"), count = $("#count"), reset = $("#reset"), empty = $("#empty");
  var chips = Array.prototype.slice.call(document.querySelectorAll(".chip"));
  var bars = Array.prototype.slice.call(document.querySelectorAll(".bar"));

  // Read filters from the address (?college=...&discipline=...) so other sites can deep-link.
  var params = new URLSearchParams(location.search);
  function setSelect(sel, val) {
    if (!val) return;
    for (var i = 0; i < sel.options.length; i++) {
      if (sel.options[i].value.toLowerCase() === val.toLowerCase()) { sel.selectedIndex = i; return; }
    }
  }
  q.value = params.get("q") || "";
  setSelect(fc, params.get("college")); setSelect(fd, params.get("discipline"));
  setSelect(fy, params.get("year")); setSelect(fs, params.get("sort"));
  setSelect(ft, params.get("type")); setSelect(fl, params.get("language"));
  // ?author=<id> comes from the Rankings page; it stays until "Clear filters".
  var author = params.get("author") || "", who = $("#who");
  function hasAuthor(el) { return el.dataset.people.split("|").some(function (p) { return p.indexOf(author + ":") === 0; }); }
  if (author) {
    var first = cards.filter(hasAuthor)[0];
    if (first) who.textContent = "Author: " + first.dataset.people.split("|").filter(function (p) {
      return p.indexOf(author + ":") === 0; })[0].slice(author.length + 1);
    else author = "";
  }
  foa.checked = params.get("oa") === "1"; frv.checked = params.get("review") === "1";

  function apply(push) {
    var words = q.value.trim().toLowerCase().split(/\s+/).filter(Boolean);
    var c = fc.value, d = fd.value, y = fy.value, t = ft.value, l = fl.value, n = 0;
    cards.forEach(function (el) {
      var ok = (!c || el.dataset.colleges.split("|").indexOf(c) > -1) &&
               (!d || el.dataset.disciplines.split("|").indexOf(d) > -1) &&
               (!y || el.dataset.year === y) &&
               (!t || el.dataset.type === t) &&
               (!l || el.dataset.lang === l) &&
               (!foa.checked || el.dataset.oa === "1") &&
               (!frv.checked || el.dataset.review === "1") &&
               (!author || hasAuthor(el)) &&
               words.every(function (w) { return el.dataset.text.indexOf(w) > -1; });
      el.hidden = !ok; if (ok) n++;
    });
    var key = fs.value;
    cards.slice().sort(function (a, b) {
      if (key === "journal") return a.dataset.journal.localeCompare(b.dataset.journal);
      if (key === "cited") return (+b.dataset.cited) - (+a.dataset.cited) || (a.dataset.date < b.dataset.date ? 1 : -1);
      var r = a.dataset.date < b.dataset.date ? -1 : a.dataset.date > b.dataset.date ? 1 : 0;
      return key === "old" ? r : -r;
    }).forEach(function (el) { grid.appendChild(el); });

    chips.forEach(function (ch) { ch.classList.toggle("on", ch.dataset.discipline === d); });
    bars.forEach(function (b) { b.classList.toggle("on", b.dataset.year === y); });
    count.textContent = n + (n === 1 ? " publication" : " publications");
    var filtered = words.length || c || d || y || t || l || author || foa.checked || frv.checked;
    who.hidden = !author;
    reset.hidden = !filtered; empty.hidden = n > 0;

    if (push) {
      var p = new URLSearchParams();
      if (q.value.trim()) p.set("q", q.value.trim());
      if (author) p.set("author", author);
      if (c) p.set("college", c); if (d) p.set("discipline", d); if (y) p.set("year", y);
      if (t) p.set("type", t); if (l) p.set("language", l);
      if (fs.value !== "new") p.set("sort", fs.value);
      if (foa.checked) p.set("oa", "1"); if (frv.checked) p.set("review", "1");
      var s = p.toString();
      history.replaceState(null, "", location.pathname + (s ? "?" + s : ""));
    }
  }

  var deb;
  q.addEventListener("input", function () { clearTimeout(deb); deb = setTimeout(function () { apply(true); }, 120); });
  [fc, fd, fy, fs, ft, fl, foa, frv].forEach(function (el) { el.addEventListener("change", function () { apply(true); }); });
  chips.forEach(function (ch) {
    ch.addEventListener("click", function () {
      fd.value = fd.value === ch.dataset.discipline ? "" : ch.dataset.discipline; apply(true);
    });
  });
  bars.forEach(function (b) {
    b.addEventListener("click", function () {
      fy.value = fy.value === b.dataset.year ? "" : b.dataset.year; apply(true);
      $("#toolbar").scrollIntoView({ behavior: "smooth" });
    });
  });
  reset.addEventListener("click", function () {
    q.value = ""; fc.value = ""; fd.value = ""; fy.value = ""; ft.value = ""; fl.value = "";
    foa.checked = false; frv.checked = false; author = ""; apply(true);
  });
  apply(false);
})();
