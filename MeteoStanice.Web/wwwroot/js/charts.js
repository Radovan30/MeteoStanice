// Tenka vrstva mezi Blazorem a Chart.js (verze v wwwroot/lib/chartjs).
// Blazor posila popis grafu (ChartSpec), tady se z nej sestavi konfigurace Chart.js
// vcetne anotaci: vyznacene useky (box), vodorovne cary (line) a vrcholy (point + label).

const charts = new Map();
let sequence = 0;

function formatNumber(value, decimals) {
    if (value === null || value === undefined || Number.isNaN(value)) {
        return '–';
    }
    return value.toLocaleString('cs-CZ', { maximumFractionDigits: decimals, minimumFractionDigits: 0 });
}

function buildAnnotations(spec) {
    const annotations = {};

    // Deník má vlastní vrstvu. Bodové zásahy nemají uměle prodloužené trvání.
    (spec.journal || []).forEach((entry, i) => {
        const end = entry.end ?? spec.xMax;
        const point = end === entry.start;
        annotations['journal' + i] = {
            ...(point
                ? { type: 'line', xMin: entry.start, xMax: entry.start }
                : { type: 'box', xMin: entry.start, xMax: end,
                    backgroundColor: entry.selected ? 'rgba(0,128,121,.19)'
                        : entry.end == null ? 'rgba(0,128,121,.035)' : 'rgba(0,128,121,.10)' }),
            adjustScaleRange: false,
            borderColor: '#00766f',
            borderWidth: entry.selected ? 3 : 1.5,
            borderDash: [5, 3],
            drawTime: 'beforeDatasetsDraw'
        };
        annotations['journalLabel' + i] = {
            type: 'label',
            adjustScaleRange: false,
            xValue: (Math.max(entry.start, spec.xMin) + Math.min(end, spec.xMax)) / 2,
            yValue: ctx => ctx.chart.scales.y.max,
            yAdjust: 13 + (i % 3) * 20,
            content: '#' + (i + 1),
            backgroundColor: entry.selected ? '#003e3a' : '#00675f',
            color: '#fff',
            font: { size: 11, weight: 'bold' },
            borderRadius: 3,
            padding: 3
        };
    });

    (spec.boxes || []).forEach((box, i) => {
        annotations['box' + i] = {
            type: 'box',
            adjustScaleRange: false,
            xMin: box.xMin,
            xMax: box.xMax,
            backgroundColor: box.color,
            borderColor: box.borderColor || 'transparent',
            borderWidth: box.borderColor ? 2 : 0,
            drawTime: 'beforeDatasetsDraw',
            label: box.label ? {
                display: true,
                content: box.label,
                position: { x: 'start', y: 'end' },
                color: '#333',
                font: { size: 10 },
                backgroundColor: 'rgba(255,255,255,0.8)',
                padding: 2
            } : undefined
        };
    });

    (spec.hLines || []).forEach((line, i) => {
        annotations['line' + i] = {
            type: 'line',
            yMin: line.y,
            yMax: line.y,
            borderColor: line.color,
            borderWidth: 1.5,
            borderDash: line.dashed ? [6, 4] : undefined,
            label: line.label ? {
                display: true,
                content: line.label,
                position: 'end',
                color: line.color,
                font: { size: 10 },
                backgroundColor: 'rgba(255,255,255,0.85)',
                padding: 2
            } : undefined
        };
    });

    (spec.markers || []).forEach((marker, i) => {
        annotations['peak' + i] = {
            type: 'point',
            xValue: marker.x,
            yValue: marker.y,
            radius: 4,
            backgroundColor: marker.color,
            borderColor: '#ffffff',
            borderWidth: 1
        };
        annotations['peakLabel' + i] = {
            type: 'label',
            xValue: marker.x,
            yValue: marker.y,
            yAdjust: -14,
            content: marker.label,
            color: marker.color,
            font: { size: 10, weight: 'bold' },
            backgroundColor: 'rgba(255,255,255,0.8)',
            padding: 2
        };
    });

    return annotations;
}

function buildConfig(spec) {
    const decimals = spec.decimals ?? 1;
    const unit = spec.unit || '';

    const datasets = (spec.series || []).map(series => ({
        label: series.label,
        data: series.points,
        borderColor: series.color,
        backgroundColor: series.color,
        borderWidth: series.width ?? 1.5,
        borderDash: series.dashed ? [6, 4] : undefined,
        showLine: series.showLine ?? true,
        pointRadius: series.pointRadius ?? 0,
        pointHoverRadius: 3,
        spanGaps: false,
        tension: 0
    }));

    return {
        type: 'line',
        data: { datasets },
        options: {
            parsing: false,
            normalized: false,
            animation: false,
            responsive: true,
            maintainAspectRatio: false,
            interaction: { mode: 'nearest', axis: 'x', intersect: false },
            scales: {
                x: {
                    type: 'time',
                    min: spec.xMin ?? undefined,
                    max: spec.xMax ?? undefined,
                    time: {
                        tooltipFormat: 'd. M. yyyy HH:mm:ss',
                        displayFormats: {
                            second: 'HH:mm:ss',
                            minute: 'HH:mm',
                            hour: 'HH:mm',
                            day: 'd. M.',
                            week: 'd. M.',
                            month: 'M/yyyy'
                        }
                    },
                    ticks: { maxRotation: 0, autoSkip: true },
                    grid: { color: '#eeeeee' }
                },
                y: {
                    beginAtZero: !!spec.beginAtZero,
                    grace: spec.markers?.length ? '40%' : '12%',
                    min: spec.yMin ?? undefined,
                    max: spec.yMax ?? undefined,
                    title: { display: unit.length > 0, text: unit },
                    ticks: { callback: value => formatNumber(value, 2) },
                    grid: { color: '#eeeeee' }
                }
            },
            plugins: {
                legend: { display: datasets.length > 1, labels: { boxWidth: 14 } },
                tooltip: {
                    callbacks: {
                        label: context => context.parsed.y === null
                            ? null
                            : `${context.dataset.label}: ${formatNumber(context.parsed.y, decimals)} ${unit}`,
                        afterBody: items => {
                            const x = items[0]?.parsed.x;
                            return (spec.journal || [])
                                .filter(entry => entry.start <= x && (entry.end == null || x <= entry.end))
                                .map(entry => entry.label);
                        }
                    }
                },
                annotation: { annotations: buildAnnotations(spec) }
            }
        }
    };
}

