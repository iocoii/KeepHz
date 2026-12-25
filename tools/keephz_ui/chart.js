"use strict";

/* Chart model and canvas drawing, kept separate so the pure logic is testable. */
(function (root) {
  const finite = (value) => typeof value === "number" && Number.isFinite(value);
  const rateKeys = ["hz", "game_fps", "capture_fps"];
  const temperatureKeys = ["skin_c", "battery_c", "cpu_c", "gpu_c"];

  function chartModel(history, start, end) {
    const points = (Array.isArray(history) ? history : [])
      .filter((point) => point && finite(point.timestamp) && point.timestamp >= start && point.timestamp <= end)
      .sort((a, b) => a.timestamp - b.timestamp);
    const values = (keys, rows) => rows.flatMap((point) => keys.map((key) => point[key])).filter(finite);
    const hasData = values([...rateKeys, ...temperatureKeys], points).length > 0;
    const temperatures = values(temperatureKeys, points);
    const rates = values(rateKeys, points);
    const maxTemperature = Math.max(70, ...temperatures.map((value) => Math.ceil(value / 10) * 10));
    const maxRate = Math.max(144, ...rates.map((value) => Math.ceil(value / 60) * 60));
    return { points, hasData, maxTemperature, maxRate, start, end };
  }

  function seriesSegments(points, key, maximum, x, y, maxGap) {
    const segments = [];
    let current = null;
    let previous = null;
    for (const point of points) {
      if (!finite(point[key])) {
        current = null;
        previous = null;
        continue;
      }
      const item = { x: x(point.timestamp), y: y(point[key], maximum) };
      if (!Number.isFinite(item.x) || !Number.isFinite(item.y)) {
        current = null;
        previous = null;
        continue;
      }
      if (!current || point.timestamp - previous.timestamp > maxGap) {
        current = [item];
        segments.push(current);
      } else {
        current.push(item);
      }
      previous = point;
    }
    return segments;
  }

  const WINDOW_S = 600;
  const HOLDING_HZ = 119;
  const SERIES = {
    rates: { floor: 0, ticks: [0, 60, 120], unit: "", lines: [["capture_fps", "capture", 1.75], ["game_fps", "game", 2.25]] },
    heat: { floor: 20, ticks: [20, 40, 60, 80], unit: "°", lines: [["gpu_c", "cpu", 1.75, [2, 4]], ["cpu_c", "cpu", 1.75], ["battery_c", "battery", 2], ["skin_c", "skin", 2.75]] }
  };

  function prepare(canvas) {
    const bounds = canvas.getBoundingClientRect();
    if (!bounds.width || !bounds.height) return null;
    const ratio = root.devicePixelRatio || 1;
    canvas.width = Math.max(1, Math.round(bounds.width * ratio));
    canvas.height = Math.max(1, Math.round(bounds.height * ratio));
    const context = canvas.getContext("2d");
    if (!context) return null;
    context.setTransform(1, 0, 0, 1, 0, 0);
    context.scale(ratio, ratio);
    return { context, width: bounds.width, height: bounds.height };
  }

  /* One slot per tick. A slot shows its lowest reading, so a short drop is never averaged away. */
  function refreshSlots(history, now, count) {
    const start = now - WINDOW_S;
    const { points } = chartModel(history, start - 8, now);
    const readings = points.filter((point) => finite(point.hz));
    const slots = [];
    for (let index = 0; index < count; index += 1) {
      const from = start + index / count * WINDOW_S;
      const to = start + (index + 1) / count * WINDOW_S;
      let inside = readings.filter((point) => point.timestamp >= from && point.timestamp < to);
      if (!inside.length) {
        // Between two readings the last one still holds; after 8 s it is unknown.
        const previous = readings.filter((point) => point.timestamp < from).pop();
        if (previous && from - previous.timestamp <= 8) inside = [previous];
      }
      const lowest = inside.reduce((low, point) => !low || point.hz < low.hz ? point : low, null);
      slots.push(lowest ? { hz: lowest.hz, capturing: lowest.engine_running === true } : null);
    }
    return slots;
  }

  function dropSummary(history, now) {
    const { points } = chartModel(history, now - WINDOW_S, now);
    const readings = points.filter((point) => finite(point.hz) && point.engine_running === true);
    let drops = 0;
    let lowest = Infinity;
    let below = false;
    for (const point of readings) {
      const low = point.hz < HOLDING_HZ;
      if (low && !below) drops += 1;
      if (low) lowest = Math.min(lowest, point.hz);
      below = low;
    }
    return { readings: readings.length, drops, lowest: drops ? lowest : null };
  }

  function drawStrip(canvas, history, now, colors, cursor = null) {
    const area = prepare(canvas);
    if (!area) return null;
    const { context, width, height } = area;
    const pitch = 5;
    const count = Math.max(1, Math.floor((width + 2) / pitch));
    const slots = refreshSlots(history, now, count);
    slots.forEach((slot, index) => {
      const x = width - (count - index) * pitch + 2;
      if (!slot) {
        context.fillStyle = colors.line;
        context.fillRect(x, height - 3, 3, 3);
        return;
      }
      const tall = Math.max(6, Math.min(1, slot.hz / 120) * height);
      context.fillStyle = slot.hz >= HOLDING_HZ ? colors.ink : slot.capturing ? colors.drop : colors.muted;
      context.fillRect(x, height - tall, 3, tall);
    });
    if (finite(cursor)) {
      context.fillStyle = colors.muted;
      context.fillRect((cursor - now + WINDOW_S) / WINDOW_S * width, 0, 1, height);
    }
    return slots;
  }

  function drawChart(canvas, history, now, colors, kind = "rates", options = {}) {
    const area = prepare(canvas);
    if (!area) return null;
    const { context, width, height } = area;
    const config = SERIES[kind];
    const plot = { left: 34, right: width - 5, top: 8, bottom: height - 22 };
    if (plot.right <= plot.left || plot.bottom <= plot.top) return null;
    const start = now - WINDOW_S;
    const model = chartModel(history, start, now);
    const top = kind === "heat" ? Math.max(90, model.maxTemperature) : model.maxRate;
    const x = (timestamp) => plot.left + (timestamp - start) / WINDOW_S * (plot.right - plot.left);
    const y = (value) => plot.bottom - (Math.max(value, config.floor) - config.floor) / (top - config.floor) * (plot.bottom - plot.top);
    context.font = "12px ui-sans-serif, system-ui, sans-serif";
    context.lineWidth = 1;
    for (const tick of config.ticks) {
      const py = Math.round(y(tick)) + 0.5;
      context.strokeStyle = colors.line;
      context.beginPath(); context.moveTo(plot.left, py); context.lineTo(plot.right, py); context.stroke();
      context.fillStyle = colors.muted; context.textAlign = "left";
      context.fillText(`${tick}${config.unit}`, 0, py + 4);
    }
    [[start, "10 min ago", "left"], [now, "now", "right"]].forEach(([timestamp, label, align]) => {
      context.fillStyle = colors.muted; context.textAlign = align; context.fillText(label, x(timestamp), height - 4);
    });
    if (finite(options.limit) && model.hasData) {
      const py = y(options.limit);
      context.strokeStyle = colors.skin; context.setLineDash([5, 4]);
      context.beginPath(); context.moveTo(plot.left, py); context.lineTo(plot.right, py); context.stroke();
      context.setLineDash([]);
    }
    context.lineJoin = "round";
    for (const [key, shade, lineWidth, dash] of config.lines) {
      context.strokeStyle = colors[shade]; context.fillStyle = colors[shade];
      context.lineWidth = lineWidth; context.setLineDash(dash || []);
      for (const segment of seriesSegments(model.points, key, top, x, y, 8)) {
        if (segment.length === 1) {
          // A single sample is a dot, never a line stretched across the plot.
          context.beginPath(); context.arc(segment[0].x, segment[0].y, 2.5, 0, 2 * Math.PI); context.fill();
          continue;
        }
        context.beginPath();
        context.moveTo(segment[0].x, segment[0].y);
        for (let index = 1; index < segment.length; index += 1) context.lineTo(segment[index].x, segment[index].y);
        context.stroke();
      }
      context.setLineDash([]);
      const last = [...model.points].reverse().find((point) => finite(point[key]));
      if (last) { context.beginPath(); context.arc(x(last.timestamp), y(last[key]), 3.5, 0, 2 * Math.PI); context.fill(); }
    }
    if (finite(options.cursor)) {
      context.fillStyle = colors.muted;
      context.fillRect(x(options.cursor), plot.top, 1, plot.bottom - plot.top);
    }
    return model;
  }

  const api = { WINDOW_S, HOLDING_HZ, chartModel, seriesSegments, refreshSlots, dropSummary, drawStrip, drawChart };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  root.KeepHzChart = api;
})(typeof globalThis !== "undefined" ? globalThis : window);
