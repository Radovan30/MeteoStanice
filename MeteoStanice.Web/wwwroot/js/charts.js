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

    (spec.boxes || []).forEach((box, i) => {
        annotations['box' + i] = {
            type: 'box',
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
            normalized: true,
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
                            : `${context.dataset.label}: ${formatNumber(context.parsed.y, decimals)} ${unit}`
                    }
                },
                annotation: { annotations: buildAnnotations(spec) }
            }
        }
    };
}

export function create(canvas, spec) {
    if (!canvas?.isConnected) {
        return null;
    }
    const id = 'chart' + (++sequence);
    charts.set(id, new window.Chart(canvas, buildConfig(spec)));
    return id;
}

export function update(id, spec) {
    const chart = charts.get(id);
    if (!chart?.canvas?.isConnected) {
        return;
    }
    const config = buildConfig(spec);
    chart.data = config.data;
    chart.options = config.options;
    chart.update('none');
}

export function destroy(id) {
    const chart = charts.get(id);
    if (chart) {
        chart.destroy();
        charts.delete(id);
    }
}
