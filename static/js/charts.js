/*
 * Dashboard charts (Phase 8).
 *
 * Every element with data-chart="line|stacked-bar|hbar" and data-src="<API URL>"
 * is drawn with Chart.js from the JSON shape documented in dashboard/api.py.
 * Each chart also gets a "View as table" twin built from the same data, so no
 * value is only reachable by hovering. One period filter ([data-chart-range])
 * re-fetches every chart marked data-range-scoped.
 */
(function () {
  "use strict";
  if (!window.Chart) return;

  var css = getComputedStyle(document.documentElement);
  function token(name, fallback) { return (css.getPropertyValue(name) || "").trim() || fallback; }
  var COLORS = {
    series: [token("--chart-1", "#257de0"), token("--chart-2", "#f47230")],
    text: token("--hr-text", "#1f2937"),
    muted: token("--hr-muted", "#6b7280"),
    grid: token("--chart-grid", "#eef1f5"),
    surface: "#ffffff",
  };

  Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
  Chart.defaults.font.size = 12;
  Chart.defaults.color = COLORS.muted;
  if (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
    Chart.defaults.animation = false;
  }

  var inr = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });
  var inrShort = function (v) {  // axis ticks: ₹20L, ₹1.5Cr
    if (Math.abs(v) >= 1e7) return "₹" + +(v / 1e7).toFixed(1) + "Cr";
    if (Math.abs(v) >= 1e5) return "₹" + +(v / 1e5).toFixed(1) + "L";
    if (Math.abs(v) >= 1e3) return "₹" + +(v / 1e3).toFixed(0) + "K";
    return "₹" + v;
  };
  var FORMAT = {
    percent: function (v) { return v.toFixed(1) + "%"; },
    inr: function (v) { return inr.format(v); },
    people: function (v) { return v + (v === 1 ? " person" : " people"); },
  };
  function fmt(unit, v) { return v === null || v === undefined ? "—" : (FORMAT[unit] || String)(v); }

  // Vertical hairline at the hovered month (line charts).
  var crosshair = {
    id: "crosshair",
    afterDatasetsDraw: function (chart) {
      var active = chart.tooltip && chart.tooltip.getActiveElements();
      if (!active || !active.length || chart.config.type !== "line") return;
      var x = active[0].element.x, area = chart.chartArea, ctx = chart.ctx;
      ctx.save();
      ctx.strokeStyle = COLORS.muted; ctx.globalAlpha = 0.35; ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(x, area.top); ctx.lineTo(x, area.bottom); ctx.stroke();
      ctx.restore();
    },
  };

  // Selective direct labels: the latest point of a line, and each bar end of a ranked bar chart.
  var directLabels = {
    id: "directLabels",
    afterDatasetsDraw: function (chart, args, options) {
      if (!options.mode) return;
      var ctx = chart.ctx, unit = options.unit;
      ctx.save();
      ctx.fillStyle = COLORS.text;
      ctx.font = "600 12px " + Chart.defaults.font.family;
      chart.data.datasets.forEach(function (dataset, di) {
        var meta = chart.getDatasetMeta(di);
        meta.data.forEach(function (el, i) {
          var v = dataset.data[i];
          if (v === null || v === undefined) return;
          if (options.mode === "last") {
            var last = dataset.data.length - 1;
            while (last > 0 && (dataset.data[last] === null)) last--;
            if (i !== last) return;
            var text = fmt(unit, v), half = ctx.measureText(text).width / 2;
            var x = Math.min(Math.max(el.x, half + 2), chart.width - half - 2);  // keep it inside the canvas
            ctx.textAlign = "center"; ctx.textBaseline = "bottom";
            ctx.fillText(text, x, el.y - 8);
          } else if (options.mode === "end") {
            ctx.textAlign = "left"; ctx.textBaseline = "middle";
            ctx.fillText(String(v), el.x + 6, el.y);
          }
        });
      });
      ctx.restore();
    },
  };

  function axisY(unit, values) {
    var axis = {
      beginAtZero: unit !== "percent",
      border: { display: false },
      grid: { color: COLORS.grid, drawTicks: false },
      ticks: { padding: 8, maxTicksLimit: 5 },
    };
    if (unit === "percent") {
      var shown = values.filter(function (v) { return v !== null; });
      var low = shown.length ? Math.min.apply(null, shown) : 0;
      axis.min = Math.max(0, Math.floor((low - 5) / 10) * 10);  // not zero-based: attendance lives near 90-100%
      axis.max = 100;
      axis.ticks.callback = function (v) { return v + "%"; };
    } else if (unit === "inr") {
      axis.ticks.callback = inrShort;
    } else {
      axis.ticks.precision = 0;
    }
    return axis;
  }

  function tooltip(unit, extra) {
    return {
      backgroundColor: "#111827", padding: 10, cornerRadius: 6, boxPadding: 4,
      titleFont: { weight: "600" }, usePointStyle: true,
      callbacks: Object.assign({
        label: function (item) {
          return " " + item.dataset.label + ": " + fmt(unit, item.raw);
        },
      }, extra || {}),
    };
  }

  function buildConfig(kind, data) {
    var unit = data.unit;
    var datasets = data.series.map(function (s, i) {
      var color = COLORS.series[i % COLORS.series.length];  // at most two series per chart (validated pair)
      return { label: s.label, data: s.data, backgroundColor: color, borderColor: color };
    });
    var allValues = [].concat.apply([], data.series.map(function (s) { return s.data; }));

    if (kind === "line") {
      datasets.forEach(function (d) {
        Object.assign(d, {
          borderWidth: 2, tension: 0, spanGaps: false,
          pointRadius: 4, pointHoverRadius: 6, pointBorderColor: COLORS.surface, pointBorderWidth: 2,
          pointBackgroundColor: d.borderColor, pointHitRadius: 14,
        });
      });
      return {
        type: "line",
        data: { labels: data.labels, datasets: datasets },
        options: {
          maintainAspectRatio: false, interaction: { mode: "index", intersect: false },
          layout: { padding: { top: 22, right: 12 } },
          scales: { x: { grid: { display: false }, border: { color: COLORS.grid }, ticks: { maxRotation: 0, autoSkipPadding: 14 } }, y: axisY(unit, allValues) },
          plugins: { legend: { display: datasets.length > 1 }, tooltip: tooltip(unit), directLabels: { mode: "last", unit: unit } },
        },
        plugins: [crosshair, directLabels],
      };
    }

    if (kind === "stacked-bar") {
      var top = datasets.length - 1;
      datasets.forEach(function (d, i) {
        Object.assign(d, {
          maxBarThickness: 34,
          borderColor: COLORS.surface,
          borderWidth: i === 0 ? 0 : { top: 0, bottom: 2, left: 0, right: 0 },  // 2px surface gap between segments
          borderSkipped: false,
          borderRadius: i === top ? { topLeft: 4, topRight: 4 } : 0,  // rounded data end, flat at the baseline
        });
      });
      return {
        type: "bar",
        data: { labels: data.labels, datasets: datasets },
        options: {
          maintainAspectRatio: false, interaction: { mode: "index", intersect: false },
          scales: {
            x: { stacked: true, grid: { display: false }, border: { color: COLORS.grid }, ticks: { maxRotation: 0, autoSkipPadding: 14 } },
            y: Object.assign(axisY(unit, []), { stacked: true }),
          },
          plugins: {
            legend: { position: "top", align: "end", labels: { usePointStyle: true, pointStyle: "rectRounded", boxWidth: 10, boxHeight: 10, color: COLORS.text } },
            tooltip: tooltip(unit, {
              footer: function (items) {
                var sum = items.reduce(function (t, item) { return t + (item.raw || 0); }, 0);
                var lines = items.length > 1 ? ["Gross: " + fmt(unit, sum)] : [];
                if (data.people) lines.push(data.people[items[0].dataIndex] + " payslips");
                return lines;
              },
            }),
          },
        },
      };
    }

    // hbar: ranked horizontal bars, labelled at the bar end instead of an x axis
    datasets.forEach(function (d) {
      Object.assign(d, { maxBarThickness: 18, borderRadius: { topRight: 4, bottomRight: 4 }, borderSkipped: false });
    });
    return {
      type: "bar",
      data: { labels: data.labels, datasets: datasets },
      options: {
        indexAxis: "y", maintainAspectRatio: false,
        layout: { padding: { right: 28 } },
        scales: {
          x: { display: false, beginAtZero: true, grace: "8%" },
          y: { grid: { display: false }, border: { display: false }, ticks: { color: COLORS.text, autoSkip: false } },
        },
        plugins: { legend: { display: false }, tooltip: tooltip(unit), directLabels: { mode: "end", unit: unit } },
      },
      plugins: [directLabels],
    };
  }

  function renderTable(container, data) {
    var table = document.createElement("table");
    table.className = "table table-sm mb-0";
    var head = table.createTHead().insertRow();
    [data.unit === "people" ? "Department" : "Month"].concat(data.series.map(function (s) { return s.label; }))
      .forEach(function (text, i) {
        var th = document.createElement("th");
        th.textContent = text; if (i) th.className = "text-end";
        head.appendChild(th);
      });
    var body = table.createTBody();
    data.labels.forEach(function (label, row) {
      var tr = body.insertRow();
      tr.insertCell().textContent = label;
      data.series.forEach(function (s) {
        var td = tr.insertCell();
        td.className = "text-end";
        td.textContent = fmt(data.unit, s.data[row]);
      });
    });
    container.replaceChildren(table);
  }

  function ChartCard(card) {
    this.card = card;
    this.box = card.querySelector("[data-chart-box]");
    this.canvas = card.querySelector("canvas");
    this.message = card.querySelector("[data-chart-message]");
    this.note = card.querySelector("[data-chart-note]");
    this.table = card.querySelector("[data-chart-table]");
    this.chart = null;
    this.request = 0;
  }

  ChartCard.prototype.setMessage = function (text, retry) {
    this.message.replaceChildren(document.createTextNode(text));
    if (retry) {
      var button = document.createElement("button");
      button.type = "button"; button.className = "btn btn-link btn-sm p-0 ms-1"; button.textContent = "Try again";
      button.addEventListener("click", this.load.bind(this, this.months));
      this.message.appendChild(button);
    }
    this.message.hidden = !text;
  };

  ChartCard.prototype.load = function (months) {
    var self = this, id = ++this.request;
    this.months = months;
    var url = this.card.dataset.src + (months ? (this.card.dataset.src.indexOf("?") < 0 ? "?" : "&") + "months=" + months : "");
    this.box.classList.add("is-loading");  // keep the previous chart, dimmed, while the new data loads
    fetch(url, { credentials: "same-origin", headers: { Accept: "application/json" } })
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(function (data) { if (id === self.request) self.draw(data); })
      .catch(function () {
        if (id !== self.request) return;
        self.box.classList.remove("is-loading");
        self.setMessage("This chart could not be loaded.", true);
      });
  };

  ChartCard.prototype.draw = function (data) {
    this.box.classList.remove("is-loading");
    var kind = this.card.dataset.chart;
    if (kind === "hbar") this.box.style.height = Math.max(120, data.labels.length * 34 + 16) + "px";
    this.note.textContent = data.note || "";
    renderTable(this.table, data);
    var hasData = data.series.some(function (s) { return s.data.some(function (v) { return v !== null; }); });
    if (this.chart) { this.chart.destroy(); this.chart = null; }
    this.canvas.hidden = !hasData;
    if (!hasData) { this.setMessage("No data for this period yet."); return; }
    this.setMessage("");
    this.chart = new Chart(this.canvas, buildConfig(kind, data));
  };

  document.addEventListener("DOMContentLoaded", function () {
    var cards = Array.prototype.map.call(document.querySelectorAll("[data-chart][data-src]"), function (el) {
      var card = new ChartCard(el);
      card.load(el.hasAttribute("data-range-scoped") ? 6 : null);
      return card;
    });
    document.querySelectorAll("[data-chart-range]").forEach(function (group) {
      group.addEventListener("click", function (event) {
        var button = event.target.closest("[data-months]");
        if (!button || button.classList.contains("active")) return;
        group.querySelectorAll("[data-months]").forEach(function (b) {
          var on = b === button; b.classList.toggle("active", on); b.setAttribute("aria-pressed", on);
        });
        cards.forEach(function (card) {
          if (card.card.hasAttribute("data-range-scoped")) card.load(Number(button.dataset.months));
        });
      });
    });
  });
})();
