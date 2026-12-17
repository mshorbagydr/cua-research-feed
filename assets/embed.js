/*!
 * Research feed widget. Put this on any web page:
 *
 *   <div data-research-feed data-college="College of Dentistry" data-limit="6"></div>
 *   <script src="https://YOUR-SITE/assets/embed.js" async></script>
 *
 * Options (all optional, as data- attributes on the div):
 *   data-college       show one college only (name exactly as on the main page)
 *   data-discipline    show one discipline only
 *   data-limit         number of papers (default 6; "all" for everything)
 *   data-layout        "grid" (default) or "list" (compact, no pictures)
 *   data-filters       "true" to show search + college + discipline controls
 *   data-accent        button/link colour, e.g. "#7a1f2b" to match the host site
 *   data-heading       heading text above the widget ("" for none)
 *   data-language      e.g. "ar" for Arabic publications only
 *   data-type          e.g. "book-chapter", "conference-paper", "article"
 * The widget uses the host page's font and stays isolated from its CSS.
 */
(function () {
  "use strict";
  var me = document.currentScript || document.querySelector('script[src*="embed.js"]');
  var BASE = me.src.replace(/\/assets\/embed\.js.*$/, "");
  var dataPromise = null;
  function load() {
    if (!dataPromise) dataPromise = fetch(BASE + "/publications.json").then(function (r) {
      if (!r.ok) throw new Error(r.status); return r.json();
    });
    return dataPromise;
  }
  function abs(u) { return /^https?:/.test(u || "") ? u : BASE + "/" + (u || ""); }
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  // title_html from the feed only ever contains <i>, <b>, <sup>, <sub>, <u>
  function safeTitle(p) {
    return esc(p.title_html).replace(/&lt;(\/?)(i|b|sup|sub|u)&gt;/g, "<$1$2>");
  }

  var CSS = [
    ":host{all:initial;display:block;font-family:inherit;color:#1f1f1f;--a:#f17c0e;--ad:#cf6a05;--ink:#1f1f1f}",
    "*{box-sizing:border-box}",
    ".hd{display:flex;justify-content:space-between;align-items:baseline;gap:12px;margin:0 0 16px;flex-wrap:wrap}",
    ".hd h2{margin:0;font-size:1.5em;line-height:1.2;font-weight:600;letter-spacing:-.03em;color:#3f3f3f}",
    ".all{color:var(--ad);font-weight:700;text-decoration:none;font-size:.9em;border-bottom:1.5px solid var(--a);padding-bottom:2px}",
    ".ctl{display:flex;gap:8px;flex-wrap:wrap;margin:0 0 16px}",
    ".ctl input,.ctl select{font:inherit;font-size:14px;height:42px;border:1px solid #cecece;border-radius:0;padding:0 10px;background:#fff;color:inherit;min-width:0}",
    ".ctl input{flex:2 1 200px}.ctl select{flex:1 1 150px}",
    ".grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(270px,1fr));gap:20px}",
    ".card{background:#fff;border:1px solid #e5e5e5;border-bottom:2px solid var(--a);display:flex;flex-direction:column}",
    ".card img{width:100%;aspect-ratio:1200/630;object-fit:cover;display:block;background:#ededed}",
    ".b{padding:14px 16px 16px;display:flex;flex-direction:column;gap:6px;flex:1}",
    ".k{font-size:10.5px;letter-spacing:.08em;text-transform:uppercase;color:var(--ad);font-weight:700}",
    ".t{font-size:1em;line-height:1.38;font-weight:600;margin:0;letter-spacing:-.01em}",
    ".t a{color:inherit;text-decoration:none}.t a:hover{text-decoration:underline;text-underline-offset:3px}",
    ".t[dir=rtl]{font-size:1.08em;line-height:1.6}",
    ".m{font-size:12.5px;color:#5f5e5e;margin:0}.m strong{color:#1f1f1f;font-weight:600}",
    ".act{display:flex;gap:6px;flex-wrap:wrap;margin-top:auto;padding-top:8px}",
    ".btn{font-size:12.5px;font-weight:600;text-decoration:none;padding:9px 12px;border-radius:0;border:1px solid var(--ink);color:var(--ink);background:#fff}",
    ".btn.p{background:var(--a);border-color:var(--a);color:#fff}",
    ".list{list-style:none;margin:0;padding:0}",
    ".list li{padding:12px 0 12px 14px;border-bottom:1px solid #e5e5e5;border-left:2px solid var(--a);margin-bottom:8px}",
    ".new{background:var(--a);color:#fff;font-size:10px;font-weight:700;padding:2px 6px;margin-right:6px;vertical-align:2px}",
    ".msg{color:#5f5e5e;font-size:14px;padding:20px 0}",
    ".src{font-size:11.5px;color:#838282;margin-top:14px}"
  ].join("");

  function render(host) {
    var o = host.dataset;
    var root = host.shadowRoot || host.attachShadow({ mode: "open" });
    root.innerHTML = "<style>" + CSS + "</style><div class=msg>Loading publications…</div>";
    if (o.accent) host.style.setProperty("--a", o.accent);

    load().then(function (data) {
      var all = data.publications;
      var state = { q: "", college: o.college || "", discipline: o.discipline || "",
                    language: o.language || "", type: o.type || "" };
      if (data.brand && !o.accent) { host.style.setProperty("--a", data.brand.primary); host.style.setProperty("--ad", data.brand.primary_dark); }
      var limit = o.limit === "all" ? Infinity : parseInt(o.limit || "6", 10);
      var layout = o.layout === "list" ? "list" : "grid";
      var heading = o.heading != null ? o.heading : "Latest research from " + data.university;

      function uniq(field) {
        var s = {}; all.forEach(function (p) { p[field].forEach(function (v) { s[v] = (s[v] || 0) + 1; }); });
        return Object.keys(s).sort();
      }
      function opts(list, cur, label) {
        return '<option value="">' + label + "</option>" + list.map(function (v) {
          return "<option" + (v === cur ? " selected" : "") + ">" + esc(v) + "</option>";
        }).join("");
      }
      function allLink() {
        var p = new URLSearchParams();
        if (state.college) p.set("college", state.college);
        if (state.discipline) p.set("discipline", state.discipline);
        if (state.q) p.set("q", state.q);
        var s = p.toString();
        return BASE + "/" + (s ? "?" + s : "");
      }
      function card(p) {
        var who = p.home_authors.slice(0, 3).join(", ") + (p.home_authors.length > 3 ? " +" + (p.home_authors.length - 3) : "");
        var nw = p.is_new ? '<span class="new">NEW</span>' : "";
        var meta = '<p class="m"><em>' + esc(p.journal) + "</em> · " + esc(p.date) + "</p>" +
                   (who ? '<p class="m"><strong>' + esc(who) + "</strong></p>" : "");
        var acts = '<div class="act"><a class="btn p" target="_blank" rel="noopener" href="' + esc(p.pubmed || p.read) +
                   '">' + (p.pubmed ? "PubMed" : "Read") + '</a><a class="btn" target="_blank" rel="noopener" href="' +
                   esc(p.linkedin) + '">Share on LinkedIn</a></div>';
        if (layout === "list") {
          return '<li><p class="t"' + (/[\u0600-\u06FF]/.test(p.title) ? ' dir="rtl"' : "") + '>' + nw + '<a target="_blank" rel="noopener" href="' + esc(abs(p.page)) + '">' +
                 safeTitle(p) + "</a></p>" + meta + "</li>";
        }
        return '<article class="card"><a href="' + esc(abs(p.page)) + '" target="_blank" rel="noopener" tabindex="-1">' +
               '<img loading="lazy" alt="" src="' + esc(abs(p.image)) + '"></a><div class="b"><span class="k">' +
               esc([p.type_label].concat(p.disciplines.slice(0, 1)).join(" · ")) + '</span><p class="t"' + (/[؀-ۿ]/.test(p.title) ? ' dir="rtl"' : "") + '>' + nw + '<a target="_blank" rel="noopener" href="' +
               esc(abs(p.page)) + '">' + safeTitle(p) + "</a></p>" + meta + acts + "</div></article>";
      }
      function draw() {
        var words = state.q.toLowerCase().split(/\s+/).filter(Boolean);
        var list = all.filter(function (p) {
          var hay = (p.title + " " + p.authors.join(" ") + " " + p.journal + " " + p.home_authors.join(" ")).toLowerCase();
          return (!state.college || p.colleges.indexOf(state.college) > -1) &&
                 (!state.discipline || p.disciplines.indexOf(state.discipline) > -1) &&
                 (!state.language || p.language === state.language) &&
                 (!state.type || p.type === state.type) &&
                 words.every(function (w) { return hay.indexOf(w) > -1; });
        });
        var shown = list.slice(0, limit);
        var body = shown.length ? (layout === "list" ? '<ul class="list">' + shown.map(card).join("") + "</ul>"
                                                     : '<div class="grid">' + shown.map(card).join("") + "</div>")
                                : '<div class="msg">No publications found.</div>';
        root.querySelector(".out").innerHTML = body;
        root.querySelector(".all").href = allLink();
        root.querySelector(".all").textContent = "View all " + list.length + " →";
      }
      var controls = o.filters === "true" ?
        '<div class="ctl"><input type="search" placeholder="Search publications…" class="q">' +
        '<select class="c">' + opts(uniq("colleges"), state.college, "All colleges") + "</select>" +
        '<select class="d">' + opts(uniq("disciplines"), state.discipline, "All disciplines") + "</select></div>" : "";
      root.innerHTML = "<style>" + CSS + '</style><div class="hd">' + (heading ? "<h2>" + esc(heading) + "</h2>" : "<span></span>") +
        '<a class="all" target="_blank" rel="noopener"></a></div>' + controls + '<div class="out"></div>' +
        '<div class="src">Source: PubMed · updated ' + esc(new Date(data.updated).toLocaleDateString()) + "</div>";
      if (controls) {
        root.querySelector(".q").addEventListener("input", function (e) { state.q = e.target.value; draw(); });
        root.querySelector(".c").addEventListener("change", function (e) { state.college = e.target.value; draw(); });
        root.querySelector(".d").addEventListener("change", function (e) { state.discipline = e.target.value; draw(); });
      }
      draw();
      if (window.parent !== window) {
        var send = function () { window.parent.postMessage({ researchFeedHeight: document.documentElement.scrollHeight }, "*"); };
        send(); new ResizeObserver(send).observe(document.body);
      }
    }).catch(function () {
      root.innerHTML = "<style>" + CSS + '</style><div class="msg">Publications could not be loaded right now. <a href="' +
        BASE + '/">See all publications</a>.</div>';
    });
  }

  function init() {
    Array.prototype.forEach.call(document.querySelectorAll("[data-research-feed]"), render);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();
})();
