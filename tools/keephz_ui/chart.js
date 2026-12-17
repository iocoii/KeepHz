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

  function drawChart(canvas, history, now, colors) {
    const bounds = canvas.getBoundingClientRect();
    if (!bounds.width || !bounds.height) return null;
    const ratio = root.devicePixelRatio || 1;
    canvas.width = Math.max(1, Math.round(bounds.width * ratio));
    canvas.height = Math.max(1, Math.round(bounds.height * ratio));
    const context = canvas.getContext("2d");
    if (!context) return null;
    context.setTransform(1, 0, 0, 1, 0, 0);
    context.scale(ratio, ratio);
    const width = bounds.width;
    const height = bounds.height;
    const plot = { left: 29, right: width - 30, top: 10, bottom: height - 24 };
    if (plot.right <= plot.left || plot.bottom <= plot.top) return null;
    const start = now - 600;
    const model = chartModel(history, start, now);
    const { points, maxTemperature, maxRate } = model;
    const x = (timestamp) => plot.left + (timestamp - start) / 600 * (plot.right - plot.left);
    const y = (value, maximum) => plot.bottom - value / maximum * (plot.bottom - plot.top);
    context.font = "9px system-ui, sans-serif";
    context.fillStyle = colors.muted;
    context.lineWidth = 1;
    [0, 60, 120].forEach((hz) => {
      const py = y(hz, maxRate);
      context.strokeStyle = colors.line;
      context.beginPath(); context.moveTo(plot.left, py); context.lineTo(plot.right, py); context.stroke();
      context.textAlign = "right"; context.fillText(String(hz), plot.left - 6, py + 3);
    });
    context.textAlign = "left";
    [0, maxTemperature / 2, maxTemperature].forEach((temp) => context.fillText(String(temp), plot.right + 7, y(temp, maxTemperature) + 3));
    [[start, "−10 min", "left"], [start + 300, "−5 min", "center"], [now, "Now", "right"]].forEach(([timestamp, label, align]) => {
      context.textAlign = align; context.fillText(label, x(timestamp), height - 5);
    });
    context.save();
    context.beginPath(); context.rect(plot.left, plot.top, plot.right - plot.left, plot.bottom - plot.top); context.clip();
    [["hz", maxRate, colors.accent, 1.8], ["game_fps", maxRate, colors.game, 1.3], ["capture_fps", maxRate, colors.capture, 1.3],
     ["skin_c", maxTemperature, colors.skin, 1.3], ["battery_c", maxTemperature, colors.battery, 1.3],
     ["cpu_c", maxTemperature, colors.cpu, 1.3], ["gpu_c", maxTemperature, colors.gpu, 1.3]].forEach(([key, maximum, shade, lineWidth]) => {
      context.strokeStyle = shade; context.lineWidth = lineWidth; context.fillStyle = shade;
      for (const segment of seriesSegments(points, key, maximum, x, y, 5)) {
        if (segment.length === 1) {
          // A single sample is a dot, never a line stretched across the plot.
          context.beginPath(); context.arc(segment[0].x, segment[0].y, 2.1, 0, 2 * Math.PI); context.fill();
          continue;
        }
        context.beginPath();
        context.moveTo(segment[0].x, segment[0].y);
        for (let index = 1; index < segment.length; index += 1) context.lineTo(segment[index].x, segment[index].y);
        context.stroke();
      }
      const last = [...points].reverse().find((point) => finite(point[key]));
      if (last) { context.beginPath(); context.arc(x(last.timestamp), y(last[key], maximum), 2.1, 0, 2 * Math.PI); context.fill(); }
    });
    context.restore();
    return model;
  }

  const api = { chartModel, seriesSegments, drawChart };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  root.KeepHzChart = api;
})(typeof globalThis !== "undefined" ? globalThis : window);
