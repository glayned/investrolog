(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const page = document.querySelector("[data-radar]").dataset.radar;
  const dayMs = 86400000;
  const moscow = "Europe/Moscow";
  const format = (date, options) => new Date(date).toLocaleString("ru", { timeZone: moscow, ...options });
  const dateLabel = (date) => format(date, { day: "numeric", month: "short" }).replace(/\.$/, "");
  const fullDate = (date) => format(date, { day: "numeric", month: "short", year: "numeric" });
  const stamp = (date) =>
    dateLabel(date) + " · " + format(date, { hour: "2-digit", minute: "2-digit" }) + " МСК";
  const number = (value) => value.toLocaleString("ru");
  const signed = (value) => (value > 0 ? "+" : value < 0 ? "−" : "") + number(Math.abs(value));
  const percent = (value) =>
    value.toLocaleString("ru", { minimumFractionDigits: 1, maximumFractionDigits: 1 }) + "%";
  const rate = (value) => value.toFixed(2).replace(".", ",");
  const set = (id, text) => {
    $(id).textContent = text;
  };
  function element(tag, text, className) {
    const el = document.createElement(tag);
    el.textContent = text;
    if (className) el.className = className;
    return el;
  }
  function notice(text) {
    $("radarStatus").append(element("p", text));
  }
  const feeds = new Map();
  function load(name) {
    if (!feeds.has(name)) {
      feeds.set(
        name,
        fetch("/next/" + name + ".json", { cache: "no-cache" }).then((response) => {
          if (!response.ok) throw new Error(name);
          return response.json();
        }),
      );
    }
    return feeds.get(name);
  }
  function track(event, extra = {}) {
    window.umami?.track?.("radar_" + event, { page, ...extra });
  }
  document.addEventListener("click", (event) => {
    const link = event.target.closest("a");
    if (!link || link.origin !== location.origin) return;
    if (link.pathname.startsWith("/radar/") && link.closest("main, dialog"))
      track("section", { destination: link.pathname });
    if (link.pathname === "/terminal/") track("terminal");
    if (link.pathname.startsWith("/markets/")) track("matrix", { market: link.pathname.split("/")[2] });
    if (link.hash === "#demo") track("demo");
    if (link.pathname === "/ng-moex/") track("calculator");
  });

  // Archive filenames are trading dates. Only captured_at can place a snapshot
  // on the correct side of a publication, especially around holidays.
  async function snapshots(at) {
    const { days } = await load("archive/index");
    if (at > Date.now()) return [await load("archive/" + days.at(-1))];
    const nearby = days.filter((day) => Math.abs(Date.parse(day) - at) < 5 * dayMs);
    const candidates = await Promise.all(nearby.map((day) => load("archive/" + day).catch(() => null)));
    const valid = candidates
      .filter(Boolean)
      .sort((a, b) => Date.parse(a.captured_at) - Date.parse(b.captured_at));
    return [
      valid.filter((s) => Date.parse(s.captured_at) < at).at(-1),
      valid.find((s) => Date.parse(s.captured_at) >= at),
    ];
  }
  const layers = {
    cot: "COT",
    options: "Опционы",
    sentiment: "Сентимент",
    flow: "Поток",
    levels: "Уровни",
    moex: "MOEX",
    vol: "Волатильность",
  };
  const signals = { 1: "Вверх", 0: "Нейтрально", "-1": "Вниз" };
  const metric = (cell) => cell?.metric?.ru ?? cell?.metric ?? "—";
  function layerSummary(snapshot, symbol) {
    const cells = snapshot.markets[symbol]?.cells;
    if (!cells) return "Нет снимка по инструменту.";
    return ["flow", "levels"]
      .map((key) => {
        const cell = cells[key];
        const date = snapshot.layers[key]?.report_date;
        if (!cell || !date) return layers[key] + " — нет данных.";
        return (
          layers[key] +
          " (" +
          dateLabel(date) +
          ") — " +
          metric(cell) +
          ", сигнал " +
          (signals[cell.signal] || "—").toLowerCase() +
          "."
        );
      })
      .join(" ");
  }
  async function metalsMatrix() {
    const { days } = await load("archive/index");
    const snap = await load("archive/" + days.at(-1));
    set(
      "matrixTime",
      "Снимок " + stamp(snap.captured_at) + ". Сравните поток сделок с положением цены относительно VWAP.",
    );
    for (const symbol of ["GC", "SI"]) set(symbol.toLowerCase(), layerSummary(snap, symbol));
    if (Date.now() - Date.parse(snap.captured_at) > 4 * dayMs)
      notice("Матрица устарела. Последний снимок за " + fullDate(snap.captured_at) + ".");
  }

  function gasSummary(feed) {
    const [week, volume, avg] = feed.weeks.at(-1);
    const pending = Date.now() >= Date.parse(feed.next);
    set("gasTime", pending ? "Ждём данные EIA" : "EIA · " + stamp(feed.next));
    set("gasPct", (volume > avg ? "+" : "") + percent((volume / avg - 1) * 100));
    set("gasSpan", "Отклонение от нормы за 12 недель по " + dateLabel(week));
    let note =
      "За неделю по " +
      fullDate(week) +
      " запасы составили " +
      number(volume) +
      " Bcf. Разница с нормой " +
      signed(volume - avg) +
      " Bcf.";
    if (feed.nextAverage != null && !pending)
      note +=
        " Для сохранения этой разницы недельное изменение должно составить " +
        signed(feed.nextAverage - avg) +
        " Bcf.";
    set("gasNote", note);
    new ResizeObserver(() =>
      trend(
        $("gasTrend"),
        feed.weeks.slice(-12).map((row) => row[1] - row[2]),
      ),
    ).observe($("gasTrend"));
  }
  function simulator(feed) {
    const [, volume, avg] = feed.weeks.at(-1);
    const threshold = feed.nextAverage - avg;
    const slider = $("draw");
    set("nextRelease", stamp(feed.next));
    if (!feed.nextAverage || Date.now() >= Date.parse(feed.next)) {
      $("simulator").hidden = true;
      set(
        "scenarioIntro",
        !feed.nextAverage
          ? "Ожидаем новую пятилетнюю норму EIA."
          : "Ожидаем публикацию данных. Ниже доступны последние снимки матрицы.",
      );
      return;
    }
    set(
      "scenarioIntro",
      "При изменении на " +
        signed(threshold) +
        " Bcf разница с нормой сохранится. Проверьте свой сценарий отбора (−) или закачки (+).",
    );
    set("threshold", "Порог " + signed(threshold));
    slider.value = threshold < 0 ? -150 : 75;
    function recalculate() {
      const change = Number(slider.value);
      const balance = volume + change;
      const delta = change - threshold;
      set("amount", signed(change) + " Bcf");
      set("balance", number(balance));
      set("over", signed(balance - feed.nextAverage));
      set(
        "impact",
        delta === 0
          ? "Отклонение от нормы сохранится."
          : "Запасы относительно нормы " +
              (delta > 0 ? "вырастут" : "снизятся") +
              " на " +
              number(Math.abs(delta)) +
              " Bcf.",
      );
    }
    slider.oninput = recalculate;
    slider.onchange = () => track("scenario");
    $("threshold").onclick = () => {
      slider.value = threshold;
      recalculate();
      track("threshold");
    };
    recalculate();
  }

  function gasPage(feed) {
    const historyData = feed.weeks;
    const last = historyData.length - 1;
    const reports = [feed.next, ...feed.releases.slice().reverse()].map((time, i) => ({
      time,
      index: last - Math.max(0, i - 1),
    }));
    let active = 0,
      range = 26,
      expanded = false,
      points = [],
      inspect = -1;
    $("gasPanels").hidden = false;
    simulator(feed);
    reports.forEach(({ time, index }, i) => {
      const button = element("button", "", "release");
      const label = element("span", "");
      label.append(
        element("strong", dateLabel(time)),
        element("small", i ? "Отчёт EIA" : Date.now() < Date.parse(time) ? "Ближайший" : "Ждём данные"),
      );
      button.append(
        label,
        element(
          "span",
          i
            ? signed(historyData[index][3]) + " Bcf"
            : format(time, { hour: "2-digit", minute: "2-digit" }) + " МСК",
          "number",
        ),
      );
      button.onclick = () => {
        select(i);
        track("report", { date: time.slice(0, 10) });
      };
      $("dates").append(button);
    });
    function select(i) {
      active = i;
      const { time, index } = reports[i];
      [...$("dates").children].forEach((b, j) => b.setAttribute("aria-pressed", i === j));
      const [date, volume, average, change] = historyData[index];
      set("asof", "Неделя по " + fullDate(date) + " · Отчёт от " + dateLabel(reports[i || 1].time));
      set("total", number(volume));
      set("change", signed(change));
      set("surplus", (volume > average ? "+" : "") + percent((volume / average - 1) * 100));
      $("scenario").hidden = i !== 0;
      $("released").hidden = i === 0;
      if (i) {
        const previous = historyData[index - 1];
        const delta = volume - average - (previous[1] - previous[2]);
        set("releaseTime", "Отчёт · " + stamp(time));
        set(
          "eventFact",
          change === 0 ? "Запасы не изменились" : "Изменение запасов за неделю " + signed(change) + " Bcf",
        );
        set("eventStory", "Неделей ранее изменение составило " + signed(previous[3]) + " Bcf.");
        set("norm", number(average));
        set("excess", signed(volume - average));
        set("relative", "Недельное изменение относительно сезонной нормы " + signed(delta) + " Bcf.");
      }
      drawChart();
      review();
    }
    function cell(snapshot, key, signalOnly) {
      const value = snapshot?.markets.NG?.cells[key];
      if (!value) return element("td", "—");
      const signal = signals[value.signal] || "Контекст";
      const td = element(
        "td",
        signalOnly ? signal : metric(value),
        value.signal > 0 ? "pos" : value.signal < 0 ? "neg" : "",
      );
      const date = snapshot.layers[key]?.report_date;
      if (!signalOnly && (active || expanded)) {
        td.append(
          element(
            "small",
            [active ? signal : "", expanded && date ? dateLabel(date) : ""].filter(Boolean).join(" · "),
          ),
        );
      }
      return td;
    }
    let reviewVersion = 0;
    async function review() {
      const version = ++reviewVersion;
      const { time } = reports[active];
      set("reviewHeading", active ? "NG до и после отчёта" : "NG перед отчётом");
      set("when", "Публикация · " + stamp(time));
      set("before", "До");
      set("after", active ? "После" : "Сигнал");
      set("expand", expanded ? "Свернуть" : "Все 7 слоёв");
      $("expand").setAttribute("aria-expanded", expanded);
      set("question", active ? "Сравнение снимков" : "Что проверить после выхода");
      set("answer", "Загружаем снимки…");
      set("other", active ? "К следующему отчёту" : "До и после · " + dateLabel(reports[1].time));
      $("cells").replaceChildren();
      const [before, after] = await snapshots(Date.parse(time)).catch(() => []);
      if (version !== reviewVersion) return;
      if (before) set("before", (active ? "До · " : "") + stamp(before.captured_at));
      if (active && after) set("after", "После · " + stamp(after.captured_at));
      for (const key of expanded ? Object.keys(layers) : ["flow", "levels", "sentiment"]) {
        const row = $("cells").insertRow();
        row.insertCell().textContent = layers[key];
        row.append(cell(before, key), cell(active ? after : before, key, !active));
      }
      let answer = "Сравните поток сделок и положение цены относительно VWAP после выхода отчёта.";
      if (!before) answer = "В архиве нет близкого снимка до релиза.";
      else if (active) answer = after ? layerSummary(after, "NG") : "Снимок после релиза пока недоступен.";
      set("answer", answer);
    }
    $("expand").onclick = () => {
      expanded = !expanded;
      review();
    };
    $("other").onclick = () => {
      expanded = !active;
      select(active ? 0 : 1);
      $(active ? "review" : "dates").scrollIntoView();
    };
    $("showReview").onclick = () => {
      expanded = true;
      review();
      $("review").scrollIntoView();
      track("compare");
    };
    for (const btn of $("period").children)
      btn.onclick = () => {
        range = +btn.dataset.n;
        drawChart();
      };
    function drawChart() {
      for (const b of $("period").children) b.setAttribute("aria-pressed", range === +b.dataset.n);
      const last = reports[active].index;
      const data = historyData.slice(Math.max(0, last - range + 1), last + 1);
      const width = $("plot").clientWidth,
        height = $("plot").clientHeight;
      if (!width) return;
      const left = 44,
        right = width - 10,
        bottom = height - 25,
        top = 13;
      const values = data.flatMap((d) => d.slice(1, 3));
      const step = range === 52 ? 600 : range === 26 ? 400 : 200;
      const lo = Math.floor(Math.min(...values) / step) * step;
      const hi = Math.ceil(Math.max(...values) / step) * step;
      const x = (i) => left + ((right - left) * i) / (data.length - 1);
      const y = (v) => bottom - ((v - lo) * (bottom - top)) / (hi - lo);
      points = data.map(([date, val, avg], i) => ({ date, val, avg, x: x(i), y: y(val), ya: y(avg) }));
      let svg =
        '<defs><linearGradient id="fill" x2="0" y2="1"><stop stop-color="var(--signal-accent)" stop-opacity=".22"/><stop offset="1" stop-color="var(--signal-accent)" stop-opacity="0"/></linearGradient></defs>';
      function text(x, y, anchor, value) {
        return (
          '<text x="' +
          x +
          '" y="' +
          y +
          '" text-anchor="' +
          anchor +
          '" font-family="IBM Plex Mono" font-size="11" fill="var(--text-secondary)">' +
          value +
          "</text>"
        );
      }
      for (let t = lo; t <= hi; t += step) {
        svg +=
          '<path d="M' +
          left +
          " " +
          y(t) +
          "H" +
          right +
          '" stroke="var(--border)" stroke-dasharray="3 4"/>' +
          text(0, y(t) + 4, "start", number(t));
      }
      const n = width > 460 ? 6 : 4;
      for (let i = 0; i < n; i++) {
        const point = points[Math.round(((data.length - 1) * i) / (n - 1))];
        svg += text(
          point.x,
          height - 3,
          i === 0 ? "start" : i === n - 1 ? "end" : "middle",
          dateLabel(point.date),
        );
      }
      const path = (key) => "M" + points.map((p) => p.x + "," + p[key]).join(" L");
      svg += '<path d="' + path("y") + "V" + bottom + "H" + left + 'Z" fill="url(#fill)"/>';
      svg +=
        '<path d="' +
        path("ya") +
        '" stroke="var(--text-secondary)" fill="none" stroke-dasharray="5 4" stroke-width="1.7"/>';
      svg +=
        '<path d="' +
        path("y") +
        '" stroke="var(--signal-accent)" stroke-linejoin="round" fill="none" stroke-width="2.5"/>';
      const end = points.at(-1);
      svg +=
        '<circle cx="' +
        end.x +
        '" cy="' +
        end.y +
        '" r="7" fill="var(--signal-accent)" opacity=".2"/><circle cx="' +
        end.x +
        '" cy="' +
        end.y +
        '" r="3.8" fill="var(--signal-accent)"/><g id="marker"></g>';
      $("graph").innerHTML = svg;
      hideTip();
    }
    function hideTip() {
      inspect = -1;
      $("tip").hidden = true;
      $("marker")?.replaceChildren();
    }
    function showPoint(index) {
      inspect = Math.max(0, Math.min(points.length - 1, index));
      const p = points[inspect],
        tip = $("tip");
      $("marker").innerHTML =
        '<path d="M' +
        p.x +
        " 8V" +
        ($("plot").clientHeight - 25) +
        '" stroke="var(--text-secondary)" stroke-dasharray="3 4"/><circle cx="' +
        p.x +
        '" cy="' +
        p.y +
        '" r="4" fill="var(--signal-accent)"/><circle cx="' +
        p.x +
        '" cy="' +
        p.ya +
        '" r="4" fill="var(--text-secondary)"/>';
      tip.innerHTML =
        "<b>" +
        fullDate(p.date) +
        "</b><br>Запасы · " +
        number(p.val) +
        " Bcf<br>Норма · " +
        number(p.avg) +
        " Bcf<br>Разница · " +
        signed(p.val - p.avg) +
        " Bcf";
      tip.hidden = false;
      tip.style.left =
        Math.max(
          0,
          Math.min(
            $("plot").clientWidth - tip.offsetWidth,
            p.x > $("plot").clientWidth / 2 ? p.x - tip.offsetWidth - 10 : p.x + 10,
          ),
        ) + "px";
    }
    function pointAt(e) {
      const x = e.clientX - $("plot").getBoundingClientRect().left;
      showPoint(Math.round((x - points[0].x) / (points[1].x - points[0].x)));
    }
    $("plot").onpointermove = pointAt;
    $("plot").onpointerdown = pointAt;
    $("plot").onpointerleave = (e) => {
      if (e.pointerType === "mouse") hideTip();
    };
    $("plot").onblur = hideTip;
    document.addEventListener("pointerdown", (e) => {
      if (!$("plot").contains(e.target)) hideTip();
    });
    $("plot").onkeydown = (e) => {
      if (e.key === "Escape") hideTip();
      if (["ArrowLeft", "ArrowRight"].includes(e.key)) {
        e.preventDefault();
        showPoint(inspect < 0 ? points.length - 1 : inspect + (e.key === "ArrowLeft" ? -1 : 1));
      }
    };
    select(0);
    new ResizeObserver(drawChart).observe($("plot"));
  }

  function trend(el, values, dates) {
    const w = el.clientWidth,
      h = el.clientHeight;
    if (!w) return;
    const left = dates ? 50 : 2,
      right = w - 6,
      top = dates ? 19 : 7,
      bottom = h - (dates ? 30 : 7);
    const min = Math.min(...values),
      max = Math.max(...values);
    const y = (v) => bottom - ((v - min) * (bottom - top)) / (max - min || 1);
    const x = (i) => left + ((right - left) * i) / (values.length - 1);
    const pts = values.map((v, i) => x(i) + "," + y(v)).join(" ");
    const grad = el.id + "Shade";
    let html =
      '<defs><linearGradient id="' +
      grad +
      '" x2="0" y2="1"><stop stop-color="currentColor" stop-opacity=".23"/><stop offset="1" stop-color="currentColor" stop-opacity=".01"/></linearGradient></defs>';
    if (dates) {
      for (let i = 0; i <= 2; i++) {
        const v = min + ((max - min) * i) / 2;
        const d = Math.round(((dates.length - 1) * i) / 2);
        html +=
          '<path d="M' +
          left +
          " " +
          y(v) +
          "H" +
          right +
          '" stroke="var(--border)" stroke-dasharray="4 4"/>';
        html +=
          '<g fill="var(--text-secondary)" font-size="11" font-family="IBM Plex Mono"><text x="0" y="' +
          (y(v) + 4) +
          '">' +
          (v / 100).toFixed(2).replace(".", ",") +
          '%</text><text x="' +
          x(d) +
          '" y="' +
          (h - 8) +
          '" text-anchor="' +
          ["start", "middle", "end"][i] +
          '">' +
          dateLabel(dates[d]) +
          "</text></g>";
      }
    }
    html +=
      '<polygon points="' +
      left +
      "," +
      bottom +
      " " +
      pts +
      " " +
      right +
      "," +
      bottom +
      '" fill="url(#' +
      grad +
      ')"/>';
    html +=
      '<polyline points="' +
      pts +
      '" stroke="currentColor" stroke-width="2" stroke-linejoin="round" fill="none"/>';
    el.innerHTML =
      html + '<circle cx="' + right + '" cy="' + y(values.at(-1)) + '" r="4" fill="currentColor"/>';
  }

  function rates(feed) {
    const rows = feed.points;
    const last = rows.at(-1);
    const period = (n) => rows.filter((r) => Date.parse(r[0]) >= Date.parse(last[0]) - n * 30.44 * dayMs);
    if (Date.now() - Date.parse(last[0]) > 5 * dayMs)
      notice("Задержка обновления доходностей. Данные за " + fullDate(last[0]) + ".");
    if (page === "overview") {
      set("metalTime", "США · " + dateLabel(last[0]));
      set("metalYield", rate(last[1] / 100) + "%");
      set("metalDelta", signed(last[1] - rows.at(-2)[1]) + " б. п. за день");
      new ResizeObserver(() =>
        trend(
          $("metalTrend"),
          period(3).map((r) => r[1]),
        ),
      ).observe($("metalTrend"));
      return;
    }
    set("rateDate", fullDate(last[0]));
    set("realRate", rate(last[1] / 100) + "%");
    set("nomRate", rate(last[2] / 100) + "%");
    let months = 3,
      series = 1;
    function draw() {
      const data = period(months);
      for (const button of $("ratePeriod").children)
        button.setAttribute("aria-pressed", +button.dataset.months === months);
      for (const button of $("rateChoice").children)
        button.setAttribute("aria-pressed", +button.dataset.rate === series);
      for (const [index, id] of [
        [1, "realDiff"],
        [2, "nomDiff"],
      ]) {
        set(id, signed(last[index] - data[0][index]) + " б. п. с " + dateLabel(data[0][0]));
      }
      $("realRate").classList.toggle("radar-accent", series === 1);
      $("nomRate").classList.toggle("radar-accent", series === 2);
      trend(
        $("yieldPlot"),
        data.map((row) => row[series]),
        data.map((row) => row[0]),
      );
    }
    for (const button of $("ratePeriod").children)
      button.onclick = () => {
        months = +button.dataset.months;
        draw();
      };
    for (const button of $("rateChoice").children)
      button.onclick = () => {
        series = +button.dataset.rate;
        draw();
      };
    new ResizeObserver(draw).observe($("yieldPlot"));
  }

  async function fed(feed) {
    const meeting = feed.meetings.find(
      (pair) => pair[1] >= new Date().toLocaleDateString("sv-SE", { timeZone: "America/New_York" }),
    );
    set("fedDate", "на " + fullDate(feed.date));
    set("target", feed.target.map(rate).join("–") + "%");
    if (Date.now() - Date.parse(feed.date) > 5 * dayMs)
      notice("Задержка обновления ставки ФРС. Данные за " + fullDate(feed.date) + ".");
    if (!meeting) {
      set("meeting", "Уточняем дату");
      return;
    }
    set("meeting", dateLabel(meeting[0]) + " – " + fullDate(meeting[1]));
    const data = await load("radar/expectations").catch(() => null);
    if (!data) return;
    const quotes = data.markets
      .filter(
        (row) =>
          row.meeting === meeting[1] && Date.parse(row.updated) <= Date.now() &&
          Date.now() - Date.parse(row.updated) < 12 * 3600000,
      )
      .sort((a, b) => b.price - a.price)
      .slice(0, 2);
    if (!quotes.length) return;
    $("quotes").replaceChildren();
    $("poly").href = "https://polymarket.com/event/" + encodeURIComponent(quotes[0].slug);
    for (const quote of quotes) {
      const [size, , direction] = quote.outcome.split(" ");
      const label =
        quote.outcome === "No change"
          ? "Без изменения"
          : (direction === "increase" ? "Повышение" : "Снижение") + " на " + size + " б. п.";
      const line = element("div", "", "line");
      line.append(element("span", label), element("span", percent(quote.price * 100), "quote"));
      const meter = element("div", "", "meter");
      const bar = element("div", "");
      bar.style.width = 100 * quote.price + "%";
      meter.append(bar);
      const change = Number.isFinite(quote.change)
        ? signed(Math.round(quote.change * 1000) / 10) + " п. п. · "
        : "";
      $("quotes").append(
        line,
        meter,
        element(
          "p",
          change + "$" + number(quote.volume) + " за 24 ч · " + stamp(quote.updated),
          "quote-meta",
        ),
      );
    }
  }

  function saveEvent(time) {
    const utc = (value) => new Date(value).toISOString().replace(/[-:]/g, "").split(".")[0] + "Z";
    const start = Date.parse(time);
    const lines = [
      "BEGIN:VCALENDAR",
      "VERSION:2.0",
      "PRODID:-//InvestroLog//Radar//RU",
      "BEGIN:VEVENT",
      "UID:ng-" + utc(start) + "@investrolog.pro",
      "DTSTAMP:" + utc(Date.now()),
      "DTSTART:" + utc(start),
      "DTEND:" + utc(start + 900000),
      "SUMMARY:EIA — запасы газа в США",
      "URL:https://investrolog.pro/radar/ng-storage/",
      "END:VEVENT",
      "END:VCALENDAR",
      "",
    ];
    const link = document.createElement("a");
    link.href = URL.createObjectURL(
      new Blob([lines.join("\r\n")], { type: "text/calendar;charset=utf-8" }),
    );
    link.download = "NG-EIA-" + time.slice(0, 10) + ".ics";
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 5000);
    track("calendar_save");
  }
  async function calendar() {
    const [calendar, gas] = await Promise.all([
      load("layers/calendar").catch(() => null),
      load("radar/gas").catch(() => null),
    ]);
    const events = [];
    const now = Date.now();
    let release = Date.parse(gas?.next) > now ? gas.next : null;
    if (calendar && calendar.valid_until >= new Date().toLocaleDateString("sv-SE", { timeZone: moscow })) {
      for (const event of calendar.events) {
        if (Date.parse(event.at) <= now) continue;
        const title = event.title.ru || event.title;
        if (/EIA.*(газ|gas)/i.test(title)) {
          release = release || event.at;
        } else events.push({ at: event.at, title });
      }
    }
    if (release) events.push({ at: release, title: "Запасы газа EIA · NG", gas: true });
    $("slots").replaceChildren();
    for (const event of events.sort((a, b) => Date.parse(a.at) - Date.parse(b.at))) {
      const slot = element("div", "", "slot");
      const info = element("div", event.title);
      info.prepend(element("time", stamp(event.at)));
      slot.append(info);
      if (event.gas) {
        const link = element("a", "Открыть");
        link.href = "/radar/ng-storage/";
        slot.append(link);
      }
      $("slots").append(slot);
    }
    if (!events.length) set("slots", "Расписание уточняется.");
    $("saveCal").hidden = !release;
    $("saveCal").onclick = () => saveEvent(release);
    $("calendar").showModal();
    track("calendar");
  }
  set("today", fullDate(Date.now()));
  $("openCal").onclick = calendar;
  $("closeCal").onclick = () => $("calendar").close();
  if (page !== "metals") {
    load("radar/gas")
      .then((feed) => {
        if (Date.parse(feed.next) <= Date.now())
          notice("Ждём обновления EIA. Последняя отчётная неделя по " + fullDate(feed.date) + ".");
        if (page === "gas") gasPage(feed);
        else gasSummary(feed);
      })
      .catch(() => notice("Данные EIA временно недоступны. Попробуйте обновить страницу."));
  }
  if (page !== "gas")
    load("radar/rates")
      .then(rates)
      .catch(() => notice("Не удалось загрузить доходности Минфина США."));
  if (page === "metals") {
    load("radar/fed")
      .then(fed)
      .catch(() => notice("Данные ФРС временно недоступны."));
    metalsMatrix().catch(() => notice("Снимок матрицы пока недоступен."));
  }
})();
