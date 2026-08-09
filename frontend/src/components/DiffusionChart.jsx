import { memo } from 'react';

/**
 * DiffusionChart — a dependency-free inline-SVG line chart of information
 * awareness over ticks. Three lines: overall (white), blue faction, red faction.
 * `series` comes from `deriveDiffusionSeries` (fractions in [0, 1]).
 */
function DiffusionChart({ series }) {
  if (!series?.hasData) {
    return <div className="diffusion-empty">No trace yet — enter a signal and press Trace.</div>;
  }

  const { points, maxTick } = series;
  const W = 100;
  const H = 60;
  const x = (tick) => (maxTick > 0 ? (tick / maxTick) * W : 0);
  const y = (frac) => H - Math.max(0, Math.min(1, frac)) * H;

  const line = (key) => points.map((p) => `${x(p.tick).toFixed(2)},${y(p[key]).toFixed(2)}`).join(' ');

  return (
    <div className="diffusion-chart">
      <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" className="diffusion-svg">
        {/* gridlines at 0/50/100% */}
        {[0, 0.5, 1].map((f) => (
          <line key={f} x1="0" x2={W} y1={y(f)} y2={y(f)} className="diffusion-gridline" />
        ))}
        <polyline className="diffusion-line-overall" points={line('overall')} />
        <polyline className="diffusion-line-blue" points={line('blue')} />
        <polyline className="diffusion-line-red" points={line('red')} />
      </svg>
      <div className="diffusion-yaxis">
        <span>100%</span>
        <span>50%</span>
        <span>0%</span>
      </div>
      <div className="diffusion-legend">
        <span className="diffusion-legend-item"><i className="swatch-overall" /> Overall</span>
        <span className="diffusion-legend-item"><i className="swatch-blue" /> Blue</span>
        <span className="diffusion-legend-item"><i className="swatch-red" /> Red</span>
        <span className="diffusion-legend-axis">Day 0 → {maxTick}</span>
      </div>
    </div>
  );
}

export default memo(DiffusionChart);
