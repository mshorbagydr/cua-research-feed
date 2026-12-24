(function () {
  "use strict";
  var $ = function (s) { return document.querySelector(s); };
  var D = JSON.parse($("#rank-data").textContent);
  var TOP = 15, PAGE = 25;
  var M = {}; D.measures.forEach(function (m) { M[m.id] = m; });
  var params = new URLSearchParams(location.search);
  var S = {
    period: has(D.periods, "id", params.get("period")) || "all",
    by: M[params.get("by")] ? params.get("by") : "papers",
    college: has(D.colleges, "name", params.get("college")) || "", q: "", shown: PAGE
  };
  function has(list, key, val) { return list.some(function (x) { return x[key] === val; }) ? val : ""; }
  function el(tag, cls, text) {
    var e = document.createElement(tag); if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text; return e;
  }
  function fmt(v, id) {
    if (v === null || v === undefined) return "–";
    return (id === "cpp" ? v.toFixed(1) : v.toLocaleString("en-US")) + (M[id] ? M[id].unit : "");
  }
  // Rows of this period, best first; equal values share a rank (1, 2, 2, 4).
  function ranked(rows, by) {
    var r = rows.filter(function (x) { return x.m[S.period]; }).map(function (x) {
      return { row: x, m: x.m[S.period], v: x.m[S.period][by] };
    });
    r.sort(function (a, b) {
      return (b.v === null ? -1 : b.v) - (a.v === null ? -1 : a.v) || b.m.papers - a.m.papers ||
        b.m.cites - a.m.cites || a.row.name.localeCompare(b.row.name);
    });
    r.forEach(function (x, i) {
      x.rank = x.v === null ? null : (i && r[i - 1].v === x.v ? r[i - 1].rank : i + 1);
    });
    return r;
  }
  function link(x, kind) {
    var p = new URLSearchParams();
    p.set(kind === "college" ? "college" : "author", kind === "college" ? x.row.name : x.row.id);
    if (S.period === "1y") p.set("year", D.periods[2].label.match(/\d{4}/)[0]);
    if (S.by === "cites" || S.by === "h" || S.by === "top10" || S.by === "cpp") p.set("sort", "cited");
    return "./?" + p.toString();
  }
  function sub(x, kind) { return kind === "college" ? (x.row.former ? "Former college" : "") : x.row.college.replace("College of ", ""); }

  function bars(box, list, kind) {
    box.textContent = "";
    var top = list.filter(function (x) { return x.v; }), max = top.length ? top[0].v : 1;
    if (M[S.by].unit === "%") max = 100;
    top.forEach(function (x) {
      var li = el("li"), a = el("a", "hbar");
      a.href = link(x, kind);
      a.setAttribute("aria-label", x.rank + ". " + x.row.name + ", " + M[S.by].label + ": " + fmt(x.v, S.by));
      a.appendChild(el("span", "rk", x.rank));
      var who = el("span", "nm"), b = el("bdi", "", x.row.name); who.appendChild(b);
      if (sub(x, kind)) who.appendChild(el("small", "", sub(x, kind)));
      a.appendChild(who);
      var track = el("span", "track"), fill = el("span", "fill");
      fill.style.width = "calc((100% - 64px) * " + Math.max(x.v / max, 0.004) + ")";
      track.appendChild(fill); track.appendChild(el("span", "val", fmt(x.v, S.by)));
      a.appendChild(track); li.appendChild(a); box.appendChild(li);
      a.addEventListener("pointermove", function (e) { if (e.pointerType !== "touch") tip(x, e.clientX, e.clientY); });
      a.addEventListener("pointerleave", hide);
      a.addEventListener("focus", function () { var r = track.getBoundingClientRect(); tip(x, r.left + 40, r.bottom); });
      a.addEventListener("blur", hide);
    });
    if (!top.length) box.appendChild(el("li", "none", "Nothing to rank for this choice."));
    return top.length;
  }

  var tipBox = $("#tip");
  function tip(x, cx, cy) {
    tipBox.textContent = ""; tipBox.appendChild(el("b", "", x.row.name));
    var dl = el("dl");
    D.measures.forEach(function (m) {
      var d = el("div", m.id === S.by ? "on" : "");
      d.appendChild(el("dd", "", fmt(x.m[m.id], m.id))); d.appendChild(el("dt", "", m.label)); dl.appendChild(d);
    });
    tipBox.appendChild(dl); tipBox.hidden = false;
    var w = tipBox.offsetWidth, h = tipBox.offsetHeight;
    tipBox.style.left = Math.max(8, Math.min(cx + 16, innerWidth - w - 8)) + "px";
    tipBox.style.top = (cy + h + 24 > innerHeight ? Math.max(8, cy - h - 14) : cy + 18) + "px";
  }
  function hide() { tipBox.hidden = true; }
  addEventListener("scroll", hide, { passive: true });

  function table(box, list, kind, best) {
    box.textContent = "";
    var cap = el("caption", "sr", (kind === "college" ? "Colleges" : "Authors") + " by " + M[S.by].label), tr = el("tr");
    box.appendChild(cap);
    [["", "#"], ["", kind === "college" ? "College" : "Author"]].forEach(function (c, i) {
      var th = el("th", i ? "nm" : "rk", c[1]); th.scope = "col"; tr.appendChild(th);
    });
    var cols = D.measures.slice(); if (kind === "college") cols.push({ id: "authors", label: "Authors" });
    cols.forEach(function (m) {
      var th = el("th"); th.scope = "col";
      if (M[m.id]) {
        var b = el("button", "", m.label); b.type = "button";
        b.addEventListener("click", function () { set({ by: m.id }); });
        if (m.id === S.by) { th.setAttribute("aria-sort", "descending"); th.className = "on"; }
        th.appendChild(b);
      } else th.textContent = m.label;
      tr.appendChild(th);
    });
    var head = el("thead"); head.appendChild(tr); box.appendChild(head);
    var body = el("tbody");
    list.forEach(function (x) {
      var row = el("tr");
      row.appendChild(el("td", "rk", x.rank === null ? "–" : x.rank));
      var th = el("th", "nm"); th.scope = "row";
      var a = el("a"); a.href = link(x, kind); a.appendChild(el("bdi", "", x.row.name)); th.appendChild(a);
      if (sub(x, kind)) th.appendChild(el("small", "", sub(x, kind)));
      row.appendChild(th);
      cols.forEach(function (m) {
        var v = x.m[m.id], td = el("td", m.id === S.by ? "on" : "", fmt(v, m.id));
        if (best && v && v === best[m.id]) { td.classList.add("best"); td.title = "Highest"; }
        row.appendChild(td);
      });
      body.appendChild(row);
    });
    box.appendChild(body);
  }

  // Header summary: first college and first author on the main measures; two tied are both named.
  function leaders(period) {
    $("#lead-period").textContent = "· " + period;
    var box = $("#leaders"); box.textContent = "";
    ["papers", "cites", "h", "top10"].forEach(function (id) {
      var d = el("div"); d.appendChild(el("dt", "", M[id].label));
      [D.colleges, D.authors].forEach(function (rows) {
        var r = ranked(rows, id), dd = el("dd");
        if (r.length && r[0].v) {
          var tied = r.filter(function (x) { return x.rank === 1; });
          dd.appendChild(el("bdi", "", tied.length === 2 ? tied[0].row.name + " and " + tied[1].row.name : r[0].row.name));
          dd.appendChild(el("span", "", fmt(r[0].v, id) + (tied.length === 2 ? " each" :
            tied.length > 2 ? " (tied with " + (tied.length - 1) + " more)" : "")));
        } else dd.textContent = "–";
        d.appendChild(dd);
      });
      box.appendChild(d);
    });
  }

  function fold(s) { return s.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, ""); }
  var authors = [];
  function draw() {
    hide();
    var period = D.periods.filter(function (p) { return p.id === S.period; })[0].label, t = D.totals[S.period];
    document.querySelectorAll("#totals [data-t]").forEach(function (d) { d.textContent = fmt(t[d.dataset.t]); });
    document.querySelectorAll("#r-measure .chip").forEach(function (c) {
      var on = c.dataset.m === S.by; c.classList.toggle("on", on); c.setAttribute("aria-pressed", on);
    });
    $("#r-period").value = S.period; $("#r-college").value = S.college;
    $("#r-about").textContent = M[S.by].about;

    leaders(period.replace(/ \(.*/, ""));

    var cols = ranked(D.colleges, S.by), best = {};
    D.measures.concat([{ id: "authors" }]).forEach(function (m) {
      best[m.id] = Math.max.apply(null, cols.map(function (x) { return x.m[m.id] || 0; }));
    });
    $("#col-sub").textContent = M[S.by].label + " · " + period;
    bars($("#col-bars"), cols, "college");
    table($("#col-table"), cols, "college", best);
    $("#col-note").textContent = "The highest value in each column is shaded. " + t.no_college +
      " works in this period do not state a college and are not included.";

    authors = ranked(D.authors.filter(function (a) { return !S.college || a.college === S.college; }), S.by);
    var n = bars($("#aut-bars"), authors.slice(0, TOP), "author");
    $("#aut-sub").textContent = "Top " + n + " · " + M[S.by].label + " · " + period + (S.college ? " · " + S.college : "");
    list();

    var p = new URLSearchParams();
    if (S.period !== "all") p.set("period", S.period);
    if (S.by !== "papers") p.set("by", S.by);
    if (S.college) p.set("college", S.college);
    history.replaceState(null, "", location.pathname + (p.toString() ? "?" + p : ""));
  }
  function found() {
    var w = fold(S.q).split(/\s+/).filter(Boolean);
    return authors.filter(function (x) { var n = fold(x.row.name); return w.every(function (k) { return n.indexOf(k) > -1; }); });
  }
  function list() {
    var f = found(), more = $("#r-more");
    table($("#aut-table"), f.slice(0, S.shown), "author");
    more.hidden = f.length <= S.shown;
    more.textContent = "Show all " + f.length + " authors";
  }
  function set(o) { for (var k in o) S[k] = o[k]; S.shown = PAGE; draw(); }

  $("#r-period").addEventListener("change", function () { set({ period: this.value }); });
  $("#r-college").addEventListener("change", function () { set({ college: this.value }); });
  $("#r-measure").addEventListener("click", function (e) { var c = e.target.closest(".chip"); if (c) set({ by: c.dataset.m }); });
  $("#r-q").addEventListener("input", function () { S.q = this.value; S.shown = PAGE; list(); });
  $("#r-more").addEventListener("click", function () { S.shown = Infinity; list(); });
  $("#r-csv").addEventListener("click", function () {
    var q = function (v) { v = v === null || v === undefined ? "" : String(v); return /^[=+\-@]/.test(v) ? "'" + v : v; };
    var rows = [["Rank", "Author", "College"].concat(D.measures.map(function (m) { return m.label + (m.unit ? " (" + m.unit + ")" : ""); }))];
    found().forEach(function (x) {
      rows.push([x.rank, x.row.name, x.row.college].concat(D.measures.map(function (m) { return x.m[m.id]; })));
    });
    var csv = "\ufeff" + rows.map(function (r) { return r.map(function (v) { return '"' + q(v).replace(/"/g, '""') + '"'; }).join(","); }).join("\r\n");
    var a = el("a"); a.href = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
    a.download = "cua-author-rankings-" + S.period + ".csv"; a.click(); URL.revokeObjectURL(a.href);
  });
  draw();
})();
