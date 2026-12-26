(function () {
  var bar = document.querySelector('.site-bar');
  if (!bar) return;

  var isEn = document.documentElement.lang === 'en';
  var base = isEn ? '/en' : '';
  var homeHref = isEn ? '/en/' : '/';
  var active = bar.getAttribute('data-active') || 'home';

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
        journal: 'Journal',
        more: 'More',
        method: 'Methodology',
        methodDesc: 'How the 5 consensus layers are scored',
        about: 'About',
        aboutDesc: 'InvestroLog × DataMatrix',
        terminal: 'Terminal',
        terminalDesc: 'Levels, stops and alerts'
      }
    : {
        navLabel: 'Мобильная навигация',
        matrix: 'Матрица',
        markets: 'Рынки',
        journal: 'Журнал',
        more: 'Ещё',
        method: 'Методика',
        methodDesc: 'Как считаются 5 слоёв согласия',
        about: 'О проекте',
        aboutDesc: 'InvestroLog × DataMatrix',
        terminal: 'Терминал',
        terminalDesc: 'Уровни, стопы и алерты'
      };

  var marketsHtml = mMenu ? mMenu.innerHTML : '';
  var mobileHtml =
    '<div class="sb-sheet-backdrop" data-sb-backdrop></div>' +
    '<nav class="sb-bnav" aria-label="' + T.navLabel + '">' +
      '<a class="sb-bnav-item' + (active === 'home' ? ' is-active' : '') + '" href="' + homeHref + '">' +
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/></svg>' +
        '<span>' + T.matrix + '</span>' +
      '</a>' +
      '<button class="sb-bnav-item' + (active === 'markets' ? ' is-active' : '') + '" type="button" data-sb-bnav="markets" aria-expanded="false">' +
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M3 17l6-6 4 4 8-8"/><path d="M17 7h4v4"/></svg>' +
        '<span>' + T.markets + '</span>' +
      '</button>' +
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

  document.addEventListener('click', function (e) {
    if (mMenu && mBtn && !mMenu.contains(e.target) && !mBtn.contains(e.target)) {
      setDropdown(false);
    }
  });

  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape') {
      setDropdown(false);
      closeSheets();
    }
  });

  // Theme toggle on pages without main.js / terminal.js
  var themeBtn = bar.querySelector('[data-sb-theme]');
  if (themeBtn && !themeBtn.hasAttribute('data-theme-toggle') && !themeBtn.hasAttribute('onclick')) {
    themeBtn.addEventListener('click', function () {
      if (typeof window.toggleTheme === 'function') {
        window.toggleTheme();
        return;
      }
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
        if (saved === 'cyan' || saved === 'amber') root.setAttribute('data-accent', saved);
        else root.removeAttribute('data-accent');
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
      try { localStorage.setItem('site-lang', link.getAttribute('lang') || 'ru'); } catch (e) {}
    });
  });
})();