export function scrollToChart(box) {
    const toolbar = box?.previousElementSibling;
    const target = toolbar?.classList.contains('chart-toolbar') ? toolbar : box;
    target?.scrollIntoView({ block: 'start', behavior: 'instant' });
}

// Výběr probíhá v prohlížeči. Přes SignalR pošleme až hotový časový úsek.
function bindZoom(chart, callback, signal) {
    const canvas = chart.canvas;
    const box = canvas.closest('.chart-box');
    document.addEventListener('keydown', e => {
        if (e.key === 'Escape' && !e.repeat && box.classList.contains('chart-expanded')) {
            box.querySelector('.chart-expand').click();
        }
    }, { signal });
    const brush = canvas.parentElement.querySelector('.chart-brush');
    let start = null;
    let wheelTimer;
    let wheelSteps = 0;
    const xAt = e => (e.clientX - canvas.getBoundingClientRect().left) * chart.width / canvas.clientWidth;
    const inPlot = e => {
        const { left, right, top, bottom } = chart.chartArea;
        const y = e.clientY - canvas.getBoundingClientRect().top;
        return xAt(e) >= left && xAt(e) <= right && y >= top && y <= bottom;
    };
    const clampX = e => Math.max(chart.chartArea.left, Math.min(chart.chartArea.right, xAt(e)));
    const time = x => Math.round(chart.scales.x.getValueForPixel(x));
    const send = (from, to) => callback.invokeMethodAsync('ZoomTo', Math.round(from), Math.round(to))
        .catch(error => { if (!signal.aborted) console.warn(error); });
    const cancel = () => {
        start = null;
        brush.hidden = true;
        clearTimeout(wheelTimer);
        wheelSteps = 0;
    };
    canvas.addEventListener('pointerdown', e => {
        if (!e.isPrimary || e.button !== 0 || !inPlot(e)) return;
        cancel();
        start = xAt(e);
        canvas.setPointerCapture(e.pointerId);
    }, { signal });
    canvas.addEventListener('pointermove', e => {
        if (start === null || !e.isPrimary) return;
        const end = clampX(e);
        const { top, bottom } = chart.chartArea;
        brush.hidden = Math.abs(start - end) < 6;
        Object.assign(brush.style, {
            left: Math.min(start, end) + 'px', width: Math.abs(start - end) + 'px',
            top: top + 'px', height: (bottom - top) + 'px'
        });
    }, { signal });
    canvas.addEventListener('pointerup', e => {
        if (start === null || !e.isPrimary) return;
        const end = clampX(e);
        if (Math.abs(start - end) >= 6) send(time(Math.min(start, end)), time(Math.max(start, end)));
        cancel();
    }, { signal });
    canvas.addEventListener('pointercancel', cancel, { signal });
    canvas.addEventListener('lostpointercapture', cancel, { signal });
    canvas.addEventListener('wheel', e => {
        if (!e.ctrlKey || !inPlot(e) || !e.deltaY) return;
        e.preventDefault();
        const anchor = time(xAt(e));
        const { min, max } = chart.scales.x;
        wheelSteps = Math.max(-6, Math.min(6, wheelSteps + Math.sign(e.deltaY)));
        clearTimeout(wheelTimer);
        wheelTimer = setTimeout(() => {
            const factor = Math.pow(1.35, wheelSteps);
            wheelSteps = 0;
            send(anchor + (min - anchor) * factor, anchor + (max - anchor) * factor);
        }, 110);
    }, { signal, passive: false });
    signal.addEventListener('abort', cancel, { once: true });
    return cancel;
}

export function create(canvas, spec, callback) {
    if (!canvas?.isConnected) {
        return null;
    }
    const id = 'chart' + (++sequence);
    const chart = new window.Chart(canvas, buildConfig(spec));
    const controller = new AbortController();
    const cancel = bindZoom(chart, callback, controller.signal);
    charts.set(id, { chart, controller, cancel });
    return id;
}

export function update(id, spec) {
    const entry = charts.get(id);
    if (!entry?.chart.canvas?.isConnected) {
        return;
    }
    entry.cancel();
    const chart = entry.chart;
    const config = buildConfig(spec);
    chart.data = config.data;
    chart.options = config.options;
    chart.update('none');
}

export function destroy(id) {
    const entry = charts.get(id);
    if (entry) {
        entry.controller.abort();
        entry.chart.destroy();
        charts.delete(id);
    }
}
