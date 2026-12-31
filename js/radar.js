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

  function gasEvent(at) {
    return { at, title: "Запасы газа EIA · NG", code: "ng", url: "/radar/ng-storage/" };
  }

  function gasSummary(feed, context) {
    const [week, volume, avg, change] = feed.weeks.at(-1);
    const pending = Date.now() >= Date.parse(feed.next);
    set("gasTime", pending ? "Ждём данные EIA" : "EIA · " + stamp(feed.next));
    set("gasPct", (volume > avg ? "+" : "") + percent((volume / avg - 1) * 100));
    set("gasSpan", number(volume) + " Bcf на " + dateLabel(week) + " · отклонение за 12 недель");
    const last = feed.releases.at(-1);
    const { forecast, moves } = context[last] || {};
    const [, priorVolume, priorAvg] = feed.weeks.at(-2);
    const seasonal = avg - priorAvg;
    const delta = volume - avg - (priorVolume - priorAvg);
    const lines = [
      dateLabel(last) + " · Факт " + signed(change) + " Bcf · норма " + signed(seasonal) + " Bcf",
      "К норме " + signed(volume - avg) + " Bcf · за неделю " + signed(delta) + " Bcf",
    ];
    if (Number.isFinite(forecast)) lines.push("К прогнозу " + signed(change - forecast) + " Bcf");
    if (moves) lines.push("NG за 30 мин " + movement(moves[2]));
    set("gasNote", lines.join("\n"));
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

  function gasPage(feed, context) {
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
    const upcoming = Date.parse(feed.next) > Date.now();
    if (upcoming) {
      $("gasReminder").hidden = false;
      $("gasReminder").append(element("strong", "Следующий отчёт EIA · " + stamp(feed.next)),
        reminderButton(gasEvent(feed.next)));
    }
    const forecast = context[feed.next]?.forecast;
    set("gasForecast", Number.isFinite(forecast) ? "Прогноз " + signed(forecast) + " Bcf" : "Прогноз пока недоступен.");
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
        const { forecast, moves, symbol } = context[time] || {};
        const consensus = Number.isFinite(forecast)
          ? "Прогноз " + signed(forecast) + " Bcf · к прогнозу " + signed(change - forecast) + " Bcf."
          : "Прогноз недоступен.";
        set("eventStory", consensus + " Неделей ранее " + signed(previous[3]) + " Bcf.");
        $("gasMoves").replaceChildren();
        if (moves) {
          const month = "FGHJKMNQUVXZ".indexOf(symbol[2]);
          const delivery = new Date(Date.UTC(2000 + Number(symbol.slice(3)), month, 1));
          set("contract", "Реакция " + symbol + " · " + format(delivery, { month: "long", year: "numeric" }));
          [5, 15, 30].forEach((minutes, j) => {
            const item = element("div", "");
            item.append(element("small", minutes + " мин"), element("b", movement(moves[j]), "mono"));
            $("gasMoves").append(item);
          });
        } else {
          set("contract", Date.now() - Date.parse(time) < 3600000
            ? "Собираем реакцию NG за 30 минут" : "Реакция NG недоступна");
        }
        set("norm", number(average));
        set("excess", signed(volume - average));
        set("relative", "Норма за неделю " + signed(average - previous[2]) +
          " Bcf. Изменение разницы с нормой " + signed(delta) + " Bcf.");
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
    const elapsed = Date.now() - Date.parse(reports[1].time);
    select(elapsed >= 0 && elapsed < dayMs ? 1 : 0);
    new ResizeObserver(drawChart).observe($("plot"));
  }

  function trend(el, values, dates) {
    const w = el.viewBox.baseVal.width || el.clientWidth,
      h = el.viewBox.baseVal.height || el.clientHeight;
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

  const reports = {
    cpi: {
      title: "CPI · Инфляция", short: "Баз. CPI", group: "macro", source: "BLS",
      labels: ["Базовый CPI · м/м", "CPI · м/м", "Базовый CPI · г/г", "CPI · г/г"],
      tip: "Сравните базовый рост цен за месяц с общим. При ускорении инфляции проверьте реакцию доходности 2Y и ожидания по ставке ФРС.",
    },
    nfp: {
      title: "NFP · Занятость", short: "NFP", group: "macro", source: "BLS",
      labels: ["Новые места · тыс.", "Безработица", "Зарплата · м/м"],
      tip: "Сверьте изменение числа рабочих мест с безработицей и ростом почасовой оплаты. Учитывайте пересмотры прошлых месяцев.",
    },
    pce: {
      title: "PCE · Индекс цен", short: "Баз. PCE", group: "macro", source: "BEA",
      labels: ["Базовый PCE · м/м", "PCE · м/м", "Базовый PCE · г/г", "PCE · г/г"],
      tip: "Сравните базовый PCE за месяц с предыдущим значением. Цель ФРС в 2% относится к общему PCE за год.",
    },
    ip: {
      title: "Промпроизводство США", short: "Выпуск в США", group: "industry", source: "ФРС · G.17",
      labels: ["Выпуск · м/м", "Обработка · м/м", "Загрузка мощностей"],
      tip: "Для серебра особенно важны обрабатывающие отрасли. Сравните их выпуск с общим и проверьте, как изменилась загрузка мощностей.",
    },
    pmi: {
      title: "PMI Китая", short: "PMI Китая", group: "industry", source: "NBS",
      labels: ["PMI · пункты", "Новые заказы", "Производство"],
      tip: "Сравните производственный PMI с границей 50. Рост новых заказов при слабом выпуске может указывать на оживление спроса.",
    },
  };
  const metalLink = (code) => "/radar/metals/#" + code;
  const monthName = (date) => format(date, { month: "short" }).replace(/\.$/, "");

  function macroEvents(feed) {
    const events = [];
    for (const [code, report] of Object.entries(reports)) {
      const schedule = feed?.calendar?.[code];
      if (!schedule || Date.now() - Date.parse(schedule.checked) > 7 * dayMs) continue;
      const at = schedule.values.find((value) => Date.parse(value) > Date.now());
      if (at) events.push({ code, title: report.title, at, url: metalLink(code) });
    }
    return events.sort((a, b) => Date.parse(a.at) - Date.parse(b.at));
  }

  function fedEvents(feed) {
    const events = [];
    for (const { at, projections } of feed?.decisions || []) {
      const url = "/radar/metals/#fed";
      const title = projections ? "ФРС · Решение и прогнозы" : "Решение ФРС";
      events.push({ code: "fed", title, at, url });
      events.push({
        code: "press", title: "Пресс-конференция ФРС", url,
        at: new Date(Date.parse(at) + 30 * 60000).toISOString(),
      });
    }
    return events.filter((event) => Date.parse(event.at) > Date.now()).slice(0, 4);
  }

  function macroValue(code, index, value) {
    if (!Number.isFinite(value)) return "—";
    if (code === "nfp" && index === 0) return signed(value);
    if (code === "pmi") return percent(value).slice(0, -1);
    return percent(value);
  }

  function reminderButton(event) {
    const button = element("button", "Напомнить", "btn btn-primary remind");
    button.insertAdjacentHTML("afterbegin", `
      <svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none"
           stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">
        <path d="M5 10a7 7 0 0 1 14 0c0 5 2 5 2 7H3c0-2 2-2 2-7Zm5 10q2 3 4 0"/>
      </svg>`);
    button.onclick = () => reminder(event);
    return button;
  }

  function feature(event) {
    if (!event) return;
    const info = element("div");
    info.append(element("div", "Ближайшее по металлам", "kicker"), element("h2", event.title),
      element("p", stamp(event.at)));
    const actions = element("div", "", "row");
    const open = element("a", "Открыть разбор", "btn");
    open.href = event.url;
    actions.append(reminderButton(event), open);
    $("feature").replaceChildren(info, actions);
    $("feature").hidden = false;
  }

  const metalsLabels = { gc: "GC · Золото", si: "SI · Серебро" };
  const movement = (v) => (v >= 0.005 ? "+" : v <= -0.005 ? "−" : "") + rate(Math.abs(v)) + "%";

  function reactionPlot(panel, at, data) {
    const last = data.ratio.length - 1;
    const scale = Math.max(0.1, Math.ceil(10 * Math.max(...data.gc.map(Math.abs), ...data.si.map(Math.abs))) / 10);
    const x = (i) => 43 + (329 * i) / last;
    const y = (value) => 70 - (54 * value) / scale;
    const clock = (i) => format(Date.parse(at) + i * data.step * 60000, { hour: "2-digit", minute: "2-digit" });
    const keys = Object.keys(metalsLabels);
    panel.innerHTML = `
      <div class="line"><h2>Реакция металлов</h2><small id="cursorTime" class="mono"></small></div>
      <p class="muted">${stamp(at)} · шаг ${data.step} мин</p>
      <div class="chart-key">${keys.map((key) => `
        <div class="metal-${key}"><span>${metalsLabels[key]}</span><strong id="change-${key}"></strong></div>
      `).join("")}</div>
      <svg id="metalPlot" role="slider" tabindex="0" aria-label="Минуты после публикации"
           aria-valuemin="0" aria-valuemax="30" viewBox="0 0 380 158">
        ${[scale, 0, -scale].map((v) => `
          <path d="M43 ${y(v)}H372" stroke="${v ? "var(--border)" : "var(--text-secondary)"}" stroke-dasharray="3 4"/>
          <text x="0" y="${y(v) + 4}">${signed(v)}%</text>`).join("")}
        ${keys.map((key) => `<polyline class="metal-${key}" stroke="currentColor" stroke-width="2.4"
          fill="none" stroke-linejoin="round" points="${data[key].map((v, i) => x(i) + "," + y(v)).join(" ")}"/>`).join("")}
        <g id="metalCursor"></g>
        <text x="43" y="150">${clock(0)}</text><text x="207" y="150" text-anchor="middle">${clock(last/2)}</text>
        <text x="372" y="150" text-anchor="end">${clock(last)}</text>
      </svg>
      <div class="line ratio">
        <div>Золото / серебро<small id="leader"></small></div>
        <div class="mono"><b id="ratioValue"></b><small id="ratioChange"></small></div>
      </div>`;
    const chart = $("metalPlot");
    let index = last;
    function inspect(i) {
      index = Math.max(0, Math.min(last, i));
      const change = 100 * (data.ratio[index] / data.ratio[0] - 1);
      set("ratioValue", rate(data.ratio[index]));
      set("ratioChange", movement(change));
      set("leader", Math.abs(change) < 0.005 ? "На равных" : change > 0 ? "Золото сильнее" : "Серебро сильнее");
      set("cursorTime", index === last ? "За 30 мин" : clock(index) + " МСК");
      for (const key of keys) set("change-" + key, movement(data[key][index]));
      chart.setAttribute("aria-valuenow", index * data.step);
      chart.setAttribute("aria-valuetext", clock(index) + ", GC " + movement(data.gc[index]) +
        ", SI " + movement(data.si[index]) + ", золото к серебру " + rate(data.ratio[index]));
      $("metalCursor").innerHTML = (index === last ? "" :
        `<path d="M${x(index)} 10V131" stroke="var(--text-secondary)" stroke-dasharray="3 3"/>`) +
        keys.map((key) => `<circle class="metal-${key}" cx="${x(index)}" cy="${y(data[key][index])}"
          r="4" stroke="var(--card-bg)" fill="currentColor"/>`).join("");
    }
    chart.onpointerdown = chart.onpointermove = (e) => {
      const point = new DOMPoint(e.clientX, e.clientY).matrixTransform(chart.getScreenCTM().inverse());
      inspect(Math.round((point.x - x(0)) * last / (x(last) - x(0))));
    };
    chart.onpointerleave = (e) => { if (e.pointerType === "mouse") inspect(last); };
    chart.onblur = () => inspect(last);
    chart.onkeydown = (e) => {
      const target = { ArrowRight: index + 1, ArrowLeft: index - 1, Home: 0, End: last }[e.key];
      if (target === undefined) return;
      e.preventDefault();
      inspect(target);
    };
    inspect(last);
  }

  function compactSurprise(code, release) {
    const forecast = release?.forecast?.[0];
    const actual = release?.actual?.[0];
    if (!Number.isFinite(forecast) || !Number.isFinite(actual)) return ["—", ""];
    const delta = Number((actual - forecast).toFixed(2));
    const full = surprise(code, forecast, actual);
    if (delta === 0) return ["0", full];
    return [signed(delta) + (code === "nfp" ? " т." : ""), full];
  }

  function compareReactions(code, consensus, entries, current) {
    const panel = $("comparison");
    const samples = entries.filter(([, data]) => data?.gc);
    panel.hidden = !samples.length;
    if (panel.hidden) return;
    const grid = element("div", "", "radar-grid");
    panel.replaceChildren(element("h2", current ? "Насколько велико движение?" : "Как двигались металлы"),
      element("p", "Размах за 30 минут · в медиане " + samples.length + " из " + entries.length + " публикаций", "muted"), grid);
    for (const [key, name] of Object.entries(metalsLabels)) {
      const sizes = samples.map(([, data]) => Math.abs(data[key].at(-1))).sort((a, b) => a - b);
      const mid = Math.floor(sizes.length / 2);
      const median = sizes.length % 2 ? sizes[mid] : (sizes[mid - 1] + sizes[mid]) / 2;
      const value = current?.[key].at(-1);
      const box = element("div", "", "metal-" + key);
      const title = element("div", "", "line");
      title.append(element("b", name));
      if (current && median > 0) {
        const diff = Math.round(100 * (Math.abs(value) / median - 1));
        const comparison = diff ? "На " + Math.abs(diff) + "% " + (diff > 0 ? "выше" : "ниже") + " медианы" :
          "На уровне медианы";
        title.append(element("small", comparison));
      }
      box.append(title);
      const rows = [["Медиана", median, rate(median) + "%"]];
      if (current) rows.unshift(["За 30 мин", value, movement(value)]);
      const ceiling = Math.max(median, Math.abs(value || 0), 0.01);
      for (const [label, amount, display] of rows) {
        const row = element("div", "", "magnitude");
        const bar = element("i");
        bar.style.width = Math.abs(amount) * 100 / ceiling + "%";
        row.append(element("span", label), bar, element("b", display));
        box.append(row);
      }
      grid.append(box);
    }
    const details = element("details");
    details.append(element("summary", "Предыдущие публикации"));
    const table = element("table");
    const header = table.createTHead().insertRow();
    for (const label of ["Дата", "К прогн.", "DXY", "GC", "SI"]) header.append(element("th", label));
    const body = table.createTBody();
    for (const [date, data] of entries) {
      const row = body.insertRow();
      const day = row.insertCell();
      day.textContent = dateLabel(date);
      day.title = fullDate(date);
      const [diffText, diffTitle] = compactSurprise(code, consensus?.[date]);
      const diffCell = row.insertCell();
      diffCell.textContent = diffText;
      if (diffTitle) diffCell.title = diffTitle;
      const dx = data?.context?.dx;
      row.insertCell().textContent = Number.isFinite(dx) ? movement(dx) : "—";
      if (data?.gc) {
        for (const key of ["gc", "si"]) row.insertCell().textContent = movement(data[key].at(-1));
      } else {
        const cell = row.insertCell();
        cell.colSpan = 2;
        cell.textContent = data?.closed ? "Рынок закрыт" : "Нет данных";
      }
    }
    details.append(table);
    panel.append(details);
  }

  function volumeWindows(at, context) {
    const panel = $("windows");
    panel.hidden = !context?.gc && !context?.si;
    if (panel.hidden) return;
    set("windowTime", stamp(at) + " · 30 минут до выхода и 30 минут после");
    const grid = panel.querySelector(".radar-grid");
    grid.replaceChildren();
    for (const [key, name] of Object.entries(metalsLabels)) {
      const stats = context[key];
      const table = document.createElement("table");
      const header = table.createTHead().insertRow();
      header.append(element("th", name, "metal-" + key), element("th", "До"), element("th", "После"));
      const body = table.createTBody();
      for (const [label, field] of [["Цена к VWAP", "vsVwap"], ["Поток · оценка", "flow"]]) {
        const row = body.insertRow();
        row.append(element("td", label));
        for (const period of ["before", "after"]) {
          const value = stats?.[period]?.[field];
          const display = field === "vsVwap" ? movement : signed;
          row.append(element("td", Number.isFinite(value) ? display(value) : "—"));
        }
      }
      grid.append(table);
    }
  }

  function releaseDates(schedule, archive) {
    const dates = new Set([...(schedule?.recent || []), ...(schedule?.values || []), ...Object.keys(archive)]);
    return [...dates].filter((date) => Date.parse(date) <= Date.now()).sort().reverse();
  }

  function reactionPanel(code, schedule, consensus, archive, before, report, event) {
    const panel = $("reaction");
    const entries = releaseDates(schedule, archive).map((at) => [at, archive[at]]);
    const [at, data] = entries[0] || [];
    volumeWindows(at, before ? null : data?.context);
    if (before) {
      panel.replaceChildren(element("div", "Следующий выход · " + report.source, "kicker"),
        element("h2", event ? stamp(event.at) : "Расписание уточняется"));
      if (event) panel.append(reminderButton(event));
      panel.append(element("p", report.tip));
    } else if (data?.gc && [1, 5].includes(data.step)) {
      reactionPlot(panel, at, data);
    } else {
      let status = "Нет полных данных за 30 минут.";
      if (data?.closed) status = "В момент публикации рынок был закрыт.";
      else if (at && Date.now() - Date.parse(at) < 30 * 60000) status = "Собираем реакцию за первые 30 минут.";
      else if (at && Date.now() - Date.parse(at) < dayMs) status = "Ожидаем обновления данных Финама.";
      panel.replaceChildren(element("h2", "Реакция металлов"),
        element("p", at ? stamp(at) : "", "muted"), element("p", status));
    }
    const offset = before ? 0 : 1;
    compareReactions(code, consensus, entries.slice(offset, offset + 12), !before && data?.gc ? data : null);
    return at;
  }

  function releaseColumns(series, release, before) {
    if (!release) return series.values.slice(-2).map(([date, ...values]) =>
      [format(date, { month: "short", year: "numeric" }), values]);
    const month = new Date(release.month);
    month.setUTCMonth(month.getUTCMonth() - 1);
    const previous = series.values.find(([date]) => date === month.toISOString().slice(0, 10));
    const observed = series.values.find(([date]) => date === release.month);
    // The calendar omits the two NBS subindices. Fill only matching official months.
    const values = (field, row) => row ? row.slice(1).map((v, i) => field[i] ?? v) : field;
    return [["Пред.", values(release.previous, previous)], ["Прогноз", release.forecast],
      ["Факт", before ? [] : values(release.actual, observed)]];
  }

  function surprise(code, forecast, actual) {
    if (!Number.isFinite(forecast)) return "Консенсус пока недоступен";
    if (!Number.isFinite(actual)) return "Ожидаем фактическое значение";
    const delta = Number((actual - forecast).toFixed(2));
    if (delta === 0) return "По прогнозу";
    const unit = code === "nfp" ? " тыс." : code === "pmi" ? " п." : " п. п.";
    return signed(delta) + unit;
  }

  function macroReport(feed, code, archive, before) {
    const report = reports[code];
    const series = feed.series[code];
    const event = macroEvents(feed).find((item) => item.code === code);
    const at = reactionPanel(code, feed.calendar[code], feed.consensus?.[code], archive, before, report, event);

    const panel = $("report");
    panel.replaceChildren(element("h2", report.title));
    if (!series) {
      panel.append(element("p", "Данные временно недоступны."));
      return;
    }
    const release = feed.consensus?.[code]?.[before ? event?.at : at];
    if (release) {
      const period = format(release.month, { month: "long", year: "numeric" });
      panel.append(element("small", "Отчётный период · " + period));
    }
    const columns = releaseColumns(series, release, before);
    const table = document.createElement("table");
    if (release) table.className = "consensus";
    const header = table.createTHead().insertRow();
    header.append(element("th", "Показатель"));
    for (const [label] of columns) header.append(element("th", label));
    const body = table.createTBody();
    report.labels.forEach((label, index) => {
      const tr = body.insertRow();
      tr.append(element("td", label));
      for (const [, values] of columns) tr.append(element("td", macroValue(code, index, values[index])));
    });
    panel.append(table);
    if (release && !before) {
      const diff = element("div", "", "line surprise");
      diff.append(element("span", report.short + " к прогнозу"),
        element("b", surprise(code, release.forecast[0], columns[2][1][0])));
      panel.append(diff);
    } else if (before && !Number.isFinite(release?.forecast[0])) {
      panel.append(element("small", "Консенсус на ближайший выпуск пока недоступен."));
    }
    if (code === "nfp") {
      for (const [month, jobs] of series.values.slice(-3, -1)) {
        const first = series.revisions?.[month]?.[0].values[0];
        if (Number.isFinite(first) && Number.isFinite(jobs) && jobs !== first)
          panel.append(element("small", "Пересмотр за " + monthName(month) + " с момента первой загрузки · " +
            signed(jobs - first) + " тыс."));
      }
    }
    const checked = release?.checked || series.checked;
    const stale = Date.now() - Date.parse(checked) > 3 * dayMs ||
      Date.now() - Date.parse(series.checked) > 3 * dayMs ||
      Date.now() - Date.parse(series.values.at(-1)[0]) > 80 * dayMs;
    const source = code === "pmi" ? report.source : report.source + " · FRED";
    panel.append(element("small", (stale ? "Обновление задерживается · " : "") +
      source + (release ? " · TradingView" : "") + " · проверено " + fullDate(checked)));
    const dx = archive[at]?.context?.dx;
    if (!before && Number.isFinite(dx)) {
      const dollar = element("div", "", "line dollar");
      const label = element("div", "Индекс доллара · фьючерс");
      label.append(element("small", dateLabel(at) + " · за 30 мин после выхода"));
      dollar.append(label, element("b", movement(dx), "mono"));
      panel.append(dollar);
    }
    if (!before && event) {
      const next = element("div", "", "line");
      next.id = "release";
      const info = element("div");
      info.append(element("div", "Следующий выход", "kicker"), element("b", stamp(event.at)));
      next.append(info, reminderButton(event));
      panel.append(next);
    }
  }

  function macroCards(feed, archive, selected, before) {
    const group = reports[selected].group;
    const upcoming = macroEvents(feed);
    const container = $("reports");
    container.replaceChildren();
    for (const button of $("topics").children) button.setAttribute("aria-pressed", button.dataset.topic === group);
    for (const [code, report] of Object.entries(reports)) {
      if (report.group !== group) continue;
      const date = before ? upcoming.find((event) => event.code === code)?.at :
        releaseDates(feed.calendar[code], archive[code] || {})[0];
      const release = feed.consensus?.[code]?.[date];
      let points = feed.series[code]?.values || [];
      const observed = release ? points.find(([month]) => month === release.month) : points.at(-1);
      const value = before ? release?.forecast[0] : release?.actual[0] ?? observed?.[1];
      if (release && Number.isFinite(value)) {
        points = [...points.filter(([month]) => month < release.month).slice(-6), [release.month, value]];
      }
      const card = element("button", "", "panel");
      card.dataset.event = code;
      card.setAttribute("aria-pressed", code === selected);
      const top = element("span", "", "line");
      top.append(element("b", report.title, "wide"), element("b", report.short, "compact"));
      if (date && (before || release)) top.append(element("time", dateLabel(date)));
      else if (observed) top.append(element("time", monthName(observed[0]) + " " + observed[0].slice(0, 4)));
      const middle = element("span", "", "line");
      middle.append(element("strong", macroValue(code, 0, value) +
        (Number.isFinite(value) && code === "nfp" ? " тыс." : "")));
      if (points.length > 1 && points.every((row) => Number.isFinite(row[1]))) {
        const spark = element("span", "", "minibars");
        const high = Math.max(0, ...points.map((row) => row[1]));
        const low = Math.min(0, ...points.map((row) => row[1]));
        const range = high - low || 1;
        for (const [month, amount] of points) {
          const bar = element("i");
          bar.title = monthName(month) + " · " + macroValue(code, 0, amount);
          bar.style.height = Math.abs(amount) * 100 / range + "%";
          bar.style.bottom = (Math.min(0, amount) - low) * 100 / range + "%";
          spark.append(bar);
        }
        middle.append(spark);
      }
      const caption = code === "nfp" ? "Новые рабочие места" : report.labels[0];
      const short = { nfp: "Места", pmi: "Пункты", ip: "Выпуск · м/м" };
      const kind = before ? "Прогноз" : "Факт";
      card.append(top, middle, element("small", kind + " · " + caption, "wide"),
        element("small", before ? kind : short[code] || "За месяц", "compact"));
      container.append(card);
    }
  }

  function defaultReport(feed, archive) {
    let latest = null;
    for (const code of Object.keys(reports)) {
      const at = releaseDates(feed?.calendar?.[code], archive?.[code] || {})[0];
      if (at && (!latest || Date.parse(at) > Date.parse(latest.at))) latest = { code, at };
    }
    const upcoming = macroEvents(feed)[0];
    if (latest && Date.now() - Date.parse(latest.at) <= 3 * dayMs) return { code: latest.code, before: false };
    if (upcoming && Date.parse(upcoming.at) - Date.now() <= 5 * dayMs) return { code: upcoming.code, before: true };
    if (latest) return { code: latest.code, before: false };
    return { code: upcoming?.code || "cpi", before: Boolean(upcoming) };
  }

  function metals(feed, archive) {
    const initial = defaultReport(feed, archive);
    let current = initial.code;
    let before = initial.before;
    const groups = { macro: "cpi", industry: "ip" };
    function syncMode() {
      for (const button of $("mode").children)
        button.setAttribute("aria-pressed", (button.dataset.mode === "before") === before);
    }
    function select(code) {
      groups[reports[code].group] = code;
      if (reports[current].group !== reports[code].group || !$("reports").children.length)
        macroCards(feed, archive, code, before);
      current = code;
      for (const card of $("reports").children) card.setAttribute("aria-pressed", card.dataset.event === code);
      macroReport(feed, code, archive[code] || {}, before);
    }
    function fromAddress() {
      const code = location.hash.slice(1);
      const target = Object.hasOwn(reports, code) ? code : initial.code;
      before = Object.hasOwn(reports, code) ? false : initial.before;
      syncMode();
      macroCards(feed, archive, target, before);
      select(target);
    }
    $("macro").hidden = false;
    $("mode").onclick = (e) => {
      const mode = e.target.dataset.mode;
      if (!mode) return;
      before = mode === "before";
      for (const button of $("mode").children) button.setAttribute("aria-pressed", button.dataset.mode === mode);
      macroCards(feed, archive, current, before);
      select(current);
    };
    fromAddress();
    window.addEventListener("hashchange", fromAddress);
    $("macro").onclick = (e) => {
      const button = e.target.closest("[data-topic], [data-event]");
      if (!button) return;
      select(button.dataset.event || groups[button.dataset.topic]);
      history.replaceState(history.state, "", metalLink(current));
      window.dispatchEvent(new Event("addresschange"));
      track("macro", { event: current });
    };
  }

  let overviewYieldText = "";
  let overviewHasReaction = false;

  function miniReaction(el, gold, silver) {
    const w = el.viewBox.baseVal.width || el.clientWidth,
      h = el.viewBox.baseVal.height || el.clientHeight;
    if (!w) return;
    const left = 2, right = w - 6, top = 7, bottom = h - 7;
    const all = [...gold, ...silver, 0];
    const min = Math.min(...all), max = Math.max(...all);
    const y = (v) => bottom - ((v - min) * (bottom - top)) / (max - min || 1);
    const x = (i) => left + ((right - left) * i) / (gold.length - 1);
    const gcPts = gold.map((v, i) => x(i) + "," + y(v)).join(" ");
    const siPath = silver.map((v, i) => (i ? "L" : "M") + x(i) + " " + y(v)).join(" ");
    const zero = y(0);
    el.innerHTML =
      '<line x1="' + left + '" y1="' + zero + '" x2="' + right + '" y2="' + zero + '" stroke="var(--border)" stroke-dasharray="3 3"/>' +
      '<path d="' + siPath + '" fill="none" stroke="var(--silver)" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>' +
      '<polyline fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round" points="' + gcPts + '"/>' +
      '<circle cx="' + right + '" cy="' + y(silver.at(-1)) + '" r="2.8" fill="var(--silver)"/>' +
      '<circle cx="' + right + '" cy="' + y(gold.at(-1)) + '" r="3.2" fill="currentColor"/>';
  }

  function overviewMetals(macro, archive) {
    let latest = null;
    for (const code of Object.keys(reports)) {
      const at = releaseDates(macro?.calendar?.[code], archive?.[code] || {})[0];
      if (at && (!latest || Date.parse(at) > Date.parse(latest.at))) latest = { code, at, data: archive?.[code]?.[at] };
    }
    if (!latest) return;
    const report = reports[latest.code];
    const data = latest.data;
    if (data?.gc && [1, 5].includes(data.step)) {
      overviewHasReaction = true;
      set("metalTitle", "Золото и серебро");
      set("metalTime", report.short + " · " + dateLabel(latest.at));
      set("metalYield", "GC " + movement(data.gc.at(-1)));
      const delta = $("metalDelta");
      delta.textContent = "SI " + movement(data.si.at(-1));
      delta.className = "metal-si mono";
      const rel = macro?.consensus?.[latest.code]?.[latest.at];
      const diff = rel ? surprise(latest.code, rel.forecast?.[0], rel.actual?.[0]) : "";
      const summary = diff && !diff.startsWith("Консенсус") && !diff.startsWith("Ожидаем")
        ? " · " + (diff === "По прогнозу" ? "по прогнозу" : "к прогнозу " + diff) : "";
      set("metalSpan", "Реакция за 30 минут" + summary);
      if (overviewYieldText) set("metalNote", overviewYieldText);
      const link = $("metalAction");
      link.href = metalLink(latest.code);
      link.textContent = "Открыть разбор " + report.short + " →";
      new ResizeObserver(() => miniReaction($("metalTrend"), data.gc, data.si)).observe($("metalTrend"));
    } else if (data?.closed) {
      set("metalNote", "В момент выхода " + report.short + " (" + dateLabel(latest.at) + ") рынок был закрыт." +
        (overviewYieldText ? " " + overviewYieldText : ""));
    }
  }

  function rates(feed) {
    const rows = feed.points;
    const last = rows.at(-1);
    const period = (n) => rows.filter((r) => Date.parse(r[0]) >= Date.parse(last[0]) - n * 30.44 * dayMs);
    if (Date.now() - Date.parse(last[0]) > 5 * dayMs)
      notice("Задержка обновления доходностей. Данные за " + fullDate(last[0]) + ".");
    if (page === "overview") {
      overviewYieldText = "Реальная доходность США 10 лет · " + rate(last[1] / 100) + "% (" +
        signed(last[1] - rows.at(-2)[1]) + " б. п. за " + dateLabel(last[0]) + ").";
      if (overviewHasReaction) {
        set("metalNote", overviewYieldText);
        return;
      }
      set("metalTime", "США · " + dateLabel(last[0]));
      set("metalYield", rate(last[1] / 100) + "%");
      set("metalDelta", signed(last[1] - rows.at(-2)[1]) + " б. п. за день");
      new ResizeObserver(() => {
        if (!overviewHasReaction) trend($("metalTrend"), period(3).map((r) => r[1]));
      }).observe($("metalTrend"));
      return;
    }
    set("realRate", rate(last[1] / 100) + "%");
    set("nomRate", rate(last[2] / 100) + "%");
    const hasShort = rows.every((row) => Number.isFinite(row[3]));
    $("rateChoice").querySelector('[data-rate="3"]').hidden = !hasShort;
    if (hasShort) set("shortRate", rate(last[3] / 100) + "%");
    let months = 3,
      series = 1;
    function draw() {
      const data = period(months);
      for (const button of $("ratePeriod").children)
        button.setAttribute("aria-pressed", +button.dataset.months === months);
      for (const button of $("rateChoice").children)
        button.setAttribute("aria-pressed", +button.dataset.rate === series);
      for (const [index, id] of [[1, "realDiff"], [2, "nomDiff"], [3, "shortDiff"]]) {
        if (index === 3 && !hasShort) continue;
        set(id, signed(last[index] - data[0][index]) + " б. п.");
      }
      set("rateDate", dateLabel(data[0][0]) + " — " + fullDate(last[0]));
      set("rateHelp", [
        "",
        "Рост реальной доходности увеличивает привлекательность облигаций относительно золота.",
        "Номинальная доходность отражает в том числе ожидания инфляции. Сравните её с реальной.",
        "Доходность двухлетних облигаций чувствительна к ожиданиям по ставке ФРС.",
      ][series]);
      $("realRate").classList.toggle("radar-accent", series === 1);
      $("nomRate").classList.toggle("radar-accent", series === 2);
      $("shortRate").classList.toggle("radar-accent", series === 3);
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
    draw();
    new ResizeObserver(() => requestAnimationFrame(draw)).observe($("yieldPlot"));
  }

  async function fed(feed) {
    set("fedDate", "на " + fullDate(feed.date));
    set("target", feed.target.map(rate).join("–") + "%");
    if (Number.isFinite(feed.effr)) set("effr", "EFFR " + rate(feed.effr) + "%");
    if (Date.now() - Date.parse(feed.date) > 5 * dayMs)
      notice("Задержка обновления ставки ФРС. Данные за " + fullDate(feed.date) + ".");
    const today = new Date().toLocaleDateString("sv-SE", { timeZone: "America/New_York" });
    const meetings = feed.meetings.filter(([, day]) => {
      const decision = feed.decisions?.find((event) => event.at.startsWith(day));
      return decision ? Date.parse(decision.at) > Date.now() : day >= today;
    }).slice(0, 2);
    if (!meetings.length) {
      set("meetings", "Уточняем дату следующего заседания.");
      return;
    }
    const data = await load("radar/expectations").catch(() => null);
    for (const [, day] of meetings) {
      const section = element("div", "", "meeting");
      const title = element("div", "", "line");
      title.append(element("h3", fullDate(day)));
      section.append(title);
      $("meetings").append(section);
      const quotes = (data?.markets || []).filter((row) => row.meeting === day &&
        Date.parse(row.updated) <= Date.now() && Date.now() - Date.parse(row.updated) < 12 * 3600000)
        .sort((a, b) => b.price - a.price).slice(0, 2);
      if (!quotes.length) {
        section.append(element("p", "Свежие оценки пока недоступны."));
        continue;
      }
      const link = element("a", "Polymarket", "external-link");
      link.href = "https://polymarket.com/event/" + encodeURIComponent(quotes[0].slug);
      link.target = "_blank";
      link.rel = "noopener";
      title.append(link);
      for (const quote of quotes) {
        const [size, , direction] = quote.outcome.split(" ");
        const label = quote.outcome === "No change" ? "Без изменения" :
          (direction === "increase" ? "Повышение" : "Снижение") + " на " + size + " б. п.";
        const line = element("div", "", "line");
        line.append(element("span", label), element("span", percent(quote.price * 100), "quote"));
        const meter = element("div", "", "meter");
        const bar = document.createElement("div");
        bar.style.width = quote.price * 100 + "%";
        meter.append(bar);
        const change = Number.isFinite(quote.change)
          ? signed(Math.round(quote.change * 1000) / 10) + " п. п. · " : "";
        section.append(line, meter, element("p", change + "$" + number(quote.volume) +
          " за 24 ч · " + stamp(quote.updated), "quote-meta"));
      }
    }
  }

  function reminder(event) {
    const dialog = document.createElement("dialog");
    dialog.id = "reminder";
    dialog.setAttribute("aria-labelledby", "reminderTitle");
    const title = element("h2", event.title);
    title.id = "reminderTitle";
    const close = element("button", "✕", "icon");
    close.setAttribute("aria-label", "Закрыть");
    close.onclick = () => dialog.close();
    const head = element("div", "", "line");
    head.append(title, close);
    const controls = element("div", "", "seg");
    controls.setAttribute("role", "group");
    controls.setAttribute("aria-label", "Напомнить до события");
    const save = element("button", "Добавить в календарь", "btn btn-primary");
    save.id = "saveCal";
    const note = element("p", "", "muted");
    note.setAttribute("role", "status");
    let minutes = 30;
    function update() {
      const remaining = (Date.parse(event.at) - Date.now()) / 60000;
      for (const button of controls.children) {
        button.disabled = +button.value >= remaining;
        button.setAttribute("aria-pressed", +button.value === minutes && !button.disabled);
      }
      save.disabled = remaining <= minutes;
      const message = remaining <= 15
        ? "До события осталось менее 15 минут или оно уже прошло."
        : save.disabled ? "Выберите более короткий интервал."
        : "Откройте файл .ics, проверьте напоминание и сохраните событие в календаре. Разрешите уведомления календаря. При переносе отчёта дату нужно изменить вручную.";
      if (note.textContent !== message) note.textContent = message;
    }
    for (const value of [15, 30, 60]) {
      const button = element("button", "За " + value + " мин");
      button.value = value;
      button.onclick = () => {
        minutes = value;
        update();
      };
      controls.append(button);
    }
    if (Date.parse(event.at) - Date.now() <= 30 * 60000) minutes = 15;
    save.onclick = () => {
      update();
      if (!save.disabled) saveEvent(event, minutes);
    };
    dialog.append(head, element("p", stamp(event.at), "muted"), controls, note, save);
    document.body.append(dialog);
    update();
    const timer = setInterval(update, 15000);
    dialog.onclose = () => {
      clearInterval(timer);
      dialog.remove();
    };
    dialog.showModal();
  }

  // RFC 5545 limits content lines to 75 octets. Never split a UTF-8 character.
  function foldLine(line) {
    const encoder = new TextEncoder();
    let length = 0;
    let folded = "";
    for (const character of line) {
      const bytes = encoder.encode(character).length;
      if (length + bytes > 75) {
        folded += "\r\n ";
        length = 1;
      }
      length += bytes;
      folded += character;
    }
    return folded;
  }

  function saveEvent(event, minutes) {
    const utc = (value) => new Date(value).toISOString().replace(/[-:]/g, "").split(".")[0] + "Z";
    const start = Date.parse(event.at);
    const title = event.title.replace(/([\\;,])/g, "\\$1").replace(/\r\n?|\n/g, "\\n");
    const lines = [
      "BEGIN:VCALENDAR",
      "VERSION:2.0",
      "PRODID:-//InvestroLog//Radar//RU",
      "BEGIN:VEVENT",
      "UID:" + event.code + "-" + utc(start) + "@investrolog.pro",
      "DTSTAMP:" + utc(Date.now()),
      "DTSTART:" + utc(start),
      "DTEND:" + utc(start + 900000),
      "SUMMARY:" + title,
      "URL:https://investrolog.pro" + event.url,
      "BEGIN:VALARM",
      "ACTION:DISPLAY",
      "DESCRIPTION:" + title,
      "TRIGGER:-PT" + minutes + "M",
      "END:VALARM",
      "END:VEVENT",
      "END:VCALENDAR",
      "",
    ];
    const link = document.createElement("a");
    link.href = URL.createObjectURL(
      new Blob([lines.map(foldLine).join("\r\n")], { type: "text/calendar;charset=utf-8" }),
    );
    link.download = (event.code === "ng" ? "NG-EIA" : event.code.toUpperCase()) + "-" + event.at.slice(0, 10) + ".ics";
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 5000);
    track("calendar_save", { event: event.code, minutes });
  }
  async function calendar() {
    const [calendar, gas, macro, policy] = await Promise.all([
      load("layers/calendar").catch(() => null),
      load("radar/gas").catch(() => null),
      load("radar/macro").catch(() => null),
      load("radar/fed").catch(() => null),
    ]);
    const events = [...macroEvents(macro), ...fedEvents(policy)];
    const now = Date.now();
    let release = Date.parse(gas?.next) > now ? gas.next : null;
    if (calendar && calendar.valid_until >= new Date().toLocaleDateString("sv-SE", { timeZone: moscow })) {
      for (const event of calendar.events) {
        if (Date.parse(event.at) <= now) continue;
        const title = event.title.ru || event.title;
        if (/EIA.*(газ|gas)/i.test(title)) {
          release = release || event.at;
        } else events.push({ at: event.at, title, code: "calendar", url: "/radar/" });
      }
    }
    if (release) events.push(gasEvent(release));
    $("slots").replaceChildren();
    for (const event of events.sort((a, b) => Date.parse(a.at) - Date.parse(b.at))) {
      const slot = element("div", "", "slot");
      const info = element(event.code === "calendar" ? "div" : "a", event.title);
      if (info.tagName === "A") {
        info.href = event.url;
        info.onclick = () => {
          $("calendar").close();
          if (page === "metals" && Object.hasOwn(reports, event.code)) window.scrollTo(0, 0);
        };
      }
      info.prepend(element("time", stamp(event.at)));
      slot.append(info);
      if (Date.parse(event.at) - now > 15 * 60000) {
        const button = reminderButton(event);
        button.className = "remind";
        button.dataset.code = event.code;
        button.setAttribute("aria-label", "Напомнить · " + event.title);
        slot.append(button);
      }
      $("slots").append(slot);
    }
    if (!events.length) set("slots", "Расписание уточняется.");
    $("calendar").showModal();
    track("calendar");
  }
  set("today", fullDate(Date.now()));
  for (const link of document.querySelectorAll('main .links a, dialog .links a')) {
    if (link.origin === location.origin) continue;
    link.classList.add("external-link");
    link.target = "_blank";
    link.rel = "noopener";
  }
  if (page === "overview") {
    Promise.all([
      load("radar/macro").catch(() => null),
      load("radar/fed").catch(() => null),
      load("radar/reactions").catch(() => ({})),
    ]).then(([macro, policy, archive]) => {
      feature([...macroEvents(macro), ...fedEvents(policy)]
        .sort((a, b) => Date.parse(a.at) - Date.parse(b.at))[0]);
      if (macro) overviewMetals(macro, archive);
    });
  }
  $("openCal").onclick = calendar;
  $("closeCal").onclick = () => $("calendar").close();
  if (page !== "metals") {
    Promise.all([load("radar/gas"), load("radar/gas-context").catch(() => ({}))])
      .then(([feed, context]) => {
        if (Date.parse(feed.next) <= Date.now())
          notice("Ждём обновления EIA. Последняя отчётная неделя по " + fullDate(feed.date) + ".");
        if (page === "gas") gasPage(feed, context);
        else gasSummary(feed, context);
      })
      .catch(() => notice("Данные EIA временно недоступны. Попробуйте обновить страницу."));
  }
  if (page !== "gas")
    load("radar/rates")
      .then(rates)
      .catch(() => notice("Не удалось загрузить доходности Минфина США."));
  if (page === "metals") {
    Promise.all([load("radar/macro"), load("radar/reactions").catch(() => ({}))])
      .then(([feed, archive]) => metals(feed, archive))
      .catch(() => notice("Публикации по металлам временно недоступны."));
    load("radar/fed")
      .then(fed)
      .catch(() => notice("Данные ФРС временно недоступны."));
    metalsMatrix().catch(() => notice("Снимок матрицы пока недоступен."));
  }
})();
