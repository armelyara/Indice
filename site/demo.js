/* Indice demo — self-playing showcase.
   Drives the REAL interface (index.html) with a scripted scenario. No backend and
   no change to index.html: this file mocks the WebSocket and the /api fetches, then
   auto-plays the 6-screen chain: Ecoute -> flag modal -> dossier -> graphe -> chronologie -> fait.
   The scenario text is fictional, but every flag, the URGENT geo-alert, the graph and the
   chronology are the REAL output of the Indice engine (0.3.7) on that text, frozen here.
   Nothing about the analysis is invented. (The engine also raises a "Sujet suivi" alert per
   watchlist hit; to keep ONE clean modal beat the demo surfaces only the geo-coordinate one.) */
(function () {
  "use strict";
  try { localStorage.setItem("indice_tok", "demo"); localStorage.setItem("indice_consent", "1"); } catch (e) { }

  var DNAME = "Trafic présumé · réseau Sopam";   // the AFFAIR is the subject of the dossier; actors are tracked below
  var SID = "s1", STITLE = "Entretien témoin", J = "2026-03-20";
  // the 7 entities the engine really extracted: 6 watchlist actors + the COORD meet/drop point
  var ENTS = [
    { label: "KOFFI YAO", cat: "WATCH" }, { label: "BOUAKÉ", cat: "WATCH" },
    { label: "SOPAM", cat: "WATCH" }, { label: "12 MILLIONS", cat: "WATCH" },
    { label: "LE COLIS", cat: "WATCH" }, { label: "FERKÉ", cat: "WATCH" },
    { label: "7.690, -5.030", cat: "COORD" }
  ];
  // the real URGENT alert the engine fires on the geo-coordinate
  var GEO_ALERT = { name: "Geo-coordinate intercepted", on_label: "COORD",
    message: "Geographic coordinate spoken — possible meet/drop location.", urgency: "URGENT", value: "7.690, -5.030" };

  // ---- scripted interview; new_entities + flag_canonicals + the geo alert are real engine output ----
  function seg(t, c, l) { return c ? { text: t, canonical: c, label: l } : { text: t }; }
  var ents = [], rels = [], F = [];
  function frame(speaker, segs, o) {
    o = o || {};
    (o.add || []).forEach(function (e) { if (ents.indexOf(e) < 0) ents.push(e); });
    (o.rel || []).forEach(function (r) { rels.push(r); });
    F.push({
      type: "utterance", ts: null, speaker: speaker, segs: segs,
      summary: { locked: null, leading: ents[0] || null, entities: ents.slice() },
      relationships: rels.slice(), hypotheses: [], timeline: [],
      alerts: o.alerts || [], new_entities: (o.add || []).slice(), flag_canonicals: o.flag || []
    });
  }
  frame("S1", [seg("Pour le dossier, redites-moi ce que vous avez vu.")]);
  frame("S2", [seg("Le 3 mars, "), seg("Koffi Yao", "KOFFI YAO", "WATCH"), seg(" est venu au dépôt de "), seg("Bouaké", "BOUAKÉ", "WATCH"), seg(" avec deux hommes.")],
    { add: ["KOFFI YAO", "BOUAKÉ"], rel: [["KOFFI YAO", "BOUAKÉ"]], flag: ["KOFFI YAO", "BOUAKÉ"] });
  frame("S2", [seg("Ils ont chargé des sacs dans un camion de la société "), seg("Sopam", "SOPAM", "WATCH"), seg(".")],
    { add: ["SOPAM"], rel: [["KOFFI YAO", "SOPAM"]], flag: ["SOPAM"] });
  frame("S1", [seg("Vous avez entendu parler d'argent ?")]);
  frame("S2", [seg("Il fallait "), seg("12 millions", "12 MILLIONS", "WATCH"), seg(" avant le 15 mars, sinon "), seg("le colis", "LE COLIS", "WATCH"), seg(" partait sans eux.")],
    { add: ["12 MILLIONS", "LE COLIS"], rel: [["KOFFI YAO", "12 MILLIONS"], ["KOFFI YAO", "LE COLIS"]], flag: ["12 MILLIONS", "LE COLIS"] });
  frame("S2", [seg("Le lendemain, le même camion est reparti vers "), seg("Ferké", "FERKÉ", "WATCH"), seg(".")],
    { add: ["FERKÉ"], rel: [["KOFFI YAO", "FERKÉ"]], flag: ["FERKÉ"] });
  // the geo-coordinate: the engine raises an URGENT alert -> the flag modal (screen 2)
  frame("S2", [seg("Le rendez-vous est aux coordonnées "), seg("7.690, -5.030", "7.690, -5.030", "COORD"), seg(".")],
    { add: ["7.690, -5.030"], rel: [["KOFFI YAO", "7.690, -5.030"]], flag: ["7.690, -5.030"], alerts: [GEO_ALERT] });
  frame("S1", [seg("Merci, c'est noté.")]);
  var COMPLETE = { type: "complete", session_id: "DEMO-0001",
    report: { summary: { locked: null, leading: "KOFFI YAO", entities: ents.slice() }, relationships: rels.slice(), timeline: [] } };

  // ---- dossier + graph + chronology: the engine's real output, frozen ----
  var CREATED = Math.floor(Date.now() / 1000);
  var DOSSIER = { id: "DOS-DEMO", name: DNAME, created_at: CREATED, count: 1,
    sources: [{ id: SID, name: STITLE, title: STITLE, kind: "transcript", type: "transcript", date: J, orientation: "neutre",
      excerpt: "Le 3 mars, Koffi Yao est venu au dépôt de Bouaké…" }] };
  var DLIST = { dossiers: [{ id: "DOS-DEMO", name: DNAME, count: 1, created_at: CREATED }] };

  // nodes: 1 source + the 7 entities ; edges: mentions + every real co-occurrence (fully connected)
  var nodes = [{ id: "s:" + SID, kind: "source", label: STITLE, category: "transcript", date: "", orientation: "neutre", url: "", entities: ENTS.map(function (e) { return e.label; }) }];
  var edges = []; var ei = 0;
  ENTS.forEach(function (e) {
    nodes.push({ id: "e:" + e.label, kind: "entity", label: e.label, category: e.cat, count: 1, sources: [SID], is_selector: e.cat === "WATCH" });
    edges.push({ id: "m" + (ei++), source: "e:" + e.label, target: "s:" + SID, kind: "mention", weight: 1 });
  });
  for (var a = 0; a < ENTS.length; a++) for (var b = a + 1; b < ENTS.length; b++) {
    edges.push({ id: "c" + (ei++), source: "e:" + ENTS[a].label, target: "e:" + ENTS[b].label, kind: "cooccur", weight: 1, provenance: [SID] });
  }
  var GRAPH = { dossier_id: "DOS-DEMO", name: DNAME, selectors: ENTS.filter(function (e) { return e.cat === "WATCH"; }).map(function (e) { return e.label; }),
    counts: { entities: ENTS.length, sources: 1, cooccur_edges: edges.filter(function (e) { return e.kind === "cooccur"; }).length, events: 0 },
    nodes: nodes, edges: edges, events: [] };

  var CHRONO = { dossier_id: "DOS-DEMO", name: DNAME, selectors: GRAPH.selectors, undated: [], needs_date: [], unresolved: [],
    counts: { sources: 1, facts: 3, undated: 0, needs_date: 0, truncated: false },
    timeline: [
      { start: "2026-03-03", end: "", kind: "precise", method: "absolute", rule: "jour-mois", confidence: "haute", flags: [], anchor: "",
        expression: "3 mars", text: "Le 3 mars, Koffi Yao est venu au dépôt de Bouaké avec deux hommes.", source_id: SID, source_title: STITLE, url: "", ref_date: J, about_subject: true },
      { start: "2026-03-15", end: "", kind: "precise", method: "absolute", rule: "jour-mois", confidence: "haute", flags: [], anchor: "",
        expression: "15 mars", text: "Il fallait 12 millions avant le 15 mars, sinon le colis partait sans eux.", source_id: SID, source_title: STITLE, url: "", ref_date: J, about_subject: true },
      { start: "2026-03-16", end: "", kind: "precise", method: "narrative", rule: "le-lendemain", confidence: "moyenne", flags: [], anchor: "2026-03-15",
        expression: "Le lendemain", text: "Le lendemain, le même camion est reparti vers Ferké.", source_id: SID, source_title: STITLE, url: "", ref_date: J, about_subject: true }
    ] };

  // ---- fetch mock: answer the interface's own /api calls, pass the rest through ----
  var RealFetch = window.fetch ? window.fetch.bind(window) : null;
  function Jr(data) { return new Response(JSON.stringify(data), { status: 200, headers: { "content-type": "application/json" } }); }
  window.fetch = function (path, opts) {
    var u = typeof path === "string" ? path : (path && path.url) || "";
    if (u.indexOf("/api/") < 0) return RealFetch ? RealFetch(path, opts) : Promise.resolve(Jr({}));
    if (u.indexOf("/api/login") >= 0) return Promise.resolve(Jr({ token: "demo", operator_id: "ANALYSTE" }));
    if (u.indexOf("/api/me") >= 0) return Promise.resolve(Jr({ operator_id: "ANALYSTE", version: "0.3.7 · démo", settings: {}, desktop: false }));
    if (/\/api\/dossier\/[^/]+\/graph/.test(u)) return Promise.resolve(Jr(GRAPH));
    if (/\/api\/dossier\/[^/]+\/chronology/.test(u)) return Promise.resolve(Jr(CHRONO));
    if (/\/api\/dossier\/[^/]+\/date-form/.test(u)) return Promise.resolve(Jr({ detected: {}, missing: [] }));
    if (/\/api\/dossier\/[^/]+$/.test(u)) return Promise.resolve(Jr(DOSSIER));
    if (u.indexOf("/api/dossiers") >= 0) return Promise.resolve(Jr(DLIST));
    // safe-but-empty shapes so secondary screens don't break if a viewer explores after the demo
    if (u.indexOf("/api/domains") >= 0) return Promise.resolve(Jr({ domains: [] }));
    if (u.indexOf("/api/sessions") >= 0) return Promise.resolve(Jr({ sessions: [] }));
    if (u.indexOf("/api/settings") >= 0) return Promise.resolve(Jr({ settings: {} }));
    if (u.indexOf("/api/websearch") >= 0) return Promise.resolve(Jr({ enabled: false, providers: [] }));
    if (u.indexOf("/api/search") >= 0) return Promise.resolve(Jr({ candidates: [], error: null }));
    return Promise.resolve(Jr({}));
  };

  // ---- WebSocket mock: replay the Ecoute scenario, paced like the live stream ----
  var RealWS = window.WebSocket;
  function FakeWS(url) {
    var self = this; this.url = url; this.readyState = 0;
    setTimeout(function () {
      self.readyState = 1; self.onopen && self.onopen({});
      self.onmessage && self.onmessage({ data: JSON.stringify({ type: "demo" }) });
      var i = 0;
      (function step() {
        if (self._closed) return;
        if (i < F.length) { self.onmessage && self.onmessage({ data: JSON.stringify(F[i]) }); i++; setTimeout(step, 1400); }
        else { self.onmessage && self.onmessage({ data: JSON.stringify(COMPLETE) }); self.readyState = 3; self.onclose && self.onclose({ code: 1000 }); }
      })();
    }, 120);
  }
  FakeWS.prototype.send = function () { }; FakeWS.prototype.close = function () { this._closed = true; this.readyState = 3; };
  window.WebSocket = function (url, proto) { return String(url).indexOf("/ws/intercept") >= 0 ? new FakeWS(url) : new RealWS(url, proto); };

  // ---- visible cursor + click halos, so viewers see HOW we move through the app ----
  var cursor;
  function setupCursor() {
    var style = document.createElement("style");
    style.textContent =
      "#demo-cursor{position:fixed;left:0;top:0;z-index:10000;pointer-events:none;transform:translate(-120px,-120px);transition:transform .75s cubic-bezier(.4,0,.2,1);will-change:transform}" +
      "#demo-cursor svg{display:block;filter:drop-shadow(0 1px 2px rgba(0,0,0,.6))}" +
      "#demo-cursor.press svg{transform:scale(.8);transition:transform .12s}" +
      ".demo-ring{position:fixed;z-index:9999;pointer-events:none;width:46px;height:46px;margin:-23px 0 0 -23px;border:2px solid #38ef7d;border-radius:50%;animation:demo-ring .55s ease-out forwards}" +
      "@keyframes demo-ring{from{transform:scale(.3);opacity:.9}to{transform:scale(1.3);opacity:0}}";
    document.head.appendChild(style);
    cursor = document.createElement("div");
    cursor.id = "demo-cursor";
    cursor.innerHTML = '<svg width="26" height="26" viewBox="0 0 24 24"><path d="M3 2 L3 20 L8 15 L11.5 22 L14 21 L10.5 14 L17 14 Z" fill="#eafff2" stroke="#0b1014" stroke-width="1.1"/></svg>';
    document.body.appendChild(cursor);
  }
  function setupBanner() {
    if (document.getElementById("demo-banner")) return;
    var d = document.createElement("div");
    d.id = "demo-banner";
    d.textContent = "● DÉMONSTRATION — scénario fictif, aucune vraie donnée";
    d.style.cssText = "position:fixed;left:50%;bottom:12px;transform:translateX(-50%);z-index:10001;pointer-events:none;background:rgba(216,178,74,.14);color:#d8b24a;border:1px solid rgba(216,178,74,.5);border-radius:3px;padding:4px 11px;font:600 10px/1 ui-monospace,monospace;letter-spacing:.12em;white-space:nowrap";
    document.body.appendChild(d);
  }
  function center(el) { var r = el.getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2 }; }
  function moveTo(x, y, done) {
    if (!cursor) return done && done();
    cursor.style.transform = "translate(" + x + "px," + y + "px)";
    setTimeout(done || function () { }, 820);
  }
  function ring(x, y) {
    var d = document.createElement("div"); d.className = "demo-ring";
    d.style.left = x + "px"; d.style.top = y + "px";
    document.body.appendChild(d); setTimeout(function () { d.remove(); }, 560);
  }
  function waitForEl(sel, cb, n) {
    n = n || 0; var el = document.querySelector(sel);
    if (el) return cb(el); if (n > 200) return;
    setTimeout(function () { waitForEl(sel, cb, n + 1); }, 50);
  }
  // move the cursor onto a real element, show a click halo, then fire its real handler
  function clickEl(sel, pause, cb) {
    waitForEl(sel, function (el) {
      var c = center(el);
      moveTo(c.x, c.y, function () {
        cursor && cursor.classList.add("press"); ring(c.x, c.y);
        setTimeout(function () {
          cursor && cursor.classList.remove("press");
          el.click();
          setTimeout(cb || function () { }, pause || 1500);
        }, 280);
      });
    });
  }

  // ---- auto-driver: walk the whole 6-screen chain on the real UI, click by click ----
  var SUBJECT = "Koffi Yao, Bouaké, Sopam, Ferké, le colis, 12 millions";
  function play() {
    setupCursor(); setupBanner();
    setTimeout(showReplay, 55000);   // watchdog: the replay button always appears, even if a step stalls
    waitForEl('[onclick*="indice.listen"]', function () {
      var si = document.getElementById("subject-in");
      if (si) {                                   // show the cursor fill the subject, then listen
        var c = center(si);
        moveTo(c.x, c.y, function () {
          si.value = SUBJECT; if (window.indice.setSubject) window.indice.setSubject(SUBJECT);
          ring(c.x, c.y);
          setTimeout(function () { clickEl('[onclick*="indice.listen"]', 400, afterListen); }, 500);
        });
      } else { clickEl('[onclick*="indice.listen"]', 400, afterListen); }
    });
  }
  function afterListen() {
    // screen 2: the engine's URGENT geo-alert pops the flag modal during the stream
    waitForEl('#modal-root button[onclick*="closeAlert"]', function () {
      setTimeout(function () {                                   // hold so the alert reads
        clickEl('#modal-root button[onclick*="closeAlert"]', 1400, afterModal);
      }, 1900);
    });
  }
  function afterModal() {
    setTimeout(function () {                                     // let the stream finish, then navigate by clicks
      clickEl('[onclick*="indice.go(\'dossier\')"]', 1800, function () {          // screen 3: dossier
        clickEl('[onclick*="indice.openDossier(\'DOS-DEMO\')"]', 2000, function () {
          clickEl('[onclick*="indice.openGraph"]', 2100, function () {            // screen 4: graph
            clickEl('[data-sort="date"]', 2100, function () {                     // screen 5: chronologie
              clickEl('[data-id="f:2"]', 1600, showReplay);                       // screen 6: one fact
            });
          });
        });
      });
    }, 1400);
  }
  function showReplay() {
    if (document.getElementById("demo-replay")) return;
    var b = document.createElement("button");
    b.id = "demo-replay"; b.textContent = "↻ Relancer la démo";
    b.style.cssText = "position:fixed;right:18px;bottom:18px;z-index:10001;background:#38ef7d;color:#07140c;border:none;padding:10px 16px;font:600 12px ui-monospace,monospace;letter-spacing:.06em;cursor:pointer;box-shadow:0 6px 20px rgba(0,0,0,.5)";
    b.onclick = function () { location.reload(); };
    document.body.appendChild(b);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", play); else play();
})();
