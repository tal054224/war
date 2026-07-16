/**
 * Timeline — scrubbable, replayable control over the unified event stream.
 *
 * Pure reader of the time-travel store's `timeline` bundle. Scrubbing by tick
 * drives the store's scrub position (which every panel derives from). Replay
 * controls (play/pause, speed, step ±1 tick) walk the war tick-by-tick, with
 * events animating within a tick. At the live edge it shows a "● LIVE" pill;
 * once pinned in the past it offers "jump to latest".
 */
const SPEEDS = [0.5, 1, 2, 4];

export default function Timeline({ timeline }) {
  const {
    eventCount,
    isLive,
    currentTick,
    firstTick,
    lastTick,
    playing,
    speed,
    scrubToTick,
    stepTick,
    togglePlay,
    setSpeed,
    jumpToLatest,
  } = timeline;

  if (eventCount === 0) {
    return (
      <div className="timeline timeline--empty">
        <span className="timeline-live">● LIVE</span>
        <span className="timeline-hint">Waiting for events…</span>
      </div>
    );
  }

  return (
    <div className="timeline">
      <div className="timeline-controls">
        <button
          className="timeline-btn"
          onClick={() => stepTick(-1)}
          disabled={currentTick <= firstTick}
          title="Step back one tick"
        >
          ⏮
        </button>
        <button
          className="timeline-btn timeline-play"
          onClick={togglePlay}
          disabled={isLive}
          title={playing ? 'Pause replay' : 'Play replay'}
        >
          {playing ? '⏸' : '▶'}
        </button>
        <button
          className="timeline-btn"
          onClick={() => stepTick(1)}
          disabled={isLive}
          title="Step forward one tick"
        >
          ⏭
        </button>
        <select
          className="timeline-speed"
          value={speed}
          onChange={(e) => setSpeed(Number(e.target.value))}
          title="Replay speed"
        >
          {SPEEDS.map((s) => (
            <option key={s} value={s}>
              {s}×
            </option>
          ))}
        </select>
      </div>

      <input
        type="range"
        className="timeline-range"
        min={firstTick}
        max={lastTick}
        value={currentTick}
        onChange={(e) => {
          const next = Number(e.target.value);
          if (next >= lastTick) {
            jumpToLatest();
          } else {
            scrubToTick(next);
          }
        }}
      />

      <div className="timeline-meta">
        <span className="timeline-position">
          Day {currentTick} / {lastTick}
        </span>
        {isLive ? (
          <span className="timeline-live">● LIVE</span>
        ) : (
          <button className="timeline-jump" onClick={jumpToLatest}>
            ● LIVE — jump to latest
          </button>
        )}
      </div>
    </div>
  );
}
