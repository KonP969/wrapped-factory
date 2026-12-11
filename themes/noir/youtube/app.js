/* YouTube Wrapped — renderer. Vanilla JS, zero zależności, bez inline script/style (ścisły CSP). */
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
  const hh = (h) => (h == null ? "—" : `${String(h).padStart(2, "0")}:00`);
  const MONTH_LOC = ["styczniu", "lutym", "marcu", "kwietniu", "maju", "czerwcu", "lipcu", "sierpniu",
    "wrześniu", "październiku", "listopadzie", "grudniu"];
  const WD_FULL = { pon: "poniedziałek", wt: "wtorek", "śr": "środa", czw: "czwartek", pt: "piątek", sob: "sobota", nd: "niedziela" };
  const shortDate = (iso) => (iso ? iso.slice(5).split("-").reverse().join(".") : "—");
  const plural = (n, one, few, many) => {
    if (n === 1) return one;
    const d = n % 10, t = n % 100;
    return d >= 2 && d <= 4 && (t < 12 || t > 14) ? few : many;
  };

  const films = (n) => `${fmt(n)} ${plural(n, "film", "filmy", "filmów")}`;
  const signed = (x) => (x == null ? "—" : (x > 0 ? "+" : x < 0 ? "−" : "±") + pct(Math.abs(x)));
  const yearsWord = (n) => `${n} ${plural(n, "rok", "lata", "lat")}`;

  const CH_URL = /^https:\/\/www\.youtube\.com\/channel\/UC[A-Za-z0-9_-]{22}$/;
  let SYNTHETIC = false;   // DANE TESTOWE: kanały wymyślone → nazwy bez linków do youtube.com
  // Nazwa kanału jako link do jego strony (tylko zweryfikowany wzorzec /channel/UC…), inaczej zwykły tekst.
  const chLink = (name, url) => {
    if (!name) return document.createTextNode("kanał nieznany");
    if (SYNTHETIC || !url || !CH_URL.test(url)) return document.createTextNode(name);
    const a = el("a", { class: "ch", href: url, target: "_blank", rel: "noopener noreferrer" });
    a.textContent = name;
    return a;
  };
  const ritStamp = () => { const s = el("span", { class: "rit-stamp" }); s.textContent = "Rytuał · 1 film"; return s; };
  const ritualWord = (h) => (h >= 5 && h < 12 ? "poranny" : h >= 12 && h < 18 ? "popołudniowy" : h >= 18 ? "wieczorny" : "nocny");
  const ritualPlural = (h) => (h >= 5 && h < 12 ? "poranne" : h >= 12 && h < 18 ? "popołudniowe" : h >= 18 ? "wieczorne" : "nocne");

  function fill(D) {
    SYNTHETIC = !!D.synthetic;
    if (D.synthetic) {
      $("#testdata").hidden = false;
      document.documentElement.classList.add("testdata-on");
    }
    const months = D.per_month;
    const full = months.filter((m) => !m.partial);
    const topM = months.reduce((a, m) => (m.count > a.count ? m : a), months[0]);
    const nonEmpty = (full.length ? full : months).filter((m) => m.count > 0);
    const avg = Math.round(nonEmpty.reduce((a, m) => a + m.count, 0) / (nonEmpty.length || 1));
    const tc = D.top_channel;
    const fv = D.first_video, lv = D.last_video;
    const st = D.longest_streak;
    const A = D.all_time;
    const afv = A.first_video;
    const Y = D.period_label || String(D.range.last.slice(0, 4));
    const span = `${A.first_year}–${A.last_year}`;
    const lo = D.loyalty;
    const ast = A.longest_streak;
    const allRit = (A.top_channels || []).filter((t) => t.ritual);
    const K = {
      edition: D.edition,
      year: Y,
      span,
      span_short: `${String(A.first_year).slice(2)}–${String(A.last_year).slice(2)}`,
      part1: `Część I · Całe akta ${span}`,
      part2: `Część II · Rok ${Y}`,
      since_month: afv ? afv.date.split(" ").slice(1).join(" ") : String(A.first_year),
      all_years: yearsWord(A.years),
      all_years_word: yearsWord(A.years),
      all_first_when: afv ? `${afv.date}, ${afv.time}` : "—",
      all_tc_peak_year: A.top_channel ? String(A.top_channel.peak_year) : "—",
      all_night_share: pct(A.night.share),
      all_streak_range: ast.from ? `${ast.from.split("-").reverse().join(".")} – ${ast.to.split("-").reverse().join(".")}` : "—",
      all_busiest: A.busiest_day ? A.busiest_day.label : "—",
      all_peak_hour: hh(A.peak_hour),
      all_ritual_note: allRit.length ? `„Rytuał · 1 film” = jeden film to ≥80% odtworzeń kanału — nawyk, nie subskrypcja.` : "",
      range_label: D.range.label,
      range_days: fmt(D.range.days),
      month_top: MONTH_LOC[Number(topM.key.slice(5)) - 1],
      month_top_count: films(topM.count),
      month_avg: fmt(avg),
      month_partial: months.filter((m) => m.partial).map((m) => `${m.label}* — miesiąc niepełny`).join("; "),
      peak_hour: hh(D.peak_hour),
      wd_top: D.weekday_top ? D.weekday_top.name : "—",
      tc_share: tc ? pct(tc.share) : "—",
      tc_peak_month: tc ? tc.peak_month.slice(0, 3) : "—",
      night_share: pct(D.night.share),
      streak_days: fmt(st.days),
      streak_range: st.from ? `${shortDate(st.from)}–${shortDate(st.to)}` : "—",
      busiest: D.busiest_day ? `${D.busiest_day.label}, ${films(D.busiest_day.count)}` : "—",
      first_when: fv ? `${fv.date}, ${fv.time}` : "—",
      last_when: lv ? `${lv.date}, ${lv.time}` : "—",
      loy_span: lo ? `${lo.from_year}–${lo.to_year}` : "lat",
    };
    $$("[data-k]").forEach((e) => { e.textContent = K[e.dataset.k] ?? ""; });
    $$("[data-count]").forEach((e) => {
      const v = get(D, e.dataset.count) || 0;
      e.dataset.target = v;
      e.textContent = REDUCED ? fmt(v) : "0";
    });

    /* część I: całe akta */
    decade(D, A);
    barList($("#all-channels"), A.top_channels, (t) => `${fmt(t.count)} · od ${t.since}`);
    suspect(A, "#all-", (t) =>
      `Udział w całym archiwum: ${pct(t.share)}. Pierwszy kontakt: ${t.first_seen}, ostatni: ${t.last_seen}. ` +
      `${fmt(t.distinct_videos)} różnych filmów; najmocniej w ${t.peak_year}.`);
    cases($("#all-cases"), A.rewatched, A.top_channels);
    rituals($('[data-ritual="all"]'), A, "all", Y);
    nightStrip($("#all-nightstrip"), A.hours);
    clock($("#all-clock"), A.hours, A.peak_hour);
    weekdays($("#all-weekdays"), $("#all-wd-note"), A, "filmów w aktach");
    $("#all-first-title").dataset.full = afv ? afv.title : "[akta utajnione]";
    meta($("#all-first-channel"), afv);

    /* część II: rok */
    yoy(D, Y);
    monthChart(months);
    clock($("#clock"), D.hours, D.peak_hour);
    quiz(D.quiz);
    suspect(D, "#", (t) => {
      const second = D.top_channels[1];
      return `Udział w filmach roku: ${pct(t.share)}. Pierwszy kontakt w tym roku: ${t.first_seen}. ${fmt(t.distinct_videos)} różnych filmów.` +
        (second ? ` Przewaga nad nr 2 (${second.name}): ${fmt(t.rank2_gap)}.` : "");
    });
    barList($("#channels"), D.top_channels, (t) => fmt(t.count));
    rituals($('[data-ritual="year"]'), D, "year", Y);
    newChannels(D, Y);
    channelOfMonth(D);
    weekdays($("#weekdays"), $("#wd-note"), D, "filmów roku");
    cases($("#cases"), D.rewatched, D.top_channels);
    $("#first-title").dataset.full = fv ? fv.title : "[akta utajnione]";
    $("#last-title").dataset.full = lv ? lv.title : "[akta utajnione]";
    meta($("#first-channel"), fv);
    meta($("#last-channel"), lv);
    if (REDUCED) $$(".type").forEach((e) => { e.textContent = e.dataset.full; });
    nightStrip($("#nightstrip"), D.hours);
    streakStrip(D);
    loyalty(D, Y);
    finale(D, K, A);
  }

  function meta(p, v) {
    if (!v || !v.channel) { p.textContent = "kanał nieznany"; return; }
    p.append("kanał: ", chLink(v.channel, v.url));
  }

  function decade(D, A) {
    const ys = A.per_year || D.per_year || [];
    if (!ys.length) return;
    $("#dec-first").textContent = A.first_year;
    $("#dec-total").textContent = `${fmt(A.totals.videos)} filmów · ${yearsWord(A.years)} · ${fmt(A.totals.channels)} kanałów`;
    const max = Math.max(...ys.map((y) => y.count)) || 1;
    const peak = ys.reduce((a, b) => (b.count > a.count ? b : a));
    const box = $("#years");
    box.setAttribute("aria-label", ys.map((y) => `${y.year}: ${y.count}`).join(", "));
    const cur = Number(D.period_label) || null;
    ys.forEach((y, i) => {
      const li = el("li", { class: (y.year === peak.year ? "peak" : "") + (y.year === cur ? " cur" : "") });
      const v = el("b"); v.textContent = y.count >= 1000 ? `${(y.count / 1000).toFixed(1).replace(".", ",")}k` : fmt(y.count);
      const bar = el("i");
      bar.style.height = `${Math.max(2, Math.round((y.count / max) * 100))}%`;
      bar.style.transitionDelay = `${0.2 + i * 0.07}s`;
      const lab = el("span"); lab.textContent = `'${String(y.year).slice(2)}`;
      li.append(v, bar, lab);
      box.append(li);
    });
    $("#dec-peak").textContent = `Rekordowy rok: ${peak.year} · ${films(peak.count)}.` +
      (cur ? ` Obrysowany słupek '${String(cur).slice(2)} to rok, który rozbieramy w części II.` : "");
  }

  function yoy(D, Y) {
    const y = D.yoy, box = $("#yoy");
    if (!y || !y.prev_total) { box.textContent = y ? `Brak filmów z ${y.prev_year} do porównania.` : ""; return; }
    const ch = y.change_same_period;
    const b = el("b", { class: ch > 0 ? "up" : ch < 0 ? "down" : "" });
    b.textContent = signed(ch);
    box.append(b, ` vs ${y.prev_year} w tym samym okresie — do ${y.until} ${y.prev_year} było ${fmt(y.prev_same_period)}. Cały ${y.prev_year}: ${fmt(y.prev_total)}.`);
  }

  function barList(ol, list, cnt) {
    const max = list[0] ? list[0].count : 1;
    list.forEach((t, i) => {
      const li = el("li", { class: "reveal" + (t.ritual ? " ritual" : "") });
      li.style.transitionDelay = `${0.15 + i * 0.07}s`;
      li.innerHTML = `<span class="name"><span class="nm"></span></span><span class="cnt num"></span><span class="track"><span class="fill"></span></span>`;
      $(".nm", li).append(`${i + 1}. `, chLink(t.name, t.url));
      if (t.ritual) $(".track", li).append(ritStamp());   // pieczątka na pasku — nazwa zostaje czytelna
      $(".cnt", li).textContent = cnt(t);
      const f = $(".fill", li);
      f.dataset.w = ((100 * t.count) / max).toFixed(1) + "%";
      if (REDUCED) f.style.width = f.dataset.w;
      f.style.transitionDelay = `${0.3 + i * 0.08}s`;
      ol.append(li);
    });
  }

  function rituals(sec, B, scope, Y) {
    const list = (B.rituals || []).slice(0, 2);
    if (!sec) return;
    if (!list.length) { sec.remove(); return; }
    const h = list[0].peak_hour;
    $(".rit-head", sec).textContent = list.length > 1 ? `Rytuały ${ritualPlural(h)}` : `Rytuał ${ritualWord(h)}`;
    const box = $(".rituals", sec);
    list.forEach((r) => {
      const art = el("article", { class: "ritual-card" });
      art.innerHTML = `<p class="mono tab"></p><p class="rt"></p><p class="mono rl"></p><ol class="spark" role="img"></ol>`;
      $(".tab", art).append(ritStamp(), " ", chLink(r.channel, r.url));
      $(".rt", art).textContent = r.title;
      $(".rl", art).textContent = `${fmt(r.plays)}× · zwykle o ${hh(r.peak_hour)} · ${pct(r.share)} odtworzeń kanału`;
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
      ? `Od ${r0.first} do ${r0.last}. ${list.length > 1 ? "Te kanały wiszą" : "Ten kanał wisi"} w rankingach, bo liczby są prawdziwe — ale to jeden film puszczany jak budzik, nie kanał, który śledzisz.`
      : `W ${Y}: od ${r0.first} do ${r0.last}. Słupki = odtworzenia w kolejnych miesiącach. W rankingu roku oznaczone jako „Rytuał · 1 film”.`;
  }

  function newChannels(D, Y) {
    const n = D.new_channels;
    if (!n) return;
    $("#new-note").textContent = n.count
      ? `Kanały, których nie było w aktach przed ${Y}: ${pct(n.share)} wszystkich kanałów roku, razem ${films(n.videos)}. Najmocniejsze nowe tropy:`
      : `Ani jednego nowego kanału w ${Y} — sami starzy znajomi.`;
    barList($("#new-channels"), n.top, (t) => fmt(t.count));
  }

  function channelOfMonth(D) {
    const list = D.channel_of_month || [], ol = $("#com");
    const top = D.top_channel ? D.top_channel.name : null;
    list.forEach((m) => {
      const li = el("li", { class: (m.name && m.name === top ? "top" : "") + (m.partial ? " partial" : "") });
      li.innerHTML = `<span class="m"></span><span class="n"></span><span class="c num"></span>`;
      $(".m", li).textContent = m.label.slice(0, 3) + (m.partial ? "*" : "");
      $(".m", li).title = m.label;
      if (m.name) $(".n", li).append(chLink(m.name, m.url)); else $(".n", li).textContent = "—";
      $(".c", li).textContent = m.count ? fmt(m.count) : "";
      ol.append(li);
    });
    const distinct = new Set(list.map((m) => m.name).filter(Boolean)).size;
    const topWins = list.filter((m) => m.name && m.name === top).length;
    $("#com-note").textContent = `${distinct} ${plural(distinct, "różny kanał", "różne kanały", "różnych kanałów")} na ${list.length} miesięcy.` +
      (top ? ` Podejrzany nr 1 wygrał ${topWins} ${plural(topWins, "miesiąc", "miesiące", "miesięcy")} (czerwone).` : "") +
      (list.some((m) => m.partial) ? " * miesiąc niepełny." : "");
  }

  function weekdays(box, note, B, what) {
    const days = B.weekdays;
    const max = Math.max(...days.map((d) => d.count), 1);
    box.setAttribute("aria-label", days.map((d) => `${d.label}: ${d.count}`).join(", "));
    days.forEach((d, i) => {
      const li = el("li", { class: d.count === max ? "peak" : "" });
      const v = el("b"); v.textContent = d.count >= 10000 ? `${(d.count / 1000).toFixed(1).replace(".", ",")}k` : fmt(d.count);
      const bar = el("i");
      bar.style.height = `${Math.max(2, Math.round((d.count / max) * 100))}%`;
      bar.style.transitionDelay = `${0.2 + i * 0.07}s`;
      const lab = el("span"); lab.textContent = d.label;
      li.append(v, bar, lab);
      box.append(li);
    });
    const wt = B.weekday_top;
    const total = days.reduce((a, d) => a + d.count, 0) || 1;
    const weekend = (days[5].count + days[6].count) / total;
    note.textContent = wt
      ? `${wt.name[0].toUpperCase() + wt.name.slice(1)} to ${pct(wt.share)} ${what} (${fmt(wt.count)}). Weekend razem: ${pct(weekend)} — przy równym rozkładzie byłoby 29%.`
      : "";
  }

  function loyalty(D, Y) {
    const lo = D.loyalty, ol = $("#loyal");
    if (!lo) {
      $("#loy-count").textContent = "0";
      $("#loy-note").textContent = "Archiwum jest za krótkie, żeby mówić o wierności od lat.";
      return;
    }
    $("#loy-count").textContent = `${lo.count}`;
    lo.channels.forEach((r, i) => {
      const li = el("li", { class: r.loyal ? "top" : "" });
      li.innerHTML = `<span class="m"></span><span class="n"></span><span class="c"></span>`;
      $(".m", li).textContent = `${i + 1}.`;
      $(".n", li).append(chLink(r.name, r.url));
      $(".c", li).textContent = r.loyal ? `✓ od ${r.since}` : `od ${r.since}`;
      ol.append(li);
    });
    const fresh = lo.channels.filter((r) => r.since === Number(Y)).length;
    $("#loy-note").textContent = `Czerwone: kanały, które oglądałeś już w latach ${lo.from_year}–${lo.to_year}.` +
      (fresh ? ` ${fresh} z top 10 to znajomości dopiero z ${Y}.` : "");
  }

  function monthChart(months) {
    const svg = $("#months");
    const W = 340, H = 250, top = 26, bottom = 26;
    const max = Math.max(...months.map((m) => m.count), 1);
    const bw = W / months.length;
    svg.append(el("line", { class: "axis", x1: 0, x2: W, y1: H - bottom, y2: H - bottom }, 1));
    const pts = [];
    const small = months.length > 9;
    months.forEach((m, i) => {
      const h = ((H - top - bottom) * m.count) / max;
      const x = i * bw + bw * 0.16, w = bw * 0.68, y = H - bottom - h;
      const r = el("rect", { class: "bar" + (m.count === max ? " top" : "") + (m.partial ? " partial" : ""), x, y, width: w, height: h }, 1);
      r.style.transitionDelay = `${0.3 + i * 0.08}s`;
      svg.append(r);
      const maxI = months.findIndex((x) => x.count === max);
      if (!small || i === maxI || (i % 2 === 0 && Math.abs(i - maxI) > 1)) {   // co drugi + rekord, bez sąsiadów rekordu
        const v = el("text", { class: "val", x: x + w / 2, y: y - 7, "text-anchor": "middle" }, 1);
        v.textContent = fmt(m.count);
        svg.append(v);
      }
      const l = el("text", { class: small ? "lbl tight" : "lbl", x: x + w / 2, y: H - 8, "text-anchor": "middle" }, 1);
      l.textContent = m.label + (m.partial ? "*" : "");
      svg.append(l);
      if (m.partial) return;   // linia trendu tylko przez pełne miesiące
      pts.push([x + w / 2, y]);
    });
    svg.append(el("path", { class: "line", d: "M" + pts.map((p) => p.join(",")).join(" L") }, 1));
  }

  function clock(svg, hours, peak) {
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
    const tc = B.top_channel, h = $(pre + "suspect");
    if (!tc) { h.textContent = "Brak danych"; return; }
    h.append(chLink(tc.name, tc.url));
    if (tc.ritual) h.parentElement.append(Object.assign(ritStamp(), { className: "rit-stamp on-card" }));
    const words = tc.name.replace(/[^\p{L}\p{N} ]/gu, "").split(/\s+/).filter(Boolean);
    $(pre + "initials").textContent = (words.length > 1 ? words[0][0] + words[1][0] : (words[0] || "?").slice(0, 2)).toUpperCase();
    $(pre + "suspect-note").textContent = noteFn(tc);
  }

  function cases(box, list, tops) {
    if (!list.length) { box.innerHTML = `<p class="mono note">Żadnego filmu nie obejrzałeś dwa razy. Czysta kartoteka.</p>`; return; }
    const rit = new Set((tops || []).filter((t) => t.ritual).map((t) => `${t.name}\u0000${t.ritual.title}`));
    list.forEach((c, i) => {
      const isRit = rit.has(`${c.channel}\u0000${c.title}`);
      const d = el("article", { class: "case" + (isRit ? " rit" : "") });
      d.style.transitionDelay = `${0.25 + i * 0.09}s`;
      d.innerHTML = `<span class="no mono"></span><h3></h3><p class="mono"></p>`;
      $(".no", d).textContent = `×${fmt(c.count)}`;
      $("h3", d).textContent = c.title;
      if (isRit) $("h3", d).after(ritStamp());
      $("p", d).append(chLink(c.channel, c.url));
      box.append(d);
    });
  }

  function nightStrip(svg, hours) {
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
    // każdy dzień okresu = kreska; jasna = był film, czerwona = najdłuższa seria
    const svg = $("#streak");
    const start = new Date(D.range.first + "T00:00:00Z"), days = D.range.days;
    const active = new Set(D.active_dates || []);
    const st = D.longest_streak;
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
    svg.setAttribute("aria-label", `Dni z filmami: ${fmt(D.totals.active_days)} z ${fmt(days)}; najdłuższa seria ${st.days} dni`);
  }

  function quiz(q) {
    const box = $("#quiz"), out = $("#quiz-out");
    if (!q) { box.textContent = "Za mało kanałów na przesłuchanie."; return; }
    q.options.forEach((o) => {
      const b = el("button", { type: "button" });
      b.textContent = o;
      b.addEventListener("click", () => {
        $$("button", box).forEach((x) => {
          x.disabled = true;
          x.classList.add(x.textContent === q.answer ? "right" : "wrong");
        });
        out.textContent = `${o === q.answer ? "Trafione." : "Pudło."} To ${q.answer} — ${fmt(q.answer_count)} ${plural(q.answer_count, "film", "filmy", "filmów")}. Pełna kartoteka na kolejnych slajdach.`;
      });
      box.append(b);
    });
    if (params.get("reveal") === "1") $$("button", box)[0].click();
  }

  function finale(D, K, A) {
    const a = D.archetype;
    $("#arch-name").textContent = a.full_name;
    $("#arch-tag").textContent = a.tagline;
    a.badges.forEach((b) => { const li = el("li"); li.textContent = b; $("#arch-badges").append(li); });
    const y = D.yoy;
    const rows = [
      [`Filmy ${K.year}`, fmt(D.totals.videos)],
      [`vs ${y ? y.prev_year : "rok wcześniej"}`, y && y.prev_same_period ? signed(y.change_same_period) : "—"],
      [`Kanały ${K.year}`, fmt(D.totals.channels)],
      ["Nowe kanały", D.new_channels ? fmt(D.new_channels.count) : "—"],
      ["Podejrzany nr 1", D.top_channel ? D.top_channel.name : "—"],
      ["Twoja godzina", K.peak_hour],
      ["Seria", `${fmt(D.longest_streak.days)} dni`],
      ["Na YouTube od", String(A.first_year)],
    ];
    const dl = $("#summary");
    rows.forEach(([k, v]) => {
      const w = el("div"); const dt = el("dt"); const dd = el("dd");
      dt.textContent = k; dd.textContent = v; w.append(dt, dd); dl.append(w);
    });
    $("#arch-rule").textContent = `Typ liczony tylko z ${K.year}: ${a.rule}. ${D.edition}.` + (D.synthetic ? " DANE TESTOWE — nie Twoja historia." : "");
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
    const slides = $$(".slide"), dots = $("#dots");
    slides.forEach((s, i) => {
      const p2 = s.classList.contains("part2");
      const a = el("a", { href: "#" + s.id, class: p2 ? "p2" : "p1", "aria-label": `Slajd ${i + 1}: ${s.getAttribute("aria-label")}` });
      if (p2 && i && !slides[i - 1].classList.contains("part2")) a.classList.add("gap");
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
        document.documentElement.classList.toggle("in-part2", en.target.classList.contains("part2"));
      });
    }, { root: $("#deck"), threshold: 0.55 });
    slides.forEach((s) => io.observe(s));

    if (STATIC) slides.forEach(enter);
    if (params.has("check")) {           // test układu: elementy wystające poza slajd (poziomo i pionowo)
      const bad = [];
      slides.forEach((s) => {
        const R = s.getBoundingClientRect();
        $$("*", s).forEach((e) => {
          if (e.closest(".beam, .screen")) return;
          const r = e.getBoundingClientRect();
          if (!r.width) return;
          const cls = e.className && (e.className.baseVal ?? e.className);
          if (r.right > R.right + 1 || r.left < R.left - 1) bad.push(`${s.id}:x:${e.tagName}.${cls}`);
          if (r.bottom > R.bottom + 1 || r.top < R.top - 1) bad.push(`${s.id}:y:${e.tagName}.${cls}`);
        });
      });
      const deck = $("#deck");
      document.documentElement.dataset.overflow = JSON.stringify({ vw: innerWidth, deckScrollW: deck.scrollWidth, docScrollW: document.documentElement.scrollWidth, bad });
      const box = el("pre", { id: "check-out", class: "check-out" });
      box.textContent = document.documentElement.dataset.overflow;
      document.body.append(box);
    }
    const n = parseInt(params.get("slide") || "0", 10);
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
