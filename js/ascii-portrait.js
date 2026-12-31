(function () {
    'use strict';

    var RAMP = ['.', ':', '-', '=', '+', 'x', '3', '6', '9', 'X', '#'];
    var NOISE_GLYPHS = '.:-+x369X#';
    var PHASE_BUILD = 1280;
    var PHASE_HOLD = 520;
    var PHASE_DISSOLVE = 760;
    var TOTAL_MS = PHASE_BUILD + PHASE_HOLD + PHASE_DISSOLVE;

    function clamp01(v) {
        return v < 0 ? 0 : v > 1 ? 1 : v;
    }

    function easeOutCubic(t) {
        return 1 - Math.pow(1 - t, 3);
    }

    function easeInOutQuad(t) {
        return t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2;
    }

    function hash2d(x, y) {
        var n = Math.sin(x * 127.1 + y * 311.7) * 43758.5453123;
        return n - Math.floor(n);
    }

    function getAccentRgb() {
        var accent = document.documentElement.getAttribute('data-accent');
        var isDark = document.documentElement.getAttribute('data-theme') === 'dark';
        if (isDark && accent === 'cyan') return [46, 196, 182];
        return [212, 165, 86];
    }

    function initPortrait(root) {
        var stage = root.querySelector('.ap-stage');
        var img = root.querySelector('.ap-img');
        var canvas = root.querySelector('.ap-canvas');
        var replayBtn = root.querySelector('.ap-replay');
        if (!stage || !img || !canvas) return;

        var ctx = canvas.getContext('2d');
        if (!ctx) {
            root.classList.add('is-revealed');
            return;
        }

        var reducedMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
        var rafId = 0;
        var cells = null;
        var cols = 0;
        var rows = 0;
        var cellW = 0;
        var cellH = 0;
        var dpr = 1;
        var viewW = 0;
        var viewH = 0;
        var startedAt = 0;
        var hasAutoPlayed = false;

        function sampleImage() {
            var rect = stage.getBoundingClientRect();
            viewW = Math.max(180, Math.round(rect.width));
            viewH = Math.max(220, Math.round(rect.height));
            dpr = Math.min(window.devicePixelRatio || 1, 2);

            canvas.width = Math.round(viewW * dpr);
            canvas.height = Math.round(viewH * dpr);
            ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

            var targetCell = viewW < 280 ? 5.6 : 6.1;
            cols = Math.max(36, Math.min(64, Math.round(viewW / targetCell)));
            rows = Math.max(44, Math.min(80, Math.round(viewH / (targetCell * 1.15))));
            cellW = viewW / cols;
            cellH = viewH / rows;

            var off = document.createElement('canvas');
            off.width = cols;
            off.height = rows;
            var octx = off.getContext('2d', { willReadFrequently: true });
            if (!octx) return false;

            var iw = img.naturalWidth || 864;
            var ih = img.naturalHeight || 1080;
            var targetRatio = cols / rows;
            var imgRatio = iw / ih;
            var sx = 0, sy = 0, sw = iw, sh = ih;
            if (imgRatio > targetRatio) {
                sw = ih * targetRatio;
                sx = (iw - sw) * 0.5;
            } else {
                sh = iw / targetRatio;
                sy = (ih - sh) * 0.18;
            }

            octx.drawImage(img, sx, sy, sw, sh, 0, 0, cols, rows);
            var data;
            try {
                data = octx.getImageData(0, 0, cols, rows).data;
            } catch (e) {
                return false;
            }

            var lumas = new Float32Array(cols * rows);
            var minL = 1;
            var maxL = 0;
            for (var i = 0; i < cols * rows; i++) {
                var o = i * 4;
                var l = (0.299 * data[o] + 0.587 * data[o + 1] + 0.114 * data[o + 2]) / 255;
                lumas[i] = l;
                if (l < minL) minL = l;
                if (l > maxL) maxL = l;
            }
            var span = Math.max(0.25, maxL - minL);

            cells = new Array(cols * rows);
            var cx = cols * 0.52;
            var cy = rows * 0.36;

            for (var r = 0; r < rows; r++) {
                for (var c = 0; c < cols; c++) {
                    var idx = r * cols + c;
                    var norm = clamp01((lumas[idx] - minL) / span);
                    // Gentle contrast boost so facial features & rim light read crisply in ASCII
                    var contrasted = clamp01(Math.pow(norm, 0.92));
                    var rampIdx = Math.min(RAMP.length - 1, Math.floor(contrasted * RAMP.length));
                    var rnd = hash2d(c + 1.3, r + 2.7);
                    var dx = (c - cx) / cols;
                    var dy = (r - cy) / rows;
                    var dist = Math.sqrt(dx * dx + dy * dy);
                    // Stochastic reveal: highlights & center emerge first, dark background settles organically
                    var revealAt = clamp01(rnd * 0.68 + dist * 0.28 + (1 - contrasted) * 0.18 - 0.12);
                    var dissolveAt = clamp01(rnd * 0.65 + (1 - dist) * 0.35);

                    cells[idx] = {
                        ch: RAMP[rampIdx],
                        luma: contrasted,
                        isDark: contrasted < 0.09,
                        revealAt: revealAt,
                        dissolveAt: dissolveAt,
                        seed: rnd
                    };
                }
            }
            return true;
        }

        function drawFrame(now) {
            var elapsed = now - startedAt;
            var buildP = clamp01(elapsed / PHASE_BUILD);
            var dissolveP = elapsed > PHASE_BUILD + PHASE_HOLD
                ? clamp01((elapsed - PHASE_BUILD - PHASE_HOLD) / PHASE_DISSOLVE)
                : 0;

            var accent = getAccentRgb();
            var bgAlpha = dissolveP > 0 ? 1 - easeInOutQuad(dissolveP) : 1;

            ctx.clearRect(0, 0, viewW, viewH);

            if (bgAlpha > 0.005) {
                ctx.fillStyle = 'rgba(9, 9, 9, ' + bgAlpha.toFixed(3) + ')';
                ctx.fillRect(0, 0, viewW, viewH);
            }

            var fontSize = Math.max(6, Math.round(cellH * 0.92 * 10) / 10);
            ctx.font = '500 ' + fontSize + 'px "IBM Plex Mono", ui-monospace, SFMono-Regular, Menlo, monospace';
            ctx.textAlign = 'center';
            ctx.textBaseline = 'middle';

            var tick = Math.floor(elapsed / 65);
            var buildEase = easeOutCubic(buildP);

            for (var r = 0; r < rows; r++) {
                var py = (r + 0.5) * cellH;
                for (var c = 0; c < cols; c++) {
                    var cell = cells[r * cols + c];
                    var px = (c + 0.5) * cellW;

                    if (dissolveP > 0) {
                        var cellFade = clamp01(1 - (dissolveP - cell.dissolveAt * 0.45) / 0.55);
                        if (cellFade <= 0.02) continue;

                        var dCh = cell.ch;
                        if (cellFade < 0.42 && !cell.isDark) {
                            dCh = NOISE_GLYPHS[(Math.floor(cell.seed * 97) + tick) % NOISE_GLYPHS.length];
                        }

                        if (cell.isDark) {
                            ctx.fillStyle = 'rgba(220, 216, 208, ' + (0.14 * cellFade).toFixed(3) + ')';
                            ctx.fillText('.', px, py);
                        } else if (cell.luma > 0.72) {
                            var aHi = (0.88 * cellFade).toFixed(3);
                            ctx.fillStyle = 'rgba(' + accent[0] + ',' + accent[1] + ',' + accent[2] + ',' + aHi + ')';
                            ctx.fillText(dCh, px, py);
                        } else {
                            var lum = Math.round(115 + cell.luma * 135);
                            ctx.fillStyle = 'rgba(' + lum + ',' + Math.round(lum * 0.98) + ',' + Math.round(lum * 0.94) + ',' + (0.86 * cellFade).toFixed(3) + ')';
                            ctx.fillText(dCh, px, py);
                        }
                        continue;
                    }

                    // Phase 1 & 2: sparse dot grid -> scrambling ASCII noise -> settled character art
                    var delta = buildEase - cell.revealAt;

                    if (delta < 0) {
                        // Sparse early flicker on bright silhouette cells, quiet dot grid elsewhere
                        if (!cell.isDark && delta > -0.14 && ((tick + c * 7 + r * 13) % 11 === 0)) {
                            var fCh = NOISE_GLYPHS[(tick + r + c) % NOISE_GLYPHS.length];
                            ctx.fillStyle = 'rgba(228, 224, 216, 0.36)';
                            ctx.fillText(fCh, px, py);
                        } else {
                            ctx.fillStyle = 'rgba(225, 222, 214, 0.14)';
                            ctx.fillText('.', px, py);
                        }
                        continue;
                    }

                    if (cell.isDark) {
                        ctx.fillStyle = 'rgba(225, 222, 214, 0.15)';
                        ctx.fillText('.', px, py);
                        continue;
                    }

                    var settling = delta < 0.16;
                    var ch = cell.ch;
                    if (settling) {
                        ch = NOISE_GLYPHS[(tick + Math.floor(cell.seed * 31) + r + c) % NOISE_GLYPHS.length];
                    } else if (buildP >= 1 && ((tick + Math.floor(cell.seed * 101)) % 47 === 0)) {
                        // Subtle alive shimmer during the brief character-art hold
                        var altIdx = Math.max(1, Math.min(RAMP.length - 1, RAMP.indexOf(ch) + ((tick % 2) ? 1 : -1)));
                        ch = RAMP[altIdx];
                    }

                    if (cell.luma > 0.74 && !settling) {
                        var alphaHi = 0.65 + cell.luma * 0.35;
                        ctx.fillStyle = 'rgba(' + accent[0] + ',' + accent[1] + ',' + accent[2] + ',' + alphaHi.toFixed(3) + ')';
                    } else {
                        var shade = Math.round(108 + cell.luma * 140);
                        var alpha = settling ? 0.62 : (0.55 + cell.luma * 0.42);
                        ctx.fillStyle = 'rgba(' + shade + ',' + Math.round(shade * 0.98) + ',' + Math.round(shade * 0.95) + ',' + alpha.toFixed(3) + ')';
                    }
                    ctx.fillText(ch, px, py);
                }
            }

            // Begin photo crossfade smoothly as dissolve starts
            if (dissolveP > 0.08 && !root.classList.contains('is-revealed')) {
                root.classList.add('is-revealed');
            }

            if (elapsed < TOTAL_MS) {
                rafId = window.requestAnimationFrame(drawFrame);
            } else {
                rafId = 0;
                ctx.clearRect(0, 0, viewW, viewH);
                root.classList.remove('is-decoding');
                root.classList.add('is-revealed');
            }
        }

        function play(force) {
            if (reducedMotion && !force) {
                root.classList.remove('is-decoding');
                root.classList.add('is-revealed');
                return;
            }
            if (rafId) {
                window.cancelAnimationFrame(rafId);
                rafId = 0;
            }
            if (!sampleImage()) {
                root.classList.add('is-revealed');
                return;
            }
            root.classList.remove('is-revealed');
            root.classList.add('is-decoding');
            startedAt = window.performance.now();
            rafId = window.requestAnimationFrame(drawFrame);
        }

        function onReady() {
            if (hasAutoPlayed) return;
            hasAutoPlayed = true;
            if (reducedMotion) {
                root.classList.add('is-revealed');
                return;
            }
            if ('IntersectionObserver' in window) {
                var io = new IntersectionObserver(function (entries) {
                    if (entries[0] && entries[0].isIntersecting) {
                        io.disconnect();
                        play(false);
                    }
                }, { threshold: 0.15 });
                io.observe(root);
            } else {
                play(false);
            }
        }

        if (img.complete && img.naturalWidth > 0) {
            onReady();
        } else {
            img.addEventListener('load', onReady, { once: true });
            img.addEventListener('error', function () {
                root.classList.add('is-revealed');
            }, { once: true });
        }

        if (replayBtn) {
            replayBtn.addEventListener('click', function (e) {
                e.stopPropagation();
                play(true);
            });
        }

        stage.addEventListener('click', function () {
            if (!root.classList.contains('is-decoding')) {
                play(true);
            }
        });
    }

    function boot() {
        var nodes = document.querySelectorAll('[data-ascii-portrait]');
        for (var i = 0; i < nodes.length; i++) {
            initPortrait(nodes[i]);
        }
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', boot);
    } else {
        boot();
    }
})();
