/* Hermes Wrapped — renderer. Vanilla JS, zero zależności. */
(() => {
  "use strict";
  const params = new URLSearchParams(location.search);
  const STATIC = params.has("static");           // tryb do zrzutów ekranu
  const REDUCED = STATIC || matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (STATIC) document.documentElement.classList.add("static");

  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const fmt = (n) => Number(n).toLocaleString("pl-PL");
  const get = (o, path) => path.split(".").reduce((a, k) => (a == null ? a : a[k]), o);
  const SVGNS = "http://www.w3.org/2000/svg";
  const el = (tag, attrs = {}, ns) => {
    const e = ns ? document.createElementNS(SVGNS, tag) : document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
    return e;
  };
  const big = (n) => {
    if (n >= 1e9) return (n / 1e9).toLocaleString("pl-PL", { maximumFractionDigits: 2 }) + " mld";
    if (n >= 1e6) return (n / 1e6).toLocaleString("pl-PL", { maximumFractionDigits: 1 }) + " mln";
    return fmt(n);
  };
  const pct = (x) => Math.round(x * 100) + "%";

  const TOOL_NOTES = {
    read_file: "Agent najpierw czyta akta, dopiero potem działa. Klasyka śledztwa.",
    terminal: "Najwięcej roboty odwalał w terminalu — jak glina, który sam chodzi po adresach.",
    patch: "Precyzyjne poprawki zamiast przepisywania całych zeznań.",
    skill_view: "Zanim ruszył w teren, zaglądał do podręcznika.",
    search_files: "Szukał śladów po całym archiwum.",
    execute_code: "Laboratorium kryminalistyczne pracowało pełną parą.",
  };
  const CREW = {
    human: "Ty (rozmowy)", cron: "Automaty (cron)", subagent: "Podwładni (subagenci)", other: "Jednorazowe",
  };

  function fill(D) {
    if (D.synthetic) {
      $("#testdata").hidden = false;
      document.documentElement.classList.add("testdata-on");
    }
    const first = D.per_month[0], last = D.per_month[D.per_month.length - 1];
    const t = D.tokens;
    const tokTotal = t.input_tokens + t.output_tokens + t.cache_read_tokens;
    const rangeDays = Math.round((new Date(D.range.last) - new Date(D.range.first)) / 864e5) + 1;
    const topModel = D.models[0];
    const lh = D.longest_human || {};
    const ph = D.peak_hour_human;
    const K = {
      edition: D.edition,
      range_days: fmt(rangeDays),
      tokens_total: big(tokTotal),
      cache_share: pct(t.cache_read_tokens / (tokTotal || 1)),
      m_first: fmt(first.count),
      m_last: fmt(last.count),
      busiest_label: D.busiest_day ? D.busiest_day.label : "—",
      busiest_count: D.busiest_day ? fmt(D.busiest_day.count) : "—",
      peak_hour: ph == null ? "—" : `${String(ph).padStart(2, "0")}:00`,
      model_top: topModel.family,
      model_top_share: pct(topModel.share),
      longest_date: lh.date || "—",
      longest_meta: lh.messages ? `${fmt(lh.tool_calls)} użyć narzędzi · kanał: ${lh.source}` : "",
    };
    Object.assign(K, originKeys(D.skills_origin));
    $$("[data-k]").forEach((e) => { e.textContent = K[e.dataset.k] ?? ""; });
    $$("[data-count]").forEach((e) => {
      const v = get(D, e.dataset.count) || 0;
      e.dataset.target = v;
      e.textContent = STATIC || REDUCED ? fmt(v) : "0";
    });

    growth(D.per_month);
    clock(D.hours_human, ph);
    weekdays(D.weekdays);
    tools(D.top_tools);
    models(D.models);
    cases(D.case_titles);
    origin(D.skills_origin);
    waffle(D.crews);
    quiz(D.quiz);
    finale(D, K);
    $("#longest-title").dataset.full = lh.title || "[akta utajnione]";
    if (STATIC || REDUCED) $("#longest-title").textContent = $("#longest-title").dataset.full;
  }

  function growth(months) {
    const svg = $("#growth");
    const W = 340, H = 260, top = 28, bottom = 28, left = 4;
    const max = Math.max(...months.map((m) => m.count));
    const bw = (W - left) / months.length;
    svg.append(el("line", { class: "axis", x1: 0, x2: W, y1: H - bottom, y2: H - bottom }, 1));
    const pts = [];
    months.forEach((m, i) => {
      const h = ((H - top - bottom) * m.count) / max;
      const x = left + i * bw + bw * 0.18, w = bw * 0.64, y = H - bottom - h;
      const r = el("rect", { class: "bar" + (m.count === max ? " top" : ""), x, y, width: w, height: h }, 1);
      r.style.transitionDelay = `${0.3 + i * 0.15}s`;
      svg.append(r);
      const v = el("text", { class: "val", x: x + w / 2, y: y - 8, "text-anchor": "middle" }, 1);
      v.textContent = fmt(m.count);
      svg.append(v);
      const l = el("text", { x: x + w / 2, y: H - 8, "text-anchor": "middle" }, 1);
      l.textContent = m.label;
      svg.append(l);
      pts.push([x + w / 2, y]);
    });
    const path = el("path", { class: "line", d: "M" + pts.map((p) => p.join(",")).join(" L") }, 1);
    svg.append(path);
  }

  function clock(hours, peak) {
    const svg = $("#clock");
    const max = Math.max(...hours, 1);
    const R0 = 38, RL = 66;
    svg.append(el("circle", { class: "ring", r: R0 - 6 }, 1));
    svg.append(el("circle", { class: "ring", r: R0 + RL + 4, "stroke-dasharray": "2 4" }, 1));
    hours.forEach((v, h) => {
      const a = ((h * 15 - 90) * Math.PI) / 180;
      const len = Math.max(2, (RL * v) / max);
      const x1 = Math.cos(a) * R0, y1 = Math.sin(a) * R0;
      const x2 = Math.cos(a) * (R0 + len), y2 = Math.sin(a) * (R0 + len);
      const s = el("line", { class: "spoke" + (h === peak ? " peak" : ""), x1, y1, x2, y2 }, 1);
      s.style.strokeDasharray = len;
      s.style.strokeDashoffset = STATIC || REDUCED ? 0 : len;
      s.style.transition = `stroke-dashoffset .8s ease-out ${0.3 + h * 0.03}s`;
      svg.append(s);
    });
    [0, 6, 12, 18].forEach((h) => {
      const a = ((h * 15 - 90) * Math.PI) / 180;
      const t = el("text", { x: Math.cos(a) * 120, y: Math.sin(a) * 120 }, 1);
      t.textContent = String(h).padStart(2, "0");
      svg.append(t);
    });
    const c = el("text", { class: "center", x: 0, y: 1 }, 1);
    c.textContent = peak == null ? "—" : String(peak).padStart(2, "0");
    svg.append(c);
  }

  function weekdays(days) {
    const box = $("#weekdays");
    const max = Math.max(...days.map((d) => d.count), 1);
    days.forEach((d) => {
      const div = el("div");
      if (d.count === max) div.className = "max";
      const i = el("i");
      i.style.opacity = (0.2 + (0.8 * d.count) / max).toFixed(2);
      div.append(i, d.label);
      div.title = `${d.label}: ${fmt(d.count)} sesji`;
      box.append(div);
    });
  }

  function tools(list) {
    const ol = $("#tools");
    const max = list[0] ? list[0].count : 1;
    list.forEach((t, i) => {
      const li = el("li", { class: "reveal" });
      li.style.transitionDelay = `${0.15 + i * 0.07}s`;
      li.innerHTML = `<span class="name"></span><span class="cnt num"></span><span class="track"><span class="fill"></span></span>`;
      $(".name", li).textContent = `${i + 1}. ${t.name}`;
      $(".cnt", li).textContent = fmt(t.count);
      const f = $(".fill", li);
      f.dataset.w = ((100 * t.count) / max).toFixed(1) + "%";
      f.style.transitionDelay = `${0.3 + i * 0.08}s`;
      ol.append(li);
    });
  }

  function models(list) {
    const stack = $("#modelstack"), leg = $("#modellegend");
    const colors = ["var(--acc)", "var(--ink)", "#555", "#999", "#999", "#999", "#999"];
    list.forEach((m, i) => {
      const s = el("span");
      s.dataset.w = (m.share * 100).toFixed(2) + "%";
      s.title = `${m.family}: ${pct(m.share)}`;
      stack.append(s);
      if (i < 6) {
        const li = el("li");
        li.innerHTML = `<i></i><span></span>`;
        $("i", li).style.color = colors[i];
        $("span", li).textContent = `${m.family} · ${m.share < 0.01 ? "<1%" : pct(m.share)}`;
        leg.append(li);
      }
    });
  }

  function cases(list) {
    const box = $("#cases");
    if (!list.length) { box.innerHTML = `<p class="mono note">Brak jawnych tytułów — wszystkie akta utajnione.</p>`; return; }
    list.forEach((c, i) => {
      const d = el("article", { class: "case" });
      d.style.transitionDelay = `${0.25 + i * 0.09}s`;
      d.innerHTML = `<span class="no mono"></span><h3></h3><p class="mono"></p>`;
      $(".no", d).textContent = `NR ${String(i + 1).padStart(3, "0")}`;
      $("h3", d).textContent = c.title;
      $("p", d).textContent = `${c.date} · ${c.source} · ${fmt(c.messages)} wiad.`;
      box.append(d);
    });
  }

  /* pochodzenie skilli: Ty (biblioteka + zainstalowane) vs Hermes sam vs fabryczne */
  const plural = (n, one, few, many) => {
    const d = n % 10, t = n % 100;
    return n === 1 ? one : d >= 2 && d <= 4 && (t < 12 || t > 14) ? few : many;
  };
  function originKeys(o) {
    if (!o) return {};
    const c = o.counts;
    const you = [];
    if (c.library) you.push(`${fmt(c.library)} z Twojej biblioteki`);
    if (c.installed) you.push(`${fmt(c.installed)} ${plural(c.installed, "zainstalowany", "zainstalowane", "zainstalowanych")}`);
    if (c.installed_plugins) you.push(`+${fmt(c.installed_plugins)} ${plural(c.installed_plugins, "wtyczka", "wtyczki", "wtyczek")}`);
    return {
      origin_you: fmt(c.library + c.installed),
      origin_you_note: you.join(" · ") || "jeszcze nic",
      origin_agent: fmt(c.agent),
      origin_agent_note: o.agent_archived
        ? `napisał sam · ${fmt(o.agent_archived)} kolejnych kurator odesłał do archiwum`
        : "napisał sam, bez zlecenia",
      origin_bundled: fmt(c.bundled),
    };
  }
  function origin(o) {
    const slide = $("#s-origin");
    if (!o) { slide.remove(); return; }
    const c = o.counts;
    const parts = [["library", c.library, "biblioteka"], ["installed", c.installed, "zainstalowane"],
                   ["agent", c.agent, "Hermes sam"], ["bundled", c.bundled, "fabryczne"]];
    const total = parts.reduce((a, p) => a + p[1], 0) || 1;
    const bar = $("#origin-bar");
    parts.forEach(([k, v, label]) => {
      if (!v) return;
      const s = el("span", { class: k });
      s.dataset.w = ((100 * v) / total).toFixed(2) + "%";
      s.title = `${label}: ${fmt(v)}`;
      bar.append(s);
    });
    bar.setAttribute("aria-label", parts.map(([, v, l]) => `${l}: ${fmt(v)}`).join(", "));
    // dowody: świadomie sprowadzone skille i wtyczki, chronologicznie
    const ul = $("#origin-tags");
    const limit = innerWidth < 600 ? 6 : 12;
    // jedna nazwa = jeden dowód (skill z huba i wtyczka o tej samej nazwie), rodziny pakietów
    // („hyperframes-*” ×8) zwinięte w jeden tag, najświeższe instalacje na początku
    const byName = new Map();
    for (const it of o.installed || []) if (!byName.has(it.name) || (!byName.get(it.name).installed_at && it.installed_at)) byName.set(it.name, it);
    // pakiet = ≥3 skille z tym samym prefiksem zainstalowane tego samego dnia (wtyczek nie łączymy)
    const fam = (it) => it.source === "plugin" || !it.installed_at ? null : `${it.name.split("-")[0]}|${it.installed_at}`;
    const famSize = {};
    for (const it of byName.values()) { const f = fam(it); if (f) famSize[f] = (famSize[f] || 0) + 1; }
    const grouped = new Map();
    for (const it of byName.values()) {
      const f = fam(it), key = f && famSize[f] >= 3 ? it.name.split("-")[0] : it.name;
      const g = grouped.get(key);
      if (g) { g.n += 1; if ((it.installed_at || "") > (g.installed_at || "")) g.installed_at = it.installed_at; }
      else grouped.set(key, { ...it, name: key, n: 1 });
    }
    const list = [...grouped.values()].sort((a, b) =>
      (b.installed_at || "0000") < (a.installed_at || "0000") ? -1 : (b.installed_at || "0000") > (a.installed_at || "0000") ? 1 : a.name.localeCompare(b.name));
    list.slice(0, limit).forEach((it, i) => {
      const li = el("li", { class: it.source });
      li.style.transitionDelay = `${0.4 + i * 0.06}s`;
      li.innerHTML = `<b></b><span></span>`;
      $("b", li).textContent = it.n > 1 ? `${it.name} ×${it.n}` : it.name;
      $("span", li).textContent = it.source === "plugin" ? "wtyczka"
        : (it.installed_at ? it.installed_at.slice(5).split("-").reverse().join(".") : "bez daty")
          + (it.source === "hub" ? " · hub" : "");
      ul.append(li);
    });
    if (list.length > limit) {
      const li = el("li", { class: "more" });
      li.textContent = `+${fmt(list.length - limit)} w aktach`;
      ul.append(li);
    }
    if (!list.length) ul.append(Object.assign(el("li", { class: "more" }), { textContent: "brak — wszystko przyszło samo" }));
    const tu = o.top_used || {};
    const mine = [...(tu.library || []), ...(tu.installed || [])]
      .sort((a, b) => b.use_count - a.use_count || a.name.localeCompare(b.name)).slice(0, 3);
    const fillTop = (sel, rows) => {
      const ol = $(sel);
      if (!rows.length) { ol.append(Object.assign(el("li"), { textContent: "—" })); return; }
      rows.forEach((r) => {
        const li = el("li");
        li.innerHTML = `<span class="n"></span><span class="c num"></span>`;
        $(".n", li).textContent = r.name;
        $(".c", li).textContent = `${fmt(r.use_count)}×`;
        ol.append(li);
      });
    };
    fillTop("#top-you", mine);
    fillTop("#top-agent", tu.agent || []);
    $("#origin-rule").textContent = `Jak to policzyłem: ${o.rule}`;
  }

  function waffle(crews) {
    const order = ["human", "subagent", "cron", "other"];
    const total = order.reduce((a, k) => a + (crews[k] || 0), 0) || 1;
    // metoda największych reszt -> dokładnie 100 kratek; niezerowa grupa dostaje min. 1
    const raw = order.map((k) => ((crews[k] || 0) * 100) / total);
    const cells = raw.map((r, i) => (crews[order[i]] ? Math.max(1, Math.floor(r)) : 0));
    let left = 100 - cells.reduce((a, b) => a + b, 0);
    const rem = raw.map((r, i) => [r - Math.floor(r), i]).sort((a, b) => b[0] - a[0]);
    for (let j = 0; left > 0; j = (j + 1) % rem.length) { if (crews[order[rem[j][1]]]) { cells[rem[j][1]]++; left--; } }
    while (left < 0) { const i = cells.indexOf(Math.max(...cells)); cells[i]--; left++; }
    const box = $("#waffle"), leg = $("#crewlegend");
    let n = 0;
    order.forEach((k, idx) => {
      for (let j = 0; j < cells[idx]; j++) {
        const i = el("i", { class: k });
        i.style.transitionDelay = `${0.2 + n++ * 0.012}s`;
        box.append(i);
      }
      if (!cells[idx]) return;
      const li = el("li");
      li.innerHTML = `<i class="${k}"></i><span></span>`;
      $("span", li).textContent = `${CREW[k]} · ${cells[idx]}`;
      leg.append(li);
    });
    box.setAttribute("aria-label", order.map((k, i) => `${CREW[k]}: ${cells[i]} na 100`).join(", "));
    // kolory legendy = kolory kratek
    $$("#crewlegend i").forEach((i) => {
      i.style.background = getComputedStyle(box.querySelector("i." + i.className) || i).backgroundColor;
    });
  }

  function quiz(q) {
    const box = $("#quiz"), out = $("#quiz-out");
    if (!q) { box.textContent = "Za mało danych na przesłuchanie."; return; }
    q.options.forEach((o) => {
      const b = el("button", { type: "button" });
      b.textContent = o;
      b.addEventListener("click", () => {
        $$("button", box).forEach((x) => {
          x.disabled = true;
          x.classList.add(x.textContent === q.answer ? "right" : "wrong");
        });
        const hit = o === q.answer;
        out.textContent = `${hit ? "Trafione." : "Pudło."} To ${q.answer} — ${fmt(q.answer_count)} razy. ${TOOL_NOTES[q.answer] || ""}`;
      });
      box.append(b);
    });
    if (params.get("reveal") === "1") $$("button", box)[0].click();
  }

  function finale(D, K) {
    const a = D.archetype;
    $("#arch-name").textContent = a.full_name;
    $("#arch-tag").textContent = a.tagline;
    a.badges.forEach((b) => { const li = el("li"); li.textContent = b; $("#arch-badges").append(li); });
    const rows = [
      ["Sesje", fmt(D.totals.sessions)],
      ["Dni w terenie", fmt(D.totals.days_active)],
      ["Rekordowa doba", D.busiest_day ? `${D.busiest_day.count} · ${D.busiest_day.date.slice(5).split("-").reverse().join(".")}` : "—"],
      ["Główne narzędzie", D.top_tools[0] ? D.top_tools[0].name : "—"],
      ["Główny model", K.model_top],
      ["Twoja godzina", K.peak_hour],
    ];
    const dl = $("#summary");
    rows.forEach(([k, v]) => {
      const w = el("div"); const dt = el("dt"); const dd = el("dd");
      dt.textContent = k; dd.textContent = v; w.append(dt, dd); dl.append(w);
    });
    $("#arch-rule").textContent = `Jak to policzyłem: ${a.rule}. ${D.edition}.`;
  }

  /* ---------- animacje na wejściu slajdu ---------- */
  function countUp(e) {
    const target = Number(e.dataset.target || 0);
    if (REDUCED || e.dataset.done) { e.textContent = fmt(target); return; }
    e.dataset.done = 1;
    const t0 = performance.now(), dur = 1400;
    const step = (now) => {
      const p = Math.min(1, (now - t0) / dur), k = 1 - Math.pow(1 - p, 3);
      e.textContent = fmt(Math.round(target * k));
      if (p < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  }
  function typeTitle(e) {
    const full = e.dataset.full || "";
    if (REDUCED || e.dataset.done) { e.textContent = full; return; }
    e.dataset.done = 1; e.textContent = ""; e.classList.add("typing");
    let i = 0;
    const tick = () => {
      e.textContent = full.slice(0, ++i);
      if (i < full.length) setTimeout(tick, 45); else setTimeout(() => e.classList.remove("typing"), 900);
    };
    setTimeout(tick, 700);
  }
  function enter(s) {
    s.classList.add("in");
    $$("[data-count]", s).forEach(countUp);
    $$(".fill, .stack span, .origin-bar span", s).forEach((f) => { f.style.width = f.dataset.w; });
    $$(".spoke", s).forEach((sp) => { sp.style.strokeDashoffset = 0; });
    const tt = $("#longest-title", s); if (tt) typeTitle(tt);
    const line = $(".line", s);
    if (line && !line.dataset.done) {
      line.dataset.done = 1;
      const L = line.getTotalLength();
      line.style.strokeDasharray = L;
      line.style.strokeDashoffset = REDUCED ? 0 : L;
      line.getBoundingClientRect();
      line.style.transition = REDUCED ? "none" : "stroke-dashoffset 1.6s ease-in-out .9s";
      line.style.strokeDashoffset = 0;
    }
  }

  function wire() {
    const slides = $$(".slide"), dots = $("#dots");
    slides.forEach((s, i) => {
      const a = el("a", { href: "#" + s.id, "aria-label": `Slajd ${i + 1}: ${s.getAttribute("aria-label")}` });
      a.addEventListener("click", (ev) => { ev.preventDefault(); s.scrollIntoView({ behavior: REDUCED ? "auto" : "smooth" }); });
      dots.append(a);
    });
    const dotEls = $$("a", dots);
    const io = new IntersectionObserver((entries) => {
      entries.forEach((en) => {
        if (!en.isIntersecting) return;
        enter(en.target);
        const i = slides.indexOf(en.target);
        dotEls.forEach((d, j) => d.classList.toggle("on", j === i));
        dots.style.setProperty("--c", en.target.classList.contains("calm") ? "#0b0b0b" : "");
      });
    }, { root: $("#deck"), threshold: 0.55 });
    slides.forEach((s) => io.observe(s));

    const n = parseInt(params.get("slide") || "0", 10);
    if (STATIC) slides.forEach(enter);
    if (params.has("check")) {           // test układu: elementy wystające poza slajd
      const bad = [];
      slides.forEach((s) => {
        const R = s.getBoundingClientRect();
        $$("*", s).forEach((e) => {
          if (e.closest(".beam")) return;
          const r = e.getBoundingClientRect();
          if (!r.width) return;
          const cls = e.className && (e.className.baseVal ?? e.className);
          if (r.right > R.right + 1 || r.left < R.left - 1) bad.push(`${s.id}:x:${e.tagName}.${cls}`);
          if (r.bottom > R.bottom + 1 || r.top < R.top - 1) bad.push(`${s.id}:y:${e.tagName}.${cls}`);
        });
      });
      const deck = $("#deck");
      document.documentElement.dataset.overflow = JSON.stringify({ vw: innerWidth, deckScrollW: deck.scrollWidth, docScrollW: document.documentElement.scrollWidth, bad });
      const box = el("pre", { id: "check-out" });
      box.style.cssText = "position:fixed;top:0;left:0;right:0;z-index:999;background:#fff;color:#000;font-size:11px;white-space:pre-wrap;padding:6px";
      box.textContent = document.documentElement.dataset.overflow;
      document.body.append(box);
    }
    if (n >= 1 && n <= slides.length) {
      const deck = $("#deck");
      deck.style.scrollBehavior = "auto";
      deck.scrollTop = slides[n - 1].offsetTop;
    }
  }

  // Statyczny hosting (np. GitHub Pages): data.json leży obok, ścieżka względna, bez logowania.
  fetch("data.json", { cache: "no-store", credentials: "same-origin" })
    .then((r) => {
      if (!r.ok) throw new Error(r.status);
      return r.json();
    })
    .then((D) => { fill(D); wire(); })
    .catch((err) => {
      const p = el("p", { class: "mono load-error", role: "alert" });
      p.textContent = `Nie udało się otworzyć akt (${String(err)}). Odśwież stronę za chwilę.`;
      document.body.append(p);
    });
})();
