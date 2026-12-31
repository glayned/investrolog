(() => {
    if (location.hostname !== "investrolog.pro") return;
    const params = new URLSearchParams(location.search);
    if (params.has("confirm") || params.has("unsubscribe")) return;

    const tags = {};
    for (const name of ["utm_source", "utm_medium", "utm_campaign", "utm_content", "utm_term"]) {
        const value = params.get(name);
        if (value && /^[A-Za-z0-9_-]{1,80}$/.test(value)) tags[name] = value;
    }
    window.cleanInvestrologEvent = (type, payload) => {
        const url = new URL(payload.url, location.origin);
        url.search = new URLSearchParams(tags).toString();
        payload.url = url.pathname + url.search;
        if (payload.referrer) {
            payload.referrer = payload.referrer.split(/[?#]/)[0];
        }
        return payload;
    };

    const tracker = document.createElement("script");
    tracker.src = "https://cloud.umami.is/script.js";
    tracker.dataset.websiteId = "a61aba4e-ed19-4eac-9522-5bb62b825abc";
    tracker.dataset.beforeSend = "cleanInvestrologEvent";
    tracker.dataset.excludeHash = "true";
    const radar = document.querySelector("[data-radar]");
    if (radar) {
        tracker.onload = () => window.umami?.track("radar_open", { ...tags, page: radar.dataset.radar });
    }
    document.head.appendChild(tracker);

    const cme = document.getElementById("ngbConvCme");
    const moex = document.getElementById("ngbConvMoex");
    if (!cme || !moex) return;

    const key = "investrolog.ng.first.v1";
    let recorded = false;
    function hasPrice(field) {
        const price = Number(field.value.replace(/\s+/g, "").replace(",", "."));
        return Number.isFinite(price) && price > 0;
    }
    function record(event) {
        if (!event.isTrusted || recorded || !hasPrice(cme) || !hasPrice(moex)) return;
        try {
            if (localStorage.getItem(key)) return;
        } catch {}
        if (!window.umami?.track) return;
        window.umami.track("ng_first_calculation", {
            ...tags,
            direction: event.target === cme ? "to_moex" : "to_cme"
        });
        recorded = true;
        try {
            localStorage.setItem(key, "1");
        } catch {}
    }
    cme.addEventListener("change", record);
    moex.addEventListener("change", record);
})();
