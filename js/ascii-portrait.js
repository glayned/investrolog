(function () {
    'use strict';

    const grid = 40;
    const glyphs = '.:-+xX#0936';
    const duration = 4850;
    const reveal = 4020;

    function smooth(t) {
        t = Math.max(0, Math.min(1, t));
        return t * t * (3 - 2 * t);
    }

    function sample(img) {
        const buffer = document.createElement('canvas');
        buffer.width = buffer.height = grid;
        const ctx = buffer.getContext('2d');
        ctx.imageSmoothingQuality = 'high';
        // Each square in the sample maps to a rectangular type cell, not a square crop.
        ctx.drawImage(img, 0, 0, grid, grid);
        const pixels = ctx.getImageData(0, 0, grid, grid).data;
        const ink = Float32Array.from({ length: grid * grid }, (_, i) => {
            const p = 4 * i;
            return 1 - (0.299 * pixels[p] + 0.587 * pixels[p + 1] + 0.114 * pixels[p + 2]) / 255;
        });

        return Array.from(ink, (tone, i) => {
            const x = i % grid;
            const y = Math.floor(i / grid);
            const mean = ((x ? ink[i - 1] : tone) + (x < grid - 1 ? ink[i + 1] : tone)
                + (ink[i - grid] ?? tone) + (ink[i + grid] ?? tone)) / 4;
            const density = Math.max(0, Math.min(1, (tone + (tone - mean) * 0.85 - 0.15) / 0.85));
            const seed = Math.random();
            const appear = 2490 * seed + 420 * (1 - density) - 280;
            return {
                x, y, appear,
                settle: appear + 680 + 690 * Math.random(),
                glyph: Math.round(density * (glyphs.length - 1)),
                opacity: 0.48 + 0.44 * density,
                seed
            };
        });
    }

    function init(root) {
        const img = root.querySelector('img');
        const replay = root.querySelector('.ap-replay');
        const canvas = root.querySelector('canvas');
        const ctx = canvas.getContext('2d');
        if (!ctx || !img.naturalWidth) return;

        const w = canvas.width / grid;
        const h = canvas.height / grid;
        const atlas = document.createElement('canvas');
        atlas.width = w * glyphs.length;
        atlas.height = h;
        const type = atlas.getContext('2d');
        if (!type) return;
        type.font = '500 17px "IBM Plex Mono", monospace';
        type.textAlign = 'center';
        type.fillStyle = '#fafafa';
        for (let i = 0; i < glyphs.length; i++) {
            type.fillText(glyphs[i], (i + 0.5) * w, h - 2);
        }

        let cells;
        try {
            cells = sample(img);
        } catch {
            // Pixel reads can be blocked by browser privacy settings.
            return;
        }

        let frame;
        let observer;
        const motion = window.matchMedia('(prefers-reduced-motion: reduce)');

        function finish() {
            observer?.disconnect();
            cancelAnimationFrame(frame);
            ctx.clearRect(0, 0, canvas.width, canvas.height);
            root.style.removeProperty('--progress');
            root.classList.remove('is-decoding');
        }

        function paint(ms) {
            ctx.clearRect(0, 0, canvas.width, canvas.height);
            ctx.globalAlpha = 1 - smooth((ms - reveal) / (duration - reveal));
            ctx.fillStyle = '#101010';
            ctx.fillRect(0, 0, canvas.width, canvas.height);
            for (const cell of cells) {
                if (ms < cell.appear) continue;
                const fadeIn = smooth((ms - cell.appear) / 180);
                const fadeOut = smooth((ms - reveal - 320 * cell.seed) / (duration - reveal - 320));
                const lock = smooth((ms - cell.appear) / (cell.settle - cell.appear));
                let index = cell.glyph;
                if (lock < 1 && index) {
                    const tick = Math.floor((ms - cell.appear) / 105);
                    const noise = (Math.floor(cell.seed * 97) + tick * 7) % glyphs.length;
                    index = Math.round(noise * (1 - lock) + index * lock);
                }
                ctx.globalAlpha = cell.opacity * fadeIn * (1 - fadeOut);
                ctx.drawImage(atlas, index * w, 0, w, h, cell.x * w, cell.y * h, w, h);
            }
            root.style.setProperty('--progress', ms / duration);
        }

        function play() {
            finish();
            root.classList.add('is-decoding');
            const start = performance.now();
            function draw(now) {
                if (now - start >= duration) return finish();
                paint(now - start);
                frame = requestAnimationFrame(draw);
            }
            draw(start);
        }

        replay.addEventListener('click', play);
        replay.hidden = false;
        if (!motion.matches) {
            if ('IntersectionObserver' in window) {
                paint(0);
                observer = new IntersectionObserver(entries => {
                    if (entries.some(entry => entry.intersectionRatio >= 0.45)) play();
                }, { threshold: 0.45 });
                observer.observe(canvas);
            } else {
                play();
            }
        }
        motion.addEventListener?.('change', finish);
        root.classList.add('is-ready');
    }

    document.querySelectorAll('[data-ascii-portrait]').forEach(root => {
        const img = root.querySelector('img');
        if (img.complete) init(root);
        else img.addEventListener('load', () => init(root), { once: true });
    });
})();
