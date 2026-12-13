/* Dowolne akta — ogólny renderer dla data.json z adapters/any_file. Vanilla JS, zero zależności,
   bez inline script/style (ścisły CSP). Slajdy z <template id="slides">; zostają tylko te, których
   sekcje są w `available` (lustro ANY_SLIDE_PLAN w scripts/build_showcase.py). Przełącznik u góry
   ładuje ./<teczka>/data.json + ./<teczka>/mapping.json i renderuje całość od nowa. */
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
  const pct = (x) => (x > 0 && x < 0.01 ? "<1%" : Math.round((x || 0) * 100) + "%");
  const hh = (h) => (h == null ? "—" : `${String(h).padStart(2, "0")}:00`);
  const MONTH_LOC = ["styczniu", "lutym", "marcu", "kwietniu", "maju", "czerwcu", "lipcu", "sierpniu",
    "wrześniu", "październiku", "listopadzie", "grudniu"];
  const shortDate = (iso) => (iso ? iso.slice(5).split("-").reverse().join(".") : "—");
  const dmy = (iso) => (iso ? iso.split("-").reverse().join(".") : "—");
  const plural = (n, one, few, many) => {
    if (n === 1) return one;
    const d = n % 10, t = n % 100;
    return d >= 2 && d <= 4 && (t < 12 || t > 14) ? few : many;
  };
  const yearsWord = (n) => `${n} ${plural(n, "rok", "lata", "lat")}`;
  const signed = (x) => (x == null ? "—" : (x > 0 ? "+" : x < 0 ? "−" : "±") + pct(Math.abs(x)));

  // Plan slajdów: [id, wszystkie z `available`, choć jedna z `available`]. Lustro ANY_SLIDE_PLAN (build_showcase.py).
  // Co jest „informatywne” (seria ≥ 2, doba ≥ 2, noc > 0, nowe grupy > 0…) liczy tylko extract.py → `available`.
  // Linie w slajdach: element z data-need="a|b" zostaje, gdy choć jedna z sekcji a, b jest w `available`.
  const SLIDES = [
    ["s-cover", [], []], ["s-map", [], []],
    ["s-years", ["per_year"], []], ["s-allgroups", ["top_groups"], []], ["s-allsuspect", ["top_group"], []],
    ["s-allritual", ["rituals"], []], ["s-allrecords", [], ["all_streak", "all_busiest_day", "all_night"]],
    ["s-allclock", ["clock", "weekdays"], []],
    ["s-first", ["first_record"], []],
    ["s-year", [], []], ["s-total", [], []], ["s-months", ["per_month"], []], ["s-amount", ["amount"], []],
    ["s-clock", ["clock"], []],
    ["s-quiz", ["quiz"], []], ["s-suspect", ["top_group"], []], ["s-groups", ["top_groups"], []],
    ["s-ritual", ["rituals"], []],
    ["s-new", ["new_groups"], []], ["s-gom", ["group_of_month"], []], ["s-weekdays", ["weekdays"], []],
    ["s-repeats", ["repeats"], []], ["s-firstlast", ["first_record"], []],
    ["s-night", [], ["streak", "busiest_day", "night"]],
    ["s-finale", ["archetype"], []],
  ];
  const ROLES = [["when", "kiedy"], ["item", "co"], ["group", "grupa"], ["amount", "ile"]];
  const KIND = { csv: "tabela z arkusza", tsv: "tabela TSV", json: "eksport w stylu Notion", jsonl: "log JSON Lines" };

  const TPL = $("#slides");
  const FRAG = TPL.content;
  TPL.remove();                                   // szablon poza DOM (zrzut DOM = tylko wyrenderowane slajdy)
  const TABS = $$('[role="tab"]');
  const SOURCES = TABS.map((b) => b.dataset.src);
  const deck = $("#deck");
  let S = { one: "wpis", few: "wpisy", many: "wpisów" };
  let IO = null;
  let current = null;
  const words = (n) => `${fmt(n)} ${plural(n, S.one, S.few, S.many)}`;

  /* ---------- przełącznik teczek ---------- */
  function setTab(src) {
    TABS.forEach((b) => {
      const on = b.dataset.src === src;
      b.setAttribute("aria-selected", on ? "true" : "false");
      b.tabIndex = on ? 0 : -1;
      if (on) deck.setAttribute("aria-labelledby", b.id);
    });
  }
  TABS.forEach((b, i) => {
    b.addEventListener("click", () => open(b.dataset.src, true));
    b.addEventListener("keydown", (ev) => {
      const k = ev.key;
      let j = null;
      if (k === "ArrowRight" || k === "ArrowDown") j = (i + 1) % TABS.length;
      else if (k === "ArrowLeft" || k === "ArrowUp") j = (i - 1 + TABS.length) % TABS.length;
      else if (k === "Home") j = 0;
      else if (k === "End") j = TABS.length - 1;
      if (j == null) return;
      ev.preventDefault();
      TABS[j].focus();
      open(TABS[j].dataset.src, true);
    });
  });

  async function fetchJSON(url) {
    const r = await fetch(url, { cache: "no-store", credentials: "same-origin" });
    if (!r.ok) throw new Error(`${url}: ${r.status}`);
    return r.json();
  }

  async function open(src, user) {
    if (!SOURCES.includes(src)) src = SOURCES[0];
    if (src === current) return;
    const keep = user ? visibleId() : null;
    setTab(src);
    deck.classList.add("switching");
    try {
      const [D, M] = await Promise.all([fetchJSON(`${src}/data.json`), fetchJSON(`${src}/mapping.json`).catch(() => null)]);
      current = src;
      render(D, M, src);
      if (user) {
        const u = new URL(location.href);
        u.searchParams.set("src", src);
        u.searchParams.delete("switch");
        history.replaceState(null, "", u.pathname + u.search + u.hash);
        $("#status").textContent = `Otwarto teczkę: ${$(`[data-src="${src}"]`).textContent}. ${words(D.totals.records)} w ${D.period_label}.`;
        const target = keep && document.getElementById(keep);
        deck.style.scrollBehavior = "auto";
        deck.scrollTop = target ? target.offsetTop : 0;
        deck.style.scrollBehavior = "";
      }
    } catch (err) {
      const p = el("p", { class: "mono load-error", role: "alert" });
      p.textContent = `Nie udało się otworzyć akt (${String(err)}). Odśwież stronę za chwilę.`;
      document.body.append(p);
    } finally {
      deck.classList.remove("switching");
    }
  }

  function visibleId() {
    const slides = $$(".slide", deck);
    const top = deck.scrollTop + deck.clientHeight / 2;
    const s = slides.find((x) => x.offsetTop <= top && x.offsetTop + x.offsetHeight > top);
    return s ? s.id : null;
  }

  /* ---------- render ---------- */
  function render(D, M, src) {
    S = D.subject || S;
    const av = new Set(D.available || []);
    const A = D.all_time || {};
    deck.replaceChildren(FRAG.cloneNode(true));
    for (const [id, needs, anyOf] of SLIDES) {
      const s = document.getElementById(id);
      if (!s) continue;
      let keep = needs.every((k) => av.has(k)) && (!anyOf.length || anyOf.some((k) => av.has(k)));
      if (id === "s-allritual" && !(A.rituals || []).length) keep = false;
      if (id === "s-ritual" && !(D.rituals || []).length) keep = false;
      if (!keep) s.remove();
    }
    $$("[data-need]", deck).forEach((e) => {          // puste fakty: linia znika, slajd zostaje
      if (!e.dataset.need.split("|").some((k) => av.has(k))) e.remove();
    });
    document.documentElement.dataset.slides = String($$(".slide", deck).length);
    document.documentElement.dataset.src = src;
    fill(D, M || { file: { name: `${src}`, format: D.source && D.source.format }, columns: [], mapping: {} }, src, av);
    wire();
  }

  function fill(D, M, src, av) {
    const synth = !!D.synthetic;
    $("#testdata").hidden = !synth;
    document.documentElement.classList.toggle("testdata-on", synth);
    const A = D.all_time || {};
    const T = D.totals || {};
    const Y = D.period_label || String(D.range.last.slice(0, 4));
    const span = A.first_year === A.last_year ? String(A.first_year) : `${A.first_year}–${A.last_year}`;
    const F = (M.mapping || {}).fields || {};
    const file = M.file || {};
    const fmtName = (file.format || (D.source || {}).format || "").toLowerCase();
    const months = D.per_month || [];
    const full = months.filter((m) => !m.partial);
    const topM = months.length ? months.reduce((a, m) => (m.count > a.count ? m : a), months[0]) : null;
    const nonEmpty = (full.length ? full : months).filter((m) => m.count > 0);
    const avg = Math.round(nonEmpty.reduce((a, m) => a + m.count, 0) / (nonEmpty.length || 1));
    const st = D.longest_streak || {}, ast = A.longest_streak || {};
    const afr = A.first_record, fr = D.first_record, lr = D.last_record;
    const amt = T.amount, aamt = (A.totals || {}).amount;
    const unit = (amt && amt.unit) || D.amount_unit || "";
    const cols = M.columns || [];
    const whenF = Array.isArray(F.when) ? F.when : F.when ? [F.when] : [];
    const used = new Set([...whenF, F.item, F.group, F.amount].filter(Boolean));
    const gom = D.group_of_month || [];
    const K = {
      title: D.title || "Dowolne akta",
      title_word: (D.title || "Dowolne akta").replace(/^Akta:\s*/i, ""),
      slug: src,
      file_name: file.name || src,
      file_ext: fmtName.toUpperCase(),
      file_kind: KIND[fmtName] || "plik",
      file_meta: fmtName === "csv" || fmtName === "tsv"
        ? `separator „${file.delimiter === "\t" ? "TAB" : file.delimiter || ","}” · ${fmt(D.source.rows)} wierszy · ${cols.length} kolumn`
        : `${M.mapping && M.mapping.records_path ? `records_path „${M.mapping.records_path}” · ` : ""}${fmt(D.source.rows)} rekordów · ${cols.length} pól`,
      cols_note: `${cols.length} ${plural(cols.length, "kolumna", "kolumny", "kolumn")} w pliku, ${used.size} w mapowaniu — resztę silnik pomija. Wartości zamazane: na stronę nie trafia żaden wiersz.`,
      mapping_name: `${src}.mapping.json`,
      stamp: synth ? "Dane testowe" : "Ściśle prywatne",
      since: afr ? afr.label : String(A.first_year),
      one: S.one, many: S.many,
      span, year: Y,
      part0: `Dowolne akta · ${file.name || src} · całe akta ${span}`,
      part1: `Część I · Całe akta ${span}`,
      part2: `Część II · Rok ${Y}`,
      group_field: F.group ? `kolumna „${F.group}”` : "grupy",
      item_field: F.item ? `„${F.item}”` : "pozycji",
      amount_field: F.amount ? `„${F.amount}”` : "ile",
      all_years: yearsWord(A.years || 1),
      all_groups_note: "Ze wszystkich lat akt. „od” = rok pierwszego wpisu w grupie.",
      all_tg_peak_year: A.top_group && A.top_group.peak_year ? String(A.top_group.peak_year) : "—",
      all_streak_range: ast.from ? `${dmy(ast.from)} – ${dmy(ast.to)}` : "—",
      all_busiest: A.busiest_day ? A.busiest_day.label : "—",
      all_night_share: pct((A.night || {}).share),
      all_night_note: `${words((A.night || {}).count || 0)} po północy`,
      all_peak_hour: hh(A.peak_hour),
      all_first_when: afr ? `${afr.label}${afr.time ? ", " + afr.time : ""}` : "—",
      range_label: D.range.label,
      edition: D.edition,
      headline: `${words(T.records || 0)} w ${Y} · ${words(((A.totals || {}).records) || 0)} w całych aktach`,
      month_top: topM ? MONTH_LOC[Number(topM.key.slice(5)) - 1] : "—",
      month_avg: words(avg),
      month_top_count: topM ? words(topM.count) : "—",
      month_partial: months.filter((m) => m.partial).map((m) => `${m.label}* — miesiąc niepełny`).join("; "),
      unit: unit ? ` ${unit}` : "",
      amount_avg: amt ? `${String(amt.avg).replace(".", ",")} ${unit}` : "—",
      amount_all: aamt ? `${fmt(aamt.sum)} ${unit}` : "—",
      peak_hour: hh(D.peak_hour),
      clock_note: `Wpisy z ${Y} według godziny (${D.tz || "czas lokalny"}). Najdłuższa wskazówka = Twoja godzina.`,
      tg_peak_month: D.top_group && D.top_group.peak_month ? D.top_group.peak_month.slice(0, 3) : "—",
      new_word: plural((D.new_groups || {}).count || 0, "nowa grupa", "nowe grupy", "nowych grup"),
      gom_head: `${gom.length} ${plural(gom.length, "miesiąc", "miesiące", "miesięcy")} śledztwa`,
      wd_top: D.weekday_top ? D.weekday_top.name : "—",
      repeats_note: (D.privacy || {}).items === "published"
        ? `Pozycje z kolumny „${F.item || "co"}”. ×N = ile razy wróciły w ${Y}.`
        : `Tytuły utajnione mapowaniem (publish_items: false) — widać tylko numery pozycji, nie ich treść.`,
      first_when: fr ? `${fr.label}${fr.time ? ", " + fr.time : ""}` : "—",
      last_when: lr ? `${lr.label}${lr.time ? ", " + lr.time : ""}` : "—",
      streak_range: st.from ? `${dmy(st.from)} – ${dmy(st.to)}` : "—",
      busiest: D.busiest_day ? `${D.busiest_day.label}, ${words(D.busiest_day.count)}` : "—",
      night_note: `Nocna zmiana (00:00–05:00): ${pct((D.night || {}).share)} ${S.many} z ${Y} (${fmt((D.night || {}).count || 0)}).`,
    };
    $$("[data-k]", deck).forEach((e) => { e.textContent = K[e.dataset.k] ?? ""; });
    $$("[data-count]", deck).forEach((e) => {
      const v = get(D, e.dataset.count) || 0;
      e.dataset.target = v;
      e.textContent = REDUCED ? fmt(v) : "0";
    });
    document.title = `${K.title} · ${K.file_name}`;

    mapping(D, M, F, whenF, cols);
    decade(D, A, Y);
    barList($("#all-groups"), A.top_groups || [], (t) => `${fmt(t.count)} · od ${t.since}`, A.rituals);
    suspect(A, "#all-", (t) => `Udział w całych aktach: ${pct(t.share)}. Pierwszy wpis: ${t.first_seen}, ostatni: ${t.last_seen}.` +
      (t.rank2_gap != null ? ` Przewaga nad nr 2: ${words(t.rank2_gap)}.` : ""));
    rituals($('[data-ritual="all"]'), A, "all", Y);
    nightStrip($("#all-nightstrip"), A.hours);
    clock($("#all-clock"), A.hours, A.peak_hour);
    weekdays($("#all-weekdays"), $("#all-wd-note"), A, `${S.many} w aktach`);
    record($("#all-first-title"), $("#all-first-group"), afr);

    yoy(D, av);
    monthChart(months);
    amountYears(A);
    clock($("#clock"), D.hours, D.peak_hour);
    quiz(D.quiz);
    suspect(D, "#", (t) => {
      const second = (D.top_groups || [])[1];
      return `Udział w ${S.many} roku: ${pct(t.share)}. Pierwszy wpis w tym roku: ${t.first_seen}.` +
        (second ? ` Przewaga nad nr 2 (${second.name}): ${fmt(t.rank2_gap)}.` : "");
    });
    barList($("#groups"), D.top_groups || [], (t) => fmt(t.count), D.rituals);
    rituals($('[data-ritual="year"]'), D, "year", Y);
    newGroups(D, Y);
    groupOfMonth(D);
    weekdays($("#weekdays"), $("#wd-note"), D, `${S.many} roku`);
    cases($("#cases"), (D.repeats || {}).top || [], D.rituals);
    record($("#first-title"), $("#first-group"), fr);
    record($("#last-title"), $("#last-group"), lr);
    nightStrip($("#nightstrip"), D.hours);
    streakStrip(D);
    finale(D, K, A, av);
  }

  /* ---------- Rozdział 0: mapowanie ---------- */
  function mapping(D, M, F, whenF, cols) {
    const head = $("#map-cols"), body = $("#map-rows");
    if (!head) return;
    const role = {};
    whenF.forEach((c) => { role[c] = "kiedy"; });
    if (F.item) role[F.item] = "co";
    if (F.group) role[F.group] = "grupa";
    if (F.amount) role[F.amount] = "ile";
    const pick = [whenF[0], F.item, F.group].filter(Boolean);
    for (const c of cols) { if (pick.length >= 3) break; if (!pick.includes(c)) pick.push(c); }
    pick.slice(0, 3).forEach((c) => {
      const th = el("th", { scope: "col" });
      const r = el("span", { class: "role" + (role[c] ? "" : " off") }); r.textContent = role[c] || "pomijana";
      const n = el("span", { class: "cn" }); n.textContent = c;
      th.append(r, n);
      head.append(th);
    });
    [0, 1].forEach((row) => {
      const tr = el("tr");
      pick.slice(0, 3).forEach((c, i) => {
        const td = el("td");
        const m = el("span", { class: `mask w${(c.length + row * 2 + i) % 4}` });
        m.textContent = "█".repeat(4);
        m.setAttribute("aria-label", "wartość zamazana");
        td.append(m);
        tr.append(td);
      });
      body.append(tr);
    });
    const ul = $("#map-arrows");
    const flt = ((M.mapping || {}).filters || []);
    const rows = [
      ["kiedy", whenF.length ? whenF.join(" + ") : null, "wymagane"],
      ["co", F.item, "brak: bez powtórek i rytuałów"],
      ["grupa", F.group, "brak: bez grup, quizu i podejrzanego"],
      ["ile", F.amount ? F.amount + (D.amount_unit ? ` (${D.amount_unit})` : "") : null, "brak → slajd „Rachunek” znika"],
    ];
    flt.forEach((f) => rows.push(["filtr", `${f.field} ${f.in ? "∈" : "∉"} ${(f.in || f.not_in || []).join(", ")}`, ""]));
    rows.forEach(([k, v, miss]) => {
      const li = el("li", { class: v ? "" : "missing" });
      const b = el("b"); b.textContent = k;
      const ar = el("span", { class: "arr", "aria-hidden": "true" }); ar.textContent = "→";
      const c = el("code"); c.textContent = v || "—";
      li.append(b, ar, c);
      if (!v && miss) { const m = el("span", { class: "miss" }); m.textContent = miss; li.append(m); }
      ul.append(li);
    });
    // JSON mapowania: zwięźle, linie z polami ról podświetlone i podpisane
    const pre = $("#map-json");
    const text = pretty(M.mapping || {}, "", 0, "");
    const tags = { when: "kiedy", item: "co", group: "grupa", amount: "ile" };
    text.split("\n").forEach((line) => {
      const m = line.match(/^\s*"(when|item|group|amount)":/);
      const sp = el("span", { class: "ln" + (m ? " hl" : "") });
      sp.textContent = line;
      if (m) { const t = el("span", { class: "tagrole" }); t.textContent = ` ← ${tags[m[1]]}`; sp.append(t); }
      pre.append(sp);
    });
  }

  function pretty(v, ind, depth, key) {
    const one = (x) => (x === null || typeof x !== "object") ? JSON.stringify(x)
      : Array.isArray(x) ? `[${x.map(one).join(", ")}]`
        : `{${Object.entries(x).map(([k, y]) => `${JSON.stringify(k)}: ${one(y)}`).join(", ")}}`;
    if (v === null || typeof v !== "object") return JSON.stringify(v);
    const flat = one(v);
    if (depth > 0 && key !== "fields" && flat.length + ind.length + key.length <= 46) return flat;
    const pad = ind + "  ";
    const items = Array.isArray(v)
      ? v.map((y) => pad + pretty(y, pad, depth + 1, ""))
      : Object.entries(v).map(([k, y]) => `${pad}${JSON.stringify(k)}: ${pretty(y, pad, depth + 1, k)}`);
    return (Array.isArray(v) ? "[" : "{") + "\n" + items.join(",\n") + "\n" + ind + (Array.isArray(v) ? "]" : "}");
  }

  /* ---------- wykresy i listy ---------- */
  function decade(D, A, Y) {
    const ys = A.per_year || D.per_year || [];
    const box = $("#years");
    if (!box || !ys.length) return;
    $("#dec-first").textContent = A.first_year;
    $("#dec-total").textContent = `${words(A.totals.records)} · ${yearsWord(A.years)}` +
      (A.totals.groups ? ` · ${fmt(A.totals.groups)} ${plural(A.totals.groups, "grupa", "grupy", "grup")}` : "");
    const max = Math.max(...ys.map((y) => y.count)) || 1;
    const peak = ys.reduce((a, b) => (b.count > a.count ? b : a));
    box.setAttribute("aria-label", ys.map((y) => `${y.year}: ${y.count}`).join(", "));
    const cur = Number(Y) || null;
    ys.forEach((y, i) => {
      const li = el("li", { class: (y.year === peak.year ? "peak" : "") + (y.year === cur ? " cur" : "") });
      const v = el("b"); v.textContent = fmt(y.count);
      const bar = el("i");
      bar.style.height = `${Math.max(2, Math.round((y.count / max) * 100))}%`;
      bar.style.transitionDelay = `${0.2 + i * 0.07}s`;
      const lab = el("span"); lab.textContent = String(y.year);
      li.append(v, bar, lab);
      box.append(li);
    });
    $("#dec-peak").textContent = `Rekordowy rok: ${peak.year} · ${words(peak.count)}.` +
      (cur ? ` Obrysowany słupek ${cur} to rok, który rozbieramy w części II.` : "");
  }

  function yoy(D, av) {
    const y = D.yoy, box = $("#yoy");
    if (!box || !y || !av.has("yoy")) return;
    const ch = y.change_same_period;
    const b = el("b", { class: ch > 0 ? "up" : ch < 0 ? "down" : "" });
    b.textContent = signed(ch);
    box.append(b, ` vs ${y.prev_year} w tym samym okresie — do ${y.until} ${y.prev_year} było ${fmt(y.prev_same_period)}. Cały ${y.prev_year}: ${fmt(y.prev_total)}.`);
  }

  const ritKey = (r) => `${r.group}\u0000${r.item}`;
  const ritStamp = (txt = "Rytuał") => { const s = el("span", { class: "rit-stamp" }); s.textContent = txt; return s; };

  function barList(ol, list, cnt, rits) {
    if (!ol) return;
    const ritGroups = new Set((rits || []).map((r) => r.group));
    const max = list[0] ? list[0].count : 1;
    list.slice(0, 8).forEach((t, i) => {
      const rit = ritGroups.has(t.name);
      const li = el("li", { class: "reveal" + (rit ? " ritual" : "") });
      li.style.transitionDelay = `${0.15 + i * 0.07}s`;
      li.innerHTML = `<span class="name"><span class="nm"></span></span><span class="cnt num"></span><span class="track"><span class="fill"></span></span>`;
      $(".nm", li).textContent = `${i + 1}. ${t.name}`;
      if (rit) $(".track", li).append(ritStamp("Rytuał w środku"));
      $(".cnt", li).textContent = cnt(t);
      const f = $(".fill", li);
      f.dataset.w = ((100 * t.count) / max).toFixed(1) + "%";
      if (REDUCED) f.style.width = f.dataset.w;
      f.style.transitionDelay = `${0.3 + i * 0.08}s`;
      ol.append(li);
    });
  }

  const ritualWord = (h) => (h >= 5 && h < 12 ? "poranny" : h >= 12 && h < 18 ? "popołudniowy" : h >= 18 ? "wieczorny" : "nocny");
  const ritualPlural = (h) => (h >= 5 && h < 12 ? "poranne" : h >= 12 && h < 18 ? "popołudniowe" : h >= 18 ? "wieczorne" : "nocne");

  function rituals(sec, B, scope, Y) {
    if (!sec) return;
    const list = (B.rituals || []).slice(0, 2);
    const h = list[0].peak_hour;
    $(".rit-head", sec).textContent = list.length > 1 ? "Dwa rytuały" : `Rytuał ${ritualWord(h)}`;
    const box = $(".rituals", sec);
    list.forEach((r) => {
      const art = el("article", { class: "ritual-card" });
      art.innerHTML = `<p class="mono tab"></p><p class="rt"></p><p class="mono rl"></p><ol class="spark" role="img"></ol>`;
      $(".tab", art).append(ritStamp(), " ", r.group || "");
      $(".rt", art).textContent = r.item;
      $(".rl", art).textContent = `${fmt(r.count)}× · zwykle o ${hh(r.peak_hour)} (${ritualWord(r.peak_hour)}) · ${pct(r.share)} wpisów grupy`;
      const sp = $(".spark", art);
      const max = Math.max(...r.series.map((x) => x.count), 1);
      sp.setAttribute("aria-label", r.series.map((x) => `${x.label}: ${x.count}`).join(", "));
      sp.classList.toggle("many", r.series.length > 11);
      r.series.forEach((x) => {
        const li = el("li", { class: x.count === max ? "peak" : "" });
        const b = el("b"); b.textContent = x.count ? fmt(x.count) : "";
        const i = el("i"); i.style.height = `${x.count ? Math.max(4, Math.round((x.count / max) * 100)) : 0}%`;
        const s = el("span"); s.textContent = x.label;
        li.append(b, i, s);
        sp.append(li);
      });
      box.append(art);
    });
    const r0 = list[0];
    $(".rit-note", sec).textContent = scope === "all"
      ? `Od ${r0.first} do ${r0.last}. Rytuał = jedna pozycja to ≥ 60% wpisów swojej grupy (min. 20 razy). ${list.length > 1 ? `Pory: ${list.map((r) => ritualWord(r.peak_hour)).join(" i ")}.` : ""}`
      : `W ${Y}: od ${r0.first} do ${r0.last}. Słupki = wpisy w kolejnych miesiącach.`;
  }

  function newGroups(D, Y) {
    const n = D.new_groups, note = $("#new-note");
    if (!n || !note) return;
    note.textContent = `Grupy, których nie było w aktach przed ${Y}: ${pct(n.share)} grup roku, razem ${words(n.records)}.`;
    barList($("#new-groups"), n.top || [], (t) => fmt(t.count));
  }

  function groupOfMonth(D) {
    const list = D.group_of_month || [], ol = $("#gom");
    if (!ol) return;
    const top = D.top_group ? D.top_group.name : null;
    list.forEach((m) => {
      const li = el("li", { class: (m.name && m.name === top ? "top" : "") + (m.partial ? " partial" : "") });
      li.innerHTML = `<span class="m"></span><span class="n"></span><span class="c num"></span>`;
      $(".m", li).textContent = m.label.slice(0, 3) + (m.partial ? "*" : "");
      $(".m", li).title = m.label;
      $(".n", li).textContent = m.name || "—";
      $(".c", li).textContent = m.count ? fmt(m.count) : "";
      ol.append(li);
    });
    const distinct = new Set(list.map((m) => m.name).filter(Boolean)).size;
    const wins = list.filter((m) => m.name && m.name === top).length;
    $("#gom-note").textContent = `${distinct} ${plural(distinct, "różna grupa", "różne grupy", "różnych grup")} na ${list.length} ${plural(list.length, "miesiąc", "miesiące", "miesięcy")}.` +
      (top ? ` Podejrzany nr 1 wygrał ${wins} ${plural(wins, "miesiąc", "miesiące", "miesięcy")} (wyróżnione).` : "") +
      (list.some((m) => m.partial) ? " * miesiąc niepełny." : "");
  }

  function weekdays(box, note, B, what) {
    if (!box) return;
    const days = B.weekdays || [];
    const max = Math.max(...days.map((d) => d.count), 1);
    box.setAttribute("aria-label", days.map((d) => `${d.label}: ${d.count}`).join(", "));
    days.forEach((d, i) => {
      const li = el("li", { class: d.count === max ? "peak" : "" });
      const v = el("b"); v.textContent = fmt(d.count);
      const bar = el("i");
      bar.style.height = `${Math.max(2, Math.round((d.count / max) * 100))}%`;
      bar.style.transitionDelay = `${0.2 + i * 0.07}s`;
      const lab = el("span"); lab.textContent = d.label;
      li.append(v, bar, lab);
      box.append(li);
    });
    const wt = B.weekday_top;
    note.textContent = wt
      ? `${wt.name[0].toUpperCase() + wt.name.slice(1)} to ${pct(wt.share)} ${what} (${fmt(wt.count)}). Weekend razem: ${pct(B.weekend_share)} — przy równym rozkładzie byłoby 29%.`
      : "";
  }

  function monthChart(months) {
    const svg = $("#months");
    if (!svg || !months.length) return;
    const W = 340, H = 250, top = 26, bottom = 26;
    const max = Math.max(...months.map((m) => m.count), 1);
    const bw = W / months.length;
    svg.append(el("line", { class: "axis", x1: 0, x2: W, y1: H - bottom, y2: H - bottom }, 1));
    const pts = [];
    const small = months.length > 9;
    const maxI = months.findIndex((x) => x.count === max);
    months.forEach((m, i) => {
      const h = ((H - top - bottom) * m.count) / max;
      const x = i * bw + bw * 0.16, w = bw * 0.68, y = H - bottom - h;
      const r = el("rect", { class: "bar" + (m.count === max ? " top" : "") + (m.partial ? " partial" : ""), x, y, width: w, height: h }, 1);
      r.style.transitionDelay = `${0.3 + i * 0.08}s`;
      svg.append(r);
      if (!small || i === maxI || (i % 2 === 0 && Math.abs(i - maxI) > 1)) {
        const v = el("text", { class: "val", x: x + w / 2, y: y - 7, "text-anchor": "middle" }, 1);
        v.textContent = fmt(m.count);
        svg.append(v);
      }
      const l = el("text", { class: small ? "lbl tight" : "lbl", x: x + w / 2, y: H - 8, "text-anchor": "middle" }, 1);
      l.textContent = m.label + (m.partial ? "*" : "");
      svg.append(l);
      if (!m.partial) pts.push([x + w / 2, y]);
    });
    if (pts.length > 1) svg.append(el("path", { class: "line", d: "M" + pts.map((p) => p.join(",")).join(" L") }, 1));
  }

  function amountYears(A) {
    const ol = $("#amount-years");
    if (!ol) return;
    const unit = ((A.totals || {}).amount || {}).unit || "";
    (A.per_year || []).filter((y) => y.amount != null).forEach((y) => {
      const li = el("li", { class: A.peak_year && y.year === A.peak_year.year ? "top" : "" });
      li.innerHTML = `<span class="m"></span><span class="n"></span><span class="c num"></span>`;
      $(".m", li).textContent = String(y.year);
      $(".n", li).textContent = `${fmt(y.amount)} ${unit}`;
      $(".c", li).textContent = words(y.count);
      ol.append(li);
    });
  }

  function clock(svg, hours, peak) {
    if (!svg || !hours) return;
    const max = Math.max(...hours, 1);
    const R0 = 38, RL = 66;
    svg.append(el("circle", { class: "ring", r: R0 - 6 }, 1));
    svg.append(el("circle", { class: "ring", r: R0 + RL + 4, "stroke-dasharray": "2 4" }, 1));
    hours.forEach((v, h) => {
      const a = ((h * 15 - 90) * Math.PI) / 180;
      const len = Math.max(2, (RL * v) / max);
      const s = el("line", {
        class: "spoke" + (h === peak ? " peak" : ""),
        x1: Math.cos(a) * R0, y1: Math.sin(a) * R0, x2: Math.cos(a) * (R0 + len), y2: Math.sin(a) * (R0 + len),
      }, 1);
      const t = el("title", {}, 1); t.textContent = `${hh(h)}: ${fmt(v)}`; s.append(t);
      s.style.strokeDasharray = len;
      s.style.strokeDashoffset = REDUCED ? 0 : len;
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

  function suspect(B, pre, noteFn) {
    const tc = B.top_group, h = $(pre + "suspect");
    if (!h) return;
    if (!tc) { h.textContent = "Brak danych"; return; }
    h.textContent = tc.name;
    const ws = tc.name.replace(/[^\p{L}\p{N} ]/gu, "").split(/\s+/).filter(Boolean);
    $(pre + "initials").textContent = (ws.length > 1 ? ws[0][0] + ws[1][0] : (ws[0] || "?").slice(0, 2)).toUpperCase();
    $(pre + "suspect-note").textContent = noteFn(tc);
  }

  function cases(box, list, rits) {
    if (!box) return;
    if (!list.length) { box.innerHTML = `<p class="mono note">Nic się nie powtórzyło. Czysta kartoteka.</p>`; return; }
    const rk = new Set((rits || []).map(ritKey));
    list.slice(0, 6).forEach((c, i) => {
      const isRit = rk.has(ritKey(c));
      const d = el("article", { class: "case" + (isRit ? " rit" : "") });
      d.style.transitionDelay = `${0.25 + i * 0.09}s`;
      d.innerHTML = `<span class="no mono"></span><h3></h3><p class="mono"></p>`;
      $(".no", d).textContent = `×${fmt(c.count)}`;
      $("h3", d).textContent = c.item;
      if (isRit) $("h3", d).after(ritStamp());
      $("p", d).textContent = c.group || "";
      box.append(d);
    });
  }

  function record(t, meta, r) {
    if (!t) return;
    t.dataset.full = r ? (r.item || "[bez pozycji]") : "[akta utajnione]";
    if (REDUCED) t.textContent = t.dataset.full;
    meta.textContent = r && r.group ? `grupa: ${r.group}` : "";
  }

  function nightStrip(svg, hours) {
    if (!svg || !hours) return;
    const W = 340, H = 70, base = 54, max = Math.max(...hours, 1), bw = W / 24;
    hours.forEach((v, h) => {
      const bh = Math.max(1, ((base - 4) * v) / max);
      const r = el("rect", { class: h < 5 ? "night" : "", x: h * bw + 1, y: base - bh, width: bw - 2, height: bh }, 1);
      const t = el("title", {}, 1); t.textContent = `${hh(h)}: ${fmt(v)}`; r.append(t);
      svg.append(r);
    });
    [0, 5, 12, 18, 23].forEach((h) => {
      const t = el("text", { x: h * bw + bw / 2, y: H - 2, "text-anchor": "middle" }, 1);
      t.textContent = String(h).padStart(2, "0");
      svg.append(t);
    });
  }

  function streakStrip(D) {
    const svg = $("#streak");
    if (!svg) return;
    const start = new Date(D.range.first + "T00:00:00Z"), days = D.range.days;
    const active = new Set(D.active_dates || []);
    const st = D.longest_streak || {};
    const W = 340, step = W / days;
    for (let i = 0; i < days; i++) {
      const iso = new Date(start.getTime() + i * 864e5).toISOString().slice(0, 10);
      const run = st.from && iso >= st.from && iso <= st.to;
      const on = run || active.has(iso);
      const x = (i + 0.5) * step;
      svg.append(el("line", { class: "tick" + (on ? " on" : "") + (run ? " run" : ""), x1: x, x2: x, y1: run ? 2 : 8, y2: 34 }, 1));
    }
    const a = el("text", { x: 0, y: 50 }, 1); a.textContent = shortDate(D.range.first);
    const b = el("text", { x: W, y: 50, "text-anchor": "end" }, 1); b.textContent = shortDate(D.range.last);
    svg.append(a, b);
    svg.setAttribute("aria-label", `Dni z wpisami: ${fmt(D.totals.active_days)} z ${fmt(days)}; najdłuższa seria ${st.days} dni`);
  }

  function quiz(q) {
    const box = $("#quiz"), out = $("#quiz-out");
    if (!box || !q) return;
    q.options.forEach((o) => {
      const b = el("button", { type: "button" });
      b.textContent = o;
      b.addEventListener("click", () => {
        $$("button", box).forEach((x) => {
          x.disabled = true;
          x.classList.add(x.textContent === q.answer ? "right" : "wrong");
        });
        out.textContent = `${o === q.answer ? "Trafione." : "Pudło."} To ${q.answer} — ${words(q.answer_count)}. Pełna kartoteka na kolejnych slajdach.`;
      });
      box.append(b);
    });
    if (params.get("reveal") === "1") $$("button", box)[0].click();
  }

  function finale(D, K, A, av) {
    const a = D.archetype;
    if (!a || !$("#arch-name")) return;
    $("#arch-name").textContent = a.full_name;
    $("#arch-tag").textContent = a.tagline;
    (a.badges || []).forEach((b) => { const li = el("li"); li.textContent = b; $("#arch-badges").append(li); });
    const y = D.yoy;
    // [etykieta, wartość, sekcja] — wiersz bez informatywnej sekcji znika (zamiast „—”, „0” albo „1 dni”)
    const rows = [
      [`${S.many} ${K.year}`, fmt(D.totals.records)],
      [`vs ${y ? y.prev_year : ""}`, y ? signed(y.change_same_period) : "", "yoy"],
      D.totals.amount ? ["Łącznie", `${fmt(D.totals.amount.sum)}${K.unit}`, "amount"] : ["Grupy", fmt(D.totals.groups || 0), "groups"],
      ["Podejrzany nr 1", D.top_group ? D.top_group.name : "", "top_group"],
      ["Twoja godzina", K.peak_hour, "clock"],
      ["Seria", `${fmt((D.longest_streak || {}).days || 0)} dni`, "streak"],
      ["W aktach od", String(A.first_year)],
    ].filter(([, , need]) => !need || av.has(need));
    rows.push(["Plik", K.file_name]);
    const dl = $("#summary");
    rows.forEach(([k, v]) => {
      const w = el("div"); const dt = el("dt"); const dd = el("dd");
      dt.textContent = k; dd.textContent = v; w.append(dt, dd); dl.append(w);
    });
    $("#arch-rule").textContent = `Typ liczony tylko z ${K.year}: ${a.rule}. ${D.edition}.` + (D.synthetic ? " DANE TESTOWE — fikcyjny plik." : "");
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
      if (i < full.length) setTimeout(tick, 35); else setTimeout(() => e.classList.remove("typing"), 900);
    };
    setTimeout(tick, 600);
  }
  function enter(s) {
    s.classList.add("in");
    $$("[data-count]", s).forEach(countUp);
    $$(".fill", s).forEach((f) => { f.style.width = f.dataset.w; });
    $$(".spoke", s).forEach((sp) => { sp.style.strokeDashoffset = 0; });
    $$(".type", s).forEach(typeTitle);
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
    const slides = $$(".slide", deck), dots = $("#dots");
    dots.replaceChildren();
    if (IO) IO.disconnect();
    slides.forEach((s, i) => {
      const p2 = s.classList.contains("part2");
      const a = el("a", { href: "#" + s.id, class: p2 ? "p2" : "p1", "aria-label": `Slajd ${i + 1}: ${s.getAttribute("aria-label")}` });
      if (p2 && i && !slides[i - 1].classList.contains("part2")) a.classList.add("gap");
      a.addEventListener("click", (ev) => { ev.preventDefault(); s.scrollIntoView({ behavior: REDUCED ? "auto" : "smooth" }); });
      dots.append(a);
    });
    const dotEls = $$("a", dots);
    IO = new IntersectionObserver((entries) => {
      entries.forEach((en) => {
        if (!en.isIntersecting) return;
        enter(en.target);
        const i = slides.indexOf(en.target);
        dotEls.forEach((d, j) => d.classList.toggle("on", j === i));
        document.documentElement.classList.toggle("in-part2", en.target.classList.contains("part2"));
      });
    }, { root: deck, threshold: 0.55 });
    slides.forEach((s) => IO.observe(s));
    if (STATIC) slides.forEach(enter);
    if (params.has("check")) {           // test układu: elementy wystające poza slajd (poziomo i pionowo)
      const bad = [];
      slides.forEach((s) => {
        const R = s.getBoundingClientRect();
        $$("*", s).forEach((e) => {
          if (e.closest(".beam, .sheet, .leader")) return;
          const r = e.getBoundingClientRect();
          if (!r.width) return;
          const cls = e.className && (e.className.baseVal ?? e.className);
          if (r.right > R.right + 1 || r.left < R.left - 1) bad.push(`${s.id}:x:${e.tagName}.${cls}`);
          if (r.bottom > R.bottom + 1 || r.top < R.top - 1) bad.push(`${s.id}:y:${e.tagName}.${cls}`);
        });
      });
      document.documentElement.dataset.overflow = JSON.stringify({ vw: innerWidth, deckScrollW: deck.scrollWidth, docScrollW: document.documentElement.scrollWidth, bad });
      let box = $("#check-out");
      if (!box) { box = el("pre", { id: "check-out", class: "check-out" }); document.body.append(box); }
      box.textContent = document.documentElement.dataset.overflow;
    }
    const n = parseInt(params.get("slide") || "0", 10);
    if (n >= 1 && n <= slides.length) {
      deck.style.scrollBehavior = "auto";
      deck.scrollTop = slides[n - 1].offsetTop;
    }
  }

  // Statyczny hosting (np. GitHub Pages): ./<teczka>/data.json leży obok, ścieżki względne, bez logowania.
  const first = SOURCES.includes(params.get("src")) ? params.get("src") : SOURCES[0];
  open(first, false).then(() => {
    const sw = params.get("switch");                 // test/zrzut: przełącz zakładkę jak użytkownik
    if (sw && SOURCES.includes(sw)) $(`[data-src="${sw}"]`).click();
  });
})();
