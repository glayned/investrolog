const NgMoexCard = (() => {
    'use strict';

    const formats = { portrait: [1080, 1350], landscape: [1200, 675] };
    const gold = '#c89235', muted = '#aaa', white = '#f0f0f0', highlight = '#e7b75d';
    const mono = '"IBM Plex Mono", monospace', sans = 'Geologica, sans-serif';

    function draw(format, data) {
        const [w, h] = formats[format];
        const wide = format === 'landscape';
        const canvas = document.createElement('canvas');
        canvas.width = w;
        canvas.height = h;
        const ctx = canvas.getContext('2d');
        const rect = (x, y, width, height, color) => {
            ctx.fillStyle = color;
            ctx.fillRect(x, y, width, height);
        };
        const panel = (x, y, width, height) => {
            rect(x, y, width, height, '#222');
            rect(x + 1, y + 1, width - 2, height - 2, '#0f0f0f');
        };
        const text = (value, x, y, opts = {}) => {
            const { size = 20, family = mono, weight = 400, color = white, align = 'left', max } = opts;
            ctx.fillStyle = color;
            ctx.font = `${weight} ${size}px ${family}`;
            ctx.textAlign = align;
            ctx.textBaseline = 'middle';
            if (max) ctx.fillText(value, x, y, max);
            else ctx.fillText(value, x, y);
            return ctx.measureText(value).width;
        };
        rect(0, 0, w, h, '#080808');
        for (let x = 0; x < w; x += 32) rect(x, 0, 1, h, '#ffffff04');
        for (let y = 0; y < h; y += 32) rect(0, y, w, 1, '#ffffff04');

        const x = wide ? 43 : 54, width = w - 2 * x, right = w - x;
        rect(x, wide ? 30 : 54, width, 2, gold);
        text('#MarketMatrix', x, wide ? 55 : 88, { color: gold });
        text('@InvestroLog', right, wide ? 55 : 88, { align: 'right' });
        text(`NG ↔ MOEX · уровни на ${data.date}`, x, wide ? 103 : 162,
            { size: wide ? 46 : 54, family: sans, weight: 650, max: width });
        text(`${data.cme} ↔ ${data.moex} · опционы по дневному снимку`, x, wide ? 145 : 217,
            { size: wide ? 18 : 23, color: muted, max: width });

        const marketWidth = wide ? 320 : width;
        const marketX = wide ? right - marketWidth : x;
        const marketY = wide ? 181 : 261;
        const marketH = wide ? 87 : 126;
        panel(marketX, marketY, marketWidth, marketH);
        rect(marketX + marketWidth / 2, marketY, 1, marketH, '#222');
        for (const [i, label, value] of [[0, data.priceLabel, data.price], [1, 'Спред', data.spread]]) {
            const left = marketX + marketWidth / 2 * i + (wide ? 15 : 25);
            text(label.toUpperCase(), left, marketY + (wide ? 23 : 32),
                { size: wide ? 14 : 18, color: muted, max: marketWidth / 2 - 25 });
            text(value, left, marketY + (wide ? 57 : 81),
                { size: wide ? 32 : 52, weight: 500, color: i ? gold : white, max: marketWidth / 2 - 25 });
        }

        const tableY = wide ? marketY : marketY + marketH + 25;
        const tableW = wide ? width - marketWidth - 25 : width;
        const headH = wide ? 34 : 51;
        const rowH = Math.min(wide ? 42 : 70, (wide ? 352 : 570) / Math.max(data.rows.length, 1));
        const tableH = headH + data.rows.length * rowH;
        const inset = wide ? 15 : 22;
        const [cmeX, deltaX, moexX] = [x + tableW * (wide ? .62 : .55), x + tableW * .80, x + tableW - inset];
        panel(x, tableY, tableW, tableH);
        text('УРОВЕНЬ', x + inset, tableY + headH / 2, { size: wide ? 14 : 18, color: muted });
        for (const [title, col] of [[`CME · ${data.cme}`, cmeX], ['Δ к цене, п.', deltaX], [`MOEX · ${data.moex}`, moexX]]) {
            text(title, col, tableY + headH / 2, { size: wide ? 14 : 18, color: muted, align: 'right' });
        }
        data.rows.forEach((row, i) => {
            const top = tableY + headH + i * rowH;
            const center = top + rowH / 2;
            rect(x + 1, top, tableW - 2, 1, '#222');
            if (row.current) {
                rect(x + 1, top, tableW - 2, rowH, '#c8923518');
                rect(x + 1, top, 3, rowH, gold);
            }
            const size = Math.min(wide ? 18 : 22, rowH * .58);
            const labelWidth = text(row.name, x + inset, center,
                { size, family: sans, color: row.current ? gold : white });
            if (row.tag) text(row.tag, x + inset + labelWidth + 14, center,
                { size: Math.min(wide ? 14 : 17, size), color: muted });
            for (const [value, col] of [[row.cmePrice, cmeX], [row.delta, deltaX], [row.price, moexX]]) {
                text(value, col, center, {
                    size: Math.min(wide ? 21 : 26, rowH * .65), weight: 500, align: 'right',
                    color: row.current && col === moexX ? gold : row.nearest ? highlight : col === moexX ? white : muted
                });
            }
        });

        const wallsY = wide ? marketY + marketH + 24 : tableY + tableH + 22;
        const wallsH = wide ? 152 : 121;
        panel(marketX, wallsY, marketWidth, wallsH);
        text('БЛИЖАЙШИЕ СТЕНЫ', marketX + inset, wallsY + 23,
            { size: wide ? 14 : 18, color: gold });
        const wallWidth = wide ? marketWidth : marketWidth / 2;
        const sides = data.walls.length ? data.walls : [{ label: 'Нет данных', value: '—' }];
        sides.forEach((wall, i) => {
            const left = marketX + inset + (wide ? 0 : i * wallWidth);
            const top = wallsY + 54 + (wide ? i * 54 : 0);
            text(wall.onWall ? wall.name : `${i ? '↓' : '↑'} ${wall.name || wall.label}`, left, top,
                { size: wide ? 15 : 19, color: muted });
            text(wall.value, left, top + (wide ? 22 : 31),
                { size: wide ? 18 : 25, weight: 500, color: highlight, max: wallWidth - 2 * inset });
        });

        text(data.pairWarning ? 'Разные сроки контрактов: спред включает разницу между месяцами.'
            : 'Пересчёт уровней в MOEX по спреду расчёта.', x, wide ? 589 : 1220,
            { size: 16, color: data.pairWarning ? highlight : muted });
        rect(x, h - (wide ? 57 : 92), width, 1, '#222');
        text(data.stamp, x, h - (wide ? 34 : 58), { size: wide ? 16 : 18, color: muted, max: width * .63 });
        text('investrolog.pro/ng-moex/', right, h - (wide ? 34 : 58),
            { size: wide ? 16 : 18, align: 'right' });
        return canvas;
    }

    function pngBlob(canvas) {
        const bytes = atob(canvas.toDataURL('image/png').split(',')[1]);
        return new Blob([Uint8Array.from(bytes, char => char.charCodeAt(0))], { type: 'image/png' });
    }

    async function save(format, data) {
        if (document.fonts) {
            if (document.fonts.load) {
                await Promise.all([
                    document.fonts.load('650 54px Geologica', 'уровни'),
                    document.fonts.load('400 20px "IBM Plex Mono"', 'Котировки'),
                    document.fonts.load('500 52px "IBM Plex Mono"', '0123456789')
                ].map(font => font.catch(() => {})));
            }
            await document.fonts.ready;
        }
        const canvas = draw(format, data);
        const now = new Date().toISOString();
        const filename = `ng-moex-levels-${now.slice(0, 10)}-${now.slice(11, 16).replace(':', '')}-${canvas.width}x${canvas.height}.png`;
        let blob;
        if (window.matchMedia('(pointer: coarse)').matches && navigator.share && navigator.canShare && typeof File === 'function') {
            try {
                blob = pngBlob(canvas);
                const files = [new File([blob], filename, { type: blob.type })];
                if (navigator.canShare({ files })) {
                    await navigator.share({ files });
                    return;
                }
            } catch (error) {
                if (error.name === 'AbortError') return;
            }
        }
        if (!blob && canvas.toBlob) blob = await new Promise(resolve => canvas.toBlob(resolve, 'image/png'));
        const url = URL.createObjectURL(blob || pngBlob(canvas));
        const anchor = document.createElement('a');
        anchor.href = url;
        anchor.download = filename;
        document.body.appendChild(anchor);
        try {
            anchor.click();
        } finally {
            anchor.remove();
            setTimeout(() => URL.revokeObjectURL(url), 1000);
        }
    }

    return { save };
})();
