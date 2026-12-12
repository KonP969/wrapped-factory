/* GitHub Wrapped — renderer. Vanilla JS, zero zależności. Tylko publiczne repozytoria. */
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
  const pct = (x) => (x > 0 && x < 0.01 ? "<1%" : Math.round(x * 100) + "%");
  const plural = (n, one, few, many) => {
    const d = n % 10, t = n % 100;
    return n === 1 ? one : d >= 2 && d <= 4 && (t < 12 || t > 14) ? few : many;
  };
  const commitsW = (n) => plural(n, "commit", "commity", "commitów");
  const dm = (iso) => (iso ? iso.slice(5).split("-").reverse().join(".") : "—");
  // Link do repo tylko dla prawdziwych danych i tylko w dokładnym kształcie github.com/<login>/<repo>.
  const REPO_URL = /^https:\/\/github\.com\/[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})\/[A-Za-z0-9._-]{1,100}$/;
  let LINKS = false;
  function repoName(row, cls = "") {
    if (LINKS && row && REPO_URL.test(row.url || "")) {
      const a = el("a", { class: ("repo " + cls).trim(), href: row.url, target: "_blank", rel: "noopener noreferrer" });
      a.textContent = row.name;
      return a;
    }
    const s = el("span", cls ? { class: cls } : {});
    s.textContent = row ? row.name : "—";
    return s;
  }

  function fill(D) {
    if (D.synthetic) {
      $("#testdata").hidden = false;
      document.documentElement.classList.add("testdata-on");
    }
    LINKS = !D.synthetic;
    const A = D.all_time, T = A.totals;
    const top = A.top_repos[0];
    const lang = A.languages[0];
    const py = A.peak_year;
    const bd = D.busiest_day;
    const ph = D.peak_hour;
    const st = D.longest_streak, ast = A.longest_streak;
    const K = {
      year: String(D.year),
      user: D.user,
      repos: fmt(T.repos),
      commits: fmt(T.commits),
      years_span: A.first_year === A.last_year ? String(A.first_year) : `${A.first_year}–${A.last_year}`,
      year_note: `W ${D.year}: ${fmt(D.totals.commits)} ${commitsW(D.totals.commits)} w ${fmt(D.totals.repos_touched)} repo, `
        + `${fmt(D.totals.active_days)} ${plural(D.totals.active_days, "dzień", "dni", "dni")} z commitem.`
        + (T.archived ? ` ${fmt(T.archived)} ${plural(T.archived, "teczka", "teczki", "teczek")} w archiwum.` : ""),
      first_year: String(A.first_year),
      last_year: String(A.last_year),
      peak_note: py && py.count ? `Rekordowy rok: ${py.year} — ${fmt(py.count)} ${commitsW(py.count)}.` : "",
      first_repo_year: A.first_repo ? A.first_repo.date.slice(0, 4) : "—",
      first_repo_label: A.first_repo ? A.first_repo.label : "—",
      first_repo_meta: [A.first_repo && A.first_repo.language, A.first_commit && `pierwszy commit: ${A.first_commit.label}`]
        .filter(Boolean).join(" · "),
      top_note: top ? `${fmt(top.commits)} ${commitsW(top.commits)} — ${pct(top.share)} całego archiwum`
        + (top.language ? ` · ${top.language}` : "") : "",
      lang_top: lang ? lang.name : "—",
      lang_top_share: lang ? pct(lang.share) : "—",
      streak_word: plural(st.days, "dzień", "dni", "dni"),
      streak_note: (st.days ? `W ${D.year}: od ${dm(st.from)} do ${dm(st.to)}.` : `W ${D.year} bez serii.`)
        + (ast.days > st.days ? ` Rekord wszech czasów: ${fmt(ast.days)} ${plural(ast.days, "dzień", "dni", "dni")} (${ast.from.slice(0, 4)}).` : ""),
      busiest_label: bd ? bd.label : "—",
      busiest_count: bd ? fmt(bd.count) : "—",
      busiest_word: bd ? commitsW(bd.count) + " jednego dnia" : "",
      busiest_repos: bd ? `w: ${bd.repos.join(", ")}` : "",
      peak_hour: ph == null ? "—" : `${String(ph).padStart(2, "0")}:00`,
      clock_note: `Zegar i paski: commity z ${D.year} (czas: ${D.tz}). Nocna zmiana 00–05: ${pct(D.night_share)}, weekendy: ${pct(D.weekend_share)}.`,
      new_word: plural(D.totals.new_repos, "nowe repo", "nowe repo", "nowych repo"),
      quiz_q: D.quiz ? (D.quiz_scope === "year" ? `Które repo miało najwięcej commitów w ${D.year}?` : "Które repo ma najwięcej commitów w historii?") : "Przesłuchanie",
    };
    $$("[data-k]").forEach((e) => { e.textContent = K[e.dataset.k] ?? ""; });
    $$("[data-count]").forEach((e) => {
      const v = get(D, e.dataset.count) || 0;
      e.dataset.target = v;
      e.textContent = STATIC || REDUCED ? fmt(v) : "0";
    });
    if (top) $("#top-name").append(repoName(top, "acc"));
    const fr = $("#first-repo");
    fr.dataset.full = A.first_repo ? A.first_repo.name : "—";
    if (A.first_repo && LINKS && REPO_URL.test(A.first_repo.url || "")) { fr.append(repoName(A.first_repo)); fr.dataset.done = 1; }
    else if (STATIC || REDUCED) fr.textContent = fr.dataset.full;

    years(A.per_year, D.range);
    repos(A.top_repos.slice(0, 6));
    languages(A.languages);
    clock(D.hours, ph);
    weekdays(D.weekdays);
    months(D.per_month);
    newRepos(D.new_repos);
    quiz(D.quiz);
    finale(D, K);
  }

  function years(rows, range) {
    const svg = $("#years");
    const W = 340, H = 260, top = 28, bottom = 28;
    const max = Math.max(...rows.map((r) => r.count), 1);
    const bw = W / Math.max(rows.length, 4);
    const off = (W - bw * rows.length) / 2;
    const partial = range && !String(range.last).endsWith("12-31");
    svg.append(el("line", { class: "axis", x1: 0, x2: W, y1: H - bottom, y2: H - bottom }, 1));
    rows.forEach((r, i) => {
      const h = Math.max(2, ((H - top - bottom) * r.count) / max);
      const x = off + i * bw + bw * 0.2, w = bw * 0.6, y = H - bottom - h;
      let cls = "bar" + (r.count === max ? " top" : "");
      if (partial && i === rows.length - 1) cls += " cur";
      const b = el("rect", { class: cls, x, y, width: w, height: h }, 1);
      b.style.transitionDelay = `${0.3 + i * 0.12}s`;
      svg.append(b);
      const v = el("text", { class: "val", x: x + w / 2, y: y - 8, "text-anchor": "middle" }, 1);
      v.textContent = fmt(r.count);
      svg.append(v);
      const l = el("text", { x: x + w / 2, y: H - 8, "text-anchor": "middle" }, 1);
      l.textContent = rows.length > 6 ? "’" + String(r.year).slice(2) : String(r.year);
      svg.append(l);
    });
  }

  function repos(list) {
    const ol = $("#repos");
    const max = list[0] ? list[0].commits : 1;
    list.forEach((t, i) => {
      const li = el("li", { class: "reveal" });
      li.style.transitionDelay = `${0.15 + i * 0.07}s`;
      li.innerHTML = `<span class="name"></span><span class="cnt num"></span><span class="track"><span class="fill"></span></span>`;
      const nm = $(".name", li);
      nm.append(`${i + 1}. `, repoName(t));
      const tag = [t.language, t.created_year, t.archived ? "archiwum" : ""].filter(Boolean).join(" · ");
      if (tag) { const s = el("small"); s.textContent = tag; nm.append(s); }
      $(".cnt", li).textContent = fmt(t.commits);
      const f = $(".fill", li);
      f.dataset.w = ((100 * t.commits) / max).toFixed(1) + "%";
      f.style.transitionDelay = `${0.3 + i * 0.08}s`;
      ol.append(li);
    });
  }

  function languages(list) {
    const stack = $("#langstack"), leg = $("#langlegend");
    const shown = list.slice(0, 5);
    const rest = list.slice(5).reduce((a, l) => a + l.share, 0);
    const rows = rest > 0 ? [...shown, { name: "pozostałe", share: rest }] : shown;
    const tones = ["var(--acc)", "var(--ink)", "#555", "#8a8780", "#b3ada2", "#cfc9bd"];
    rows.forEach((m, i) => {
      const s = el("span");
      s.dataset.w = (m.share * 100).toFixed(2) + "%";
      s.title = `${m.name}: ${pct(m.share)}`;
      s.style.background = tones[i];
      stack.append(s);
      const li = el("li");
      li.innerHTML = `<i></i><span></span>`;
      $("i", li).style.background = tones[i];
      $("span", li).textContent = `${m.name} · ${pct(m.share)}`;
      leg.append(li);
    });
    stack.setAttribute("aria-label", rows.map((m) => `${m.name}: ${pct(m.share)}`).join(", "));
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
      div.title = `${d.label}: ${fmt(d.count)} ${commitsW(d.count)}`;
      box.append(div);
    });
  }

  function months(list) {
    const ol = $("#months");
    const max = Math.max(...list.map((m) => m.repo_commits), 1);
    const best = list.reduce((a, m) => (m.repo_commits > (a ? a.repo_commits : 0) ? m : a), null);
    list.forEach((m, i) => {
      const li = el("li", { class: "reveal" + (m === best ? " best" : "") + (m.future ? " future" : "") });
      li.style.transitionDelay = `${0.1 + i * 0.04}s`;
      li.innerHTML = `<span class="m"></span><span class="r"></span><span class="c num"></span><span class="t"><span class="fill"></span></span>`;
      $(".m", li).textContent = m.label;
      $(".r", li).textContent = m.repo || (m.future ? "· · ·" : "—");
      $(".c", li).textContent = m.repo ? fmt(m.repo_commits) : "";
      const f = $(".fill", li);
      f.dataset.w = ((100 * m.repo_commits) / max).toFixed(1) + "%";
      f.style.transitionDelay = `${0.3 + i * 0.05}s`;
      ol.append(li);
    });
  }

  function newRepos(list) {
    const box = $("#newrepos");
    if (!list.length) { box.innerHTML = `<p class="mono note">W tym roku żadnej nowej jawnej teczki.</p>`; return; }
    const limit = innerWidth < 600 ? 4 : 6;
    list.slice(0, limit).forEach((c, i) => {
      const d = el("article", { class: "case" });
      d.style.transitionDelay = `${0.25 + i * 0.09}s`;
      d.innerHTML = `<span class="no mono"></span><h3></h3><p class="mono"></p>`;
      $(".no", d).textContent = `NR ${String(i + 1).padStart(3, "0")}`;
      $("h3", d).append(repoName(c));
      $("p", d).textContent = [dm(c.date), c.language, `${fmt(c.commits)} ${commitsW(c.commits)}`, c.archived ? "archiwum" : ""]
        .filter(Boolean).join(" · ");
      box.append(d);
    });
    if (list.length > limit) {
      const p = el("p", { class: "mono note more" });
      p.textContent = `+${fmt(list.length - limit)} w aktach`;
      box.append(p);
    }
  }

  function quiz(q) {
    const box = $("#quiz"), out = $("#quiz-out");
    if (!q) { box.textContent = "Za mało repozytoriów na przesłuchanie."; return; }
    q.options.forEach((o) => {
      const b = el("button", { type: "button" });
      b.textContent = o;
      b.addEventListener("click", () => {
        $$("button", box).forEach((x) => {
          x.disabled = true;
          x.classList.add(x.textContent === q.answer ? "right" : "wrong");
        });
        const hit = o === q.answer;
        out.textContent = `${hit ? "Trafione." : "Pudło."} To ${q.answer} — ${fmt(q.answer_count)} ${commitsW(q.answer_count)}. Główny podejrzany zawsze zostawia najwięcej śladów.`;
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
    const topY = D.top_repos[0];
    const rows = [
      [`Commity ${D.year}`, fmt(D.totals.commits)],
      ["Dni z commitem", fmt(D.totals.active_days)],
      ["Repo roku", topY ? topY.name : "—"],
      ["Rekordowy dzień", D.busiest_day ? `${D.busiest_day.count} · ${dm(D.busiest_day.date)}` : "—"],
      ["Główny język", K.lang_top],
      ["Twoja godzina", K.peak_hour],
    ];
    const dl = $("#summary");
    rows.forEach(([k, v]) => {
      const w = el("div"); const dt = el("dt"); const dd = el("dd");
      dt.textContent = k; dd.textContent = v; w.append(dt, dd); dl.append(w);
    });
    $("#arch-rule").textContent = `Jak to policzyłem: ${a.rule}. ${D.edition}.`
      + (D.year_fallback ? " (Brak commitów w bieżącym roku — pokazuję ostatni rok z commitami.)" : "");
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
    if (REDUCED || e.dataset.done) { if (!e.firstChild) e.textContent = full; return; }
    e.dataset.done = 1; e.textContent = ""; e.classList.add("typing");
    let i = 0;
    const tick = () => {
      e.textContent = full.slice(0, ++i);
      if (i < full.length) setTimeout(tick, 60); else setTimeout(() => e.classList.remove("typing"), 900);
    };
    setTimeout(tick, 700);
  }
  function enter(s) {
    s.classList.add("in");
    $$("[data-count]", s).forEach(countUp);
    $$(".fill, .stack span", s).forEach((f) => { f.style.width = f.dataset.w; });
    $$(".spoke", s).forEach((sp) => { sp.style.strokeDashoffset = 0; });
    const tt = $("#first-repo", s); if (tt) typeTitle(tt);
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
