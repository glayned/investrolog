(function () {
  var isEn = document.documentElement.lang === 'en';
  initToTop();

  var host = window.frameElement && window.frameElement.musicHost;
  if (host) {
    host.ready(window.frameElement);
    window.addEventListener('click', followLink);
    document.addEventListener('themechange', host.sync);
    window.addEventListener('hashchange', host.sync);
    window.addEventListener('addresschange', host.sync);
  }

  var bar = document.querySelector('.site-bar');
  if (!bar) {
    var optionsNav = document.querySelector('#options .policy-nav');
    if (host && optionsNav) {
      var control = host.audio.parentElement.querySelector('.sb-music-btn').cloneNode(true);
      control.title = isEn ? 'Toggle music' : 'Включить или выключить музыку';
      control.setAttribute('aria-label', control.title);
      optionsNav.appendChild(control);
      initMusic(control, host.audio);
    }
    return;
  }

  initMusic(bar.querySelector('.sb-music-btn'), host ? host.audio : bar.querySelector('#backgroundMusic'));

  function initMusic(button, music) {
    if (!button || !music) return;
    var play = button.querySelector('.play-icon');
    var pause = button.querySelector('.pause-icon');
    function syncMusic() {
      var playing = !music.paused && !music.error;
      play.style.display = playing ? 'none' : 'block';
      pause.style.display = playing ? 'block' : 'none';
      button.setAttribute('aria-pressed', String(playing));
    }
    button.addEventListener('click', function () {
      if (music.paused || music.error) {
        if (!host && window === window.top) window.addEventListener('click', followLink);
        if (!music.src || music.error) music.src = music.dataset.src;
        music.volume = 0.3;
        music.play().catch(syncMusic);
      } else {
        music.pause();
      }
    });
    function connect() {
      music.addEventListener('play', syncMusic);
      music.addEventListener('pause', syncMusic);
      music.addEventListener('error', syncMusic);
      syncMusic();
    }
    function disconnect() {
      music.removeEventListener('play', syncMusic);
      music.removeEventListener('pause', syncMusic);
      music.removeEventListener('error', syncMusic);
    }
    connect();
    window.addEventListener('pageshow', connect);
    window.addEventListener('pagehide', disconnect);
    window.addEventListener('musicviewhide', disconnect);
  }

  // Only ordinary site links belong to the player. Keep one-time links and downloads native.
  function sitePage(url) {
    return url.origin === location.origin && !url.username && !url.password &&
      /^\/(?:en\/)?(?:(?:about|methodology|privacy|offer|ng-moex|radar(?:\/(?:ng-storage|metals))?|terminal(?:\/options)?|track(?:\/\d{4}-\d{2}-\d{2})?|markets\/[a-z]+)\/)?$/.test(url.pathname) &&
      (!url.search || (url.pathname.endsWith('/terminal/options/') && /^\?m=[A-Z]{2}$/.test(url.search)) ||
        Array.from(url.searchParams.keys()).every(function (name) {
          return /^utm_(source|medium|campaign|content|term)$/.test(name);
        })) &&
      (!url.hash || /^#[\w-]+$/.test(url.hash));
  }

  function followLink(event) {
    if (event.defaultPrevented || event.button || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    var link = event.target.closest('a[href]');
    if (!link || (link.target && link.target !== '_self') || link.hasAttribute('download')) return;
    var url = new URL(link.href, location.href);
    if (!sitePage(url)) {
      if (host && /^https?:$/.test(url.protocol)) {
        event.preventDefault();
        window.top.location.href = url.href;
      }
      return;
    }
    if (!host) {
      var music = bar.querySelector('#backgroundMusic');
      if (music.error || !music.src || (url.pathname === location.pathname && url.search === location.search)) return;
      host = createMusicHost(music);
    }
    event.preventDefault();
    host.visit(url);
  }

  // The top document owns history and audio. Each page still runs its own scripts once.
  function createMusicHost(audio) {
    var current, pending, timer;
    var player = { audio: audio, ready: ready, visit: visit, sync: sync };
    history.scrollRestoration = 'manual';
    window.addEventListener('popstate', function () {
      var url = new URL(location.href);
      if (!sitePage(url)) return location.reload();
      visit(url, true);
    });

    function visit(url, back) {
      clearTimeout(timer);
      var replacing = !!pending;
      if (pending) pending.remove();
      pending = null;
      if (!back) {
        var view = current ? current.contentWindow : window;
        if (replacing) history.replaceState(null, '', url.href);
        else if (url.href !== location.href) {
          history.replaceState({ scroll: view.scrollY }, '', location.href);
          history.pushState(null, '', url.href);
        }
      }
      if (current) {
        var page = current.contentWindow;
        if (url.pathname === page.location.pathname && url.search === page.location.search) {
          if (back && history.state && typeof history.state.scroll === 'number') {
            var previous = page.location.href;
            page.history.replaceState(page.history.state, '', url.href);
            // replaceState skips the hashchange that drives in-page views.
            if (previous !== url.href) {
              page.dispatchEvent(new page.HashChangeEvent('hashchange', { oldURL: previous, newURL: url.href }));
            }
            page.scrollTo(0, history.state.scroll);
            return;
          }
          if (url.hash !== page.location.hash) page.location.replace(url.href);
          else if (url.hash) {
            var target = page.document.getElementById(url.hash.slice(1));
            if (target) target.scrollIntoView();
          }
          if (!url.hash) page.scrollTo(0, 0);
          return;
        }
      }
      var frame = pending = document.createElement('iframe');
      frame.className = 'music-view';
      frame.title = 'InvestroLog';
      frame.musicHost = player;
      frame.allowFullscreen = true;
      frame.src = url.href;
      function fallback() {
        if (pending === frame) location.reload();
      }
      frame.addEventListener('load', fallback);
      timer = setTimeout(fallback, 15000);
      document.body.appendChild(frame);
    }

    function ready(frame) {
      if (frame !== (pending || current)) return;
      clearTimeout(timer);
      pending = null;
      if (!current) {
        document.documentElement.classList.add('music-host');
        document.querySelectorAll('video').forEach(function (video) { video.pause(); });
        window.dispatchEvent(new Event('musicviewhide'));
      } else if (current !== frame) {
        current.contentWindow.dispatchEvent(new Event('musicviewhide'));
        current.remove();
      }
      current = frame;
      frame.classList.add('is-current');
      sync();
      frame.focus({ preventScroll: true });
      var y = history.state && history.state.scroll;
      if (y) frame.contentWindow.scrollTo(0, y);
    }

    function sync() {
      if (pending || !current) return;
      var doc = current.contentDocument;
      var url = new URL(doc.URL);
      if (sitePage(url) && location.href !== url.href) history.replaceState(history.state, '', url.href);
      document.title = current.title = doc.title;
      document.documentElement.lang = doc.documentElement.lang;
      var color = doc.querySelector('meta[name="theme-color"]');
      var meta = document.querySelector('meta[name="theme-color"]');
      if (meta && color) meta.content = color.content;
    }
    return player;
  }

  var base = isEn ? '/en' : '';
  var active = bar.getAttribute('data-active');
  var matrixHref = (active === 'home' ? '' : base + '/') + '#matrix-table';

  var mBtn = bar.querySelector('[data-sb-markets-btn]');
  var mMenu = bar.querySelector('[data-sb-markets-menu]');

  function setDropdown(open) {
    if (!mBtn || !mMenu) return;
    mBtn.setAttribute('aria-expanded', open ? 'true' : 'false');
    mMenu.classList.toggle('is-open', open);
  }

  if (mBtn && mMenu) {
    mBtn.addEventListener('click', function (e) {
      e.stopPropagation();
      setDropdown(!mMenu.classList.contains('is-open'));
    });
  }

  // Build mobile bottom tab bar + sheets once from the desktop dropdown items
  var T = isEn
    ? {
        navLabel: 'Mobile navigation',
        matrix: 'Matrix',
        markets: 'Markets',
        radar: 'Radar',
        journal: 'Journal',
        more: 'More',
        method: 'Methodology',
        methodDesc: 'How consensus layers are scored',
        about: 'About',
        aboutDesc: 'InvestroLog × DataMatrix',
        terminal: 'Terminal',
        terminalDesc: 'See the whole market'
      }
    : {
        navLabel: 'Мобильная навигация',
        matrix: 'Матрица',
        markets: 'Рынки',
        radar: 'Радар',
        journal: 'Журнал',
        more: 'Ещё',
        method: 'Методика',
        methodDesc: 'Как считаются слои согласия',
        about: 'О проекте',
        aboutDesc: 'InvestroLog × DataMatrix',
        terminal: 'Терминал',
        terminalDesc: 'Видишь рынок целиком'
      };

  var marketsHtml = mMenu ? mMenu.innerHTML : '';
  var mobileHtml =
    '<div class="sb-sheet-backdrop" data-sb-backdrop></div>' +
    '<nav class="sb-bnav" aria-label="' + T.navLabel + '">' +
      '<a class="sb-bnav-item' + (active === 'home' ? ' is-active' : '') + '" href="' + matrixHref + '" data-target-s="#matrix-table">' +
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/></svg>' +
        '<span>' + T.matrix + '</span>' +
      '</a>' +
      '<button class="sb-bnav-item' + (active === 'markets' ? ' is-active' : '') + '" type="button" data-sb-bnav="markets" aria-expanded="false">' +
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M3 17l6-6 4 4 8-8"/><path d="M17 7h4v4"/></svg>' +
        '<span>' + T.markets + '</span>' +
      '</button>' +
      '<a class="sb-bnav-item' + (active === 'radar' ? ' is-active' : '') + '" href="' + base + '/radar/">' +
        '<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7"><circle cx="12" cy="12" r="10"/><path d="M18 12a6 6 0 11-6-6m0 6 7-7"/><circle cx="12" cy="12" r="1.5"/></svg>' +
        '<span>' + T.radar + '</span>' +
      '</a>' +
      '<a class="sb-bnav-item' + (active === 'track' ? ' is-active' : '') + '" href="' + base + '/track/">' +
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M4 5h16M4 12h16M4 19h10"/></svg>' +
        '<span>' + T.journal + '</span>' +
      '</a>' +
      '<button class="sb-bnav-item' + (active === 'methodology' || active === 'about' ? ' is-active' : '') + '" type="button" data-sb-bnav="more" aria-expanded="false">' +
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><circle cx="12" cy="12" r="1.5" fill="currentColor"/><circle cx="6" cy="12" r="1.5" fill="currentColor"/><circle cx="18" cy="12" r="1.5" fill="currentColor"/></svg>' +
        '<span>' + T.more + '</span>' +
      '</button>' +
    '</nav>' +
    '<div class="sb-sheet" data-sb-sheet="markets" aria-hidden="true" inert>' + marketsHtml + '</div>' +
    '<div class="sb-sheet" data-sb-sheet="more" aria-hidden="true" inert>' +
      '<a class="sb-dd-item' + (active === 'methodology' ? ' is-cur' : '') + '" href="' + base + '/methodology/">' +
        '<div class="sb-dd-left"><span class="sb-dd-title">' + T.method + '</span><span class="sb-dd-desc">' + T.methodDesc + '</span></div>' +
      '</a>' +
      '<a class="sb-dd-item' + (active === 'about' ? ' is-cur' : '') + '" href="' + base + '/about/">' +
        '<div class="sb-dd-left"><span class="sb-dd-title">' + T.about + '</span><span class="sb-dd-desc">' + T.aboutDesc + '</span></div>' +
      '</a>' +
      '<a class="sb-dd-item' + (active === 'terminal' ? ' is-cur' : '') + '" href="' + base + '/terminal/">' +
        '<div class="sb-dd-left"><span class="sb-dd-title">' + T.terminal + '</span><span class="sb-dd-desc">' + T.terminalDesc + '</span></div>' +
      '</a>' +
    '</div>';

  bar.insertAdjacentHTML('afterend', mobileHtml);

  function initToTop() {
    var btn = document.createElement('button');
    btn.type = 'button';
    btn.id = 'toTop';
    btn.className = 'to-top';
    btn.setAttribute('aria-label', isEn ? 'Back to top' : 'Наверх');
    btn.innerHTML = '<svg aria-hidden="true" fill="none" viewBox="0 0 24 24">' +
      '<path d="M12 19V5M5 12l7-7 7 7" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8"></path></svg>';
    document.body.appendChild(btn);

    var ticking = false;
    function update() {
      ticking = false;
      var max = document.documentElement.scrollHeight - window.innerHeight;
      var start = Math.min(max * 0.5, window.innerHeight);
      var end = Math.min(max * 0.9, window.innerHeight * 1.4);
      var p = end > start ? Math.min(1, Math.max(0, (window.scrollY - start) / (end - start))) : 0;
      btn.style.opacity = p;
      btn.style.transform = 'translateY(' + (1 - p) * 8 + 'px)';
      btn.classList.toggle('visible', p > 0);
    }
    function requestUpdate() {
      if (ticking) return;
      ticking = true;
      requestAnimationFrame(update);
    }
    window.addEventListener('scroll', requestUpdate, { passive: true });
    window.addEventListener('resize', requestUpdate);
    if ('ResizeObserver' in window) new ResizeObserver(requestUpdate).observe(document.body);
    btn.addEventListener('click', function () {
      var reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      window.scrollTo({ top: 0, behavior: reduce ? 'auto' : 'smooth' });
    });
    update();
  }
  var backdrop = document.querySelector('[data-sb-backdrop]');
  var sheets = document.querySelectorAll('[data-sb-sheet]');
  var bnavBtns = document.querySelectorAll('[data-sb-bnav]');

  function closeSheets() {
    if (backdrop) backdrop.classList.remove('is-open');
    sheets.forEach(function (s) {
      s.classList.remove('is-open');
      s.setAttribute('aria-hidden', 'true');
      s.inert = true;
    });
    bnavBtns.forEach(function (b) { b.setAttribute('aria-expanded', 'false'); });
  }

  bnavBtns.forEach(function (btn) {
    btn.addEventListener('click', function () {
      var key = btn.getAttribute('data-sb-bnav');
      var target = document.querySelector('[data-sb-sheet="' + key + '"]');
      var wasOpen = target && target.classList.contains('is-open');
      closeSheets();
      if (!wasOpen && target) {
        if (backdrop) backdrop.classList.add('is-open');
        target.classList.add('is-open');
        target.setAttribute('aria-hidden', 'false');
        target.inert = false;
        btn.setAttribute('aria-expanded', 'true');
      }
    });
  });

  if (backdrop) backdrop.addEventListener('click', closeSheets);
  document.querySelectorAll('.sb-bnav a, .sb-sheet a').forEach(function (link) {
    link.addEventListener('click', closeSheets);
  });

  document.addEventListener('click', function (e) {
    if (mMenu && mBtn && !mBtn.contains(e.target) && (!mMenu.contains(e.target) || e.target.closest('a'))) {
      setDropdown(false);
    }
  });

  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape') {
      var trigger = document.querySelector('[data-sb-bnav][aria-expanded="true"]') ||
        (mBtn && mBtn.getAttribute('aria-expanded') === 'true' && mBtn);
      if (!trigger) return;
      setDropdown(false);
      closeSheets();
      trigger.focus({ preventScroll: true });
    }
  });

  // Shared by every page with a site bar. The inline head script sets the initial theme.
  var themeBtn = bar.querySelector('[data-sb-theme]');
  if (themeBtn) {
    themeBtn.addEventListener('click', function () {
      var root = document.documentElement;
      var willBeDark = root.getAttribute('data-theme') !== 'dark';
      var apply = function () {
        var meta = document.querySelector('meta[name="theme-color"]');
        if (willBeDark) {
          root.setAttribute('data-theme', 'dark');
          if (meta) meta.setAttribute('content', '#080808');
          try { localStorage.setItem('ms-theme', 'dark'); } catch (e) {}
        } else {
          root.removeAttribute('data-theme');
          if (meta) meta.setAttribute('content', '#f2f0eb');
          try { localStorage.setItem('ms-theme', 'light'); } catch (e) {}
        }
        var saved = null;
        try {
          saved = localStorage.getItem(willBeDark ? 'ms-accent-dark' : 'ms-accent-light');
          if (willBeDark && !saved) saved = localStorage.getItem('ms-accent');
        } catch (e) {}
        var defaultAccent = willBeDark ? 'amber' : 'cyan';
        root.setAttribute('data-accent', saved === 'cyan' || saved === 'amber' ? saved : defaultAccent);
        document.dispatchEvent(new Event('themechange'));
      };
      var reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      if (typeof document.startViewTransition !== 'function' || reduce) {
        apply();
        return;
      }
      root.classList.add('is-theme-switching');
      var tr;
      try {
        tr = document.startViewTransition(apply);
      } catch (e) {
        root.classList.remove('is-theme-switching');
        apply();
        return;
      }
      var skip = function () {
        try { if (typeof tr.skipTransition === 'function') tr.skipTransition(); } catch (e) {}
      };
      tr.ready.catch(skip);
      tr.finished.finally(function () { root.classList.remove('is-theme-switching'); }).catch(skip);
    });
  }

  // Persist explicit language choice
  bar.querySelectorAll('[data-language-link]').forEach(function (link) {
    link.addEventListener('click', function () {
      try { localStorage.setItem('ms-lang', link.getAttribute('hreflang') || link.getAttribute('lang') || 'ru'); } catch (e) {}
    });
  });

  // Scroll-spy for sticky documentation table of contents (.doc-toc)
  var tocLinks = Array.prototype.slice.call(document.querySelectorAll('.doc-toc a[href^="#"]'));
  if (tocLinks.length) {
    var sections = tocLinks.map(function (a) {
      var id = a.getAttribute('href').slice(1);
      return { link: a, el: document.getElementById(id) };
    }).filter(function (item) { return item.el; });

    var setActiveToc = function (id) {
      tocLinks.forEach(function (a) {
        var on = a.getAttribute('href') === '#' + id;
        a.classList.toggle('is-active', on);
        if (on) a.setAttribute('aria-current', 'location');
        else a.removeAttribute('aria-current');
      });
    };

    var syncTocFromScroll = function () {
      if (!sections.length) return;
      var nearBottom = window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 24;
      if (nearBottom) {
        var hashId = location.hash ? location.hash.slice(1) : '';
        var hashItem = hashId && sections.filter(function (s) { return s.el.id === hashId; })[0];
        if (hashItem) {
          var rect = hashItem.el.getBoundingClientRect();
          if (rect.top >= 0 && rect.top < window.innerHeight) {
            setActiveToc(hashId);
            return;
          }
        }
        setActiveToc(sections[sections.length - 1].el.id);
        return;
      }
      var threshold = 112;
      var current = sections[0].el.id;
      for (var i = 0; i < sections.length; i++) {
        if (sections[i].el.getBoundingClientRect().top <= threshold) {
          current = sections[i].el.id;
        } else {
          break;
        }
      }
      setActiveToc(current);
    };

    if ('IntersectionObserver' in window && sections.length) {
      var obs = new IntersectionObserver(syncTocFromScroll, {
        rootMargin: '-88px 0px -65% 0px',
        threshold: [0, 1]
      });
      sections.forEach(function (s) { obs.observe(s.el); });
    }
    window.addEventListener('scroll', syncTocFromScroll, { passive: true });
    window.addEventListener('hashchange', syncTocFromScroll);
    syncTocFromScroll();
  }
})();
