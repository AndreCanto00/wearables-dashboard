import React, { useEffect, useRef, useState } from "react";

const margin = { top: 14, right: 12, bottom: 26, left: 38 };

export function niceTicks(low, high, count = 4) {
  const rough = (high - low || 1) / count;
  const power = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 2.5, 5, 10].map((factor) => factor * power).find((size) => size >= rough);
  const ticks = [];
  for (let index = Math.floor(low / step + 1e-9); (index - 1) * step < high - 1e-9; index += 1) {
    ticks.push(Number((index * step).toFixed(6)));
  }
  return ticks.length > 1 ? ticks : [...ticks, Number((ticks[0] + step).toFixed(6))];
}

/** Split a series at missing values, so that a gap is never drawn as a line. */
export function segments(points) {
  const result = [[]];
  for (const point of points) {
    if (point) result.at(-1).push(point);
    else if (result.at(-1).length) result.push([]);
  }
  return result.filter((segment) => segment.length);
}

function useWidth(fallback = 360) {
  const element = useRef(null);
  const [width, setWidth] = useState(fallback);
  useEffect(() => {
    if (!element.current || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(([entry]) => {
      if (entry.contentRect.width) setWidth(entry.contentRect.width);
    });
    observer.observe(element.current);
    return () => observer.disconnect();
  }, []);
  return [element, width];
}

const topRounded = (x, y, width, height) => {
  const radius = Math.min(4, width / 2, height);
  return `M${x} ${y + height}V${y + radius}q0 ${-radius} ${radius} ${-radius}H${x + width - radius}q${radius} 0 ${radius} ${radius}V${y + height}Z`;
};

/**
 * One chart with a single value axis.
 *
 * labels: [{ short, full, key }] for each position.
 * series: [{ name, type: "bar" | "line", color, values, format, dots, endLabel }]; bars are stacked.
 * names replaces the series name at single points; a label note explains a point in the tooltip.
 * An optional series is left out of the tooltip where it has no value.
 * Without dots, only the last point has a marker. endLabel writes its value.
 * band: { name, color, low, high, format } draws a range.
 * reference: { label, value } draws a dashed line.
 */
export function Chart({ title, labels, series, band, reference, tick = String, height = 210, fromZero = false,
  labelEvery, selectedKey, onSelect }) {
  const [frame, width] = useWidth();
  const [active, setActive] = useState(null);
  const bars = series.filter(({ type }) => type === "bar");
  const lines = series.filter(({ type }) => type === "line");
  const stacked = labels.map((_, index) => bars.reduce((sum, { values }) => sum + (values[index] ?? 0), 0));
  const known = [...(bars.length ? stacked : []), ...lines.flatMap(({ values }) => values),
    ...(band ? [...band.low, ...band.high] : []), reference?.value].filter((value) => value != null);
  const measured = series.some(({ values }) => values.some((value) => value != null));
  const zero = fromZero || bars.length > 0;
  const ticks = niceTicks(zero ? 0 : Math.min(...known), Math.max(...known));
  const inner = { width: Math.max(width - margin.left - margin.right, 40), height: height - margin.top - margin.bottom };
  const slot = inner.width / labels.length;
  const x = (index) => margin.left + slot * (index + 0.5);
  const y = (value) => margin.top + inner.height * (1 - (value - ticks[0]) / (ticks.at(-1) - ticks[0]));
  const every = labelEvery ?? Math.max(1, Math.ceil(44 / slot));
  const barWidth = Math.min(24, slot * 0.62);
  const place = (values) => values.map((value, index) => value == null ? null : { x: x(index), y: y(value), index });

  const readout = (index) => [
    ...series.filter(({ values, optional }) => values[index] != null || !optional).map(({ name, names, color, values, format }) => ({ name: names?.[index] ?? name, color, text: values[index] == null ? "No data" : format(values[index]) })),
    ...(band && band.low[index] != null ? [{ name: band.name, color: band.color, text: `${band.format(band.low[index])} – ${band.format(band.high[index])}` }] : []),
    ...(reference ? [{ name: reference.label, text: reference.text, dashed: true }] : []),
  ];
  const summary = labels.map(({ full }, index) =>
    `${full}: ${series.map(({ name, names, values, format }) => `${names?.[index] ?? name} ${values[index] == null ? "no data" : format(values[index])}`).join(", ")}`).join("; ");

  function move(event) {
    const box = event.currentTarget.getBoundingClientRect();
    setActive(Math.max(0, Math.min(labels.length - 1, Math.floor((event.clientX - box.left - margin.left) / slot))));
  }
  function onKeyDown(event) {
    const step = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (step) {
      event.preventDefault();
      setActive((index) => Math.max(0, Math.min(labels.length - 1, (index ?? labels.length) + step)));
    } else if (event.key === "Escape") setActive(null);
    else if ((event.key === "Enter" || event.key === " ") && onSelect && active !== null) {
      event.preventDefault();
      onSelect(labels[active].key);
    }
  }

  if (!measured) return <p className="chart-empty" ref={frame}>No data in this period</p>;
  return (
    <div className={onSelect ? "chart is-clickable" : "chart"} ref={frame} tabIndex={0} role="group" aria-label={`${title}. Use the arrow keys to read values.`}
      onPointerMove={move} onPointerDown={move} onPointerLeave={() => setActive(null)} onBlur={() => setActive(null)} onKeyDown={onKeyDown}
      onClick={() => onSelect && active !== null && onSelect(labels[active].key)}>
      <svg width={width} height={height} role="img" aria-label={`${title}. ${summary}`}>
        {ticks.map((value) => (
          <g key={value}>
            <line className={value === 0 ? "chart-baseline" : "chart-grid"} x1={margin.left} x2={width - margin.right} y1={y(value)} y2={y(value)} />
            <text className="chart-tick" x={margin.left - 8} y={y(value) + 4} textAnchor="end">{tick(value)}</text>
          </g>
        ))}
        {labels.map(({ short, key }, index) => (labels.length - 1 - index) % every === 0 && (
          <text key={key} className={key === selectedKey ? "chart-tick is-selected" : "chart-tick"} x={x(index)} y={height - 7} textAnchor="middle">{short}</text>
        ))}
        {band && segments(band.low.map((low, index) => low == null ? null : index)
          .map((index) => index === null ? null : { index })).map((part) => (
          part.length > 1 ? (
            <path key={part[0].index} className="chart-band" fill={band.color}
              d={`M${part.map(({ index }) => `${x(index)} ${y(band.high[index])}`).join("L")}L${[...part].reverse().map(({ index }) => `${x(index)} ${y(band.low[index])}`).join("L")}Z`} />
          ) : (
            <rect key={part[0].index} className="chart-band" fill={band.color} x={x(part[0].index) - slot / 4} width={slot / 2}
              y={y(band.high[part[0].index])} height={y(band.low[part[0].index]) - y(band.high[part[0].index])} />
          )
        ))}
        {active !== null && <line className="chart-crosshair" x1={x(active)} x2={x(active)} y1={margin.top} y2={margin.top + inner.height} />}
        {labels.map(({ key }, index) => {
          let base = 0;
          const present = bars.filter(({ values }) => values[index] > 0);
          return present.map(({ name, color, values }, layer) => {
            const from = base;
            base += values[index];
            const gap = layer ? 2 : 0;
            const size = y(from) - y(base) - gap;
            const box = [x(index) - barWidth / 2, y(base), barWidth, Math.max(size, 1)];
            const dim = selectedKey && key !== selectedKey && active !== index;
            return layer === present.length - 1
              ? <path key={`${key}-${name}`} d={topRounded(...box)} fill={color} opacity={dim ? 0.45 : 1} />
              : <rect key={`${key}-${name}`} x={box[0]} y={box[1]} width={box[2]} height={box[3]} fill={color} opacity={dim ? 0.45 : 1} />;
          });
        })}
        {reference && <line className="chart-reference" x1={margin.left} x2={width - margin.right} y1={y(reference.value)} y2={y(reference.value)} />}
        {lines.map(({ name, color, values, format, dots = true, endLabel }) => (
          <g key={name}>
            {segments(place(values)).map((part) => part.length > 1 && (
              <polyline key={part[0].index} className="chart-line" stroke={color} points={part.map((point) => `${point.x},${point.y}`).join(" ")} />
            ))}
            {place(values).map((point) => point && (dots || point.index === active || point.index === labels.length - 1) && (
              <circle key={point.index} className="chart-dot" fill={color} cx={point.x} cy={point.y}
                r={point.index === active || labels[point.index].key === selectedKey || !dots ? 6 : 4} />
            ))}
            {endLabel && place(values).at(-1) && (
              <text className="chart-end-label" x={x(labels.length - 1)} y={y(values.at(-1)) - 13} textAnchor="middle">{format(values.at(-1))}</text>
            )}
          </g>
        ))}
      </svg>
      {active !== null && (
        <div className="chart-tooltip" role="status" style={{ left: Math.max(92, Math.min(width - 92, x(active))) }}>
          <p>{labels[active].full}</p>
          {readout(active).map(({ name, color, text, dashed }) => (
            <div key={name}><span className={dashed ? "line-key is-dashed" : "line-key"} style={color && { background: color }} />
              <strong>{text}</strong><span>{name}</span></div>
          ))}
          {labels[active].note && <p className="chart-note">{labels[active].note}</p>}
        </div>
      )}
    </div>
  );
}

export function Legend({ items }) {
  return (
    <ul className="legend">{items.map(({ name, color, kind = "bar" }) => (
      <li key={name}><span className={`legend-key ${kind}`} style={kind === "reference" ? undefined : { background: color }} />{name}</li>
    ))}</ul>
  );
}

export function Sparkline({ values, color }) {
  const known = values.filter((value) => value != null);
  if (known.length < 2) return <svg className="sparkline" viewBox="0 0 120 32" aria-hidden="true" />;
  const low = Math.min(...known);
  const span = Math.max(...known) - low || 1;
  const points = values.map((value, index) => value == null ? null
    : { x: 5 + index * 110 / (values.length - 1), y: 27 - (value - low) / span * 22 });
  const last = points.findLast(Boolean);
  return (
    <svg className="sparkline" viewBox="0 0 120 32" aria-hidden="true">
      {segments(points).map((part) => <polyline key={part[0].x} points={part.map(({ x, y }) => `${x},${y}`).join(" ")} />)}
      <circle cx={last.x} cy={last.y} r="4" fill={color} />
    </svg>
  );
}
