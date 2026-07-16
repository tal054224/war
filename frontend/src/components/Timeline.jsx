/**
 * Timeline — scrubbable control over the unified event stream.
 *
 * Pure reader of the time-travel store's `timeline` bundle. Scrubbing drives the
 * store's scrub position (which every panel derives from); at the live edge it
 * shows a "● LIVE" pill, and once pinned in the past it offers "jump to latest".
 */
export default function Timeline({ timeline }) {
  const { eventCount, scrub, isLive, scrubTo, jumpToLatest } = timeline;

  if (eventCount === 0) {
    return (
      <div className="timeline timeline--empty">
        <span className="timeline-live">● LIVE</span>
        <span className="timeline-hint">Waiting for events…</span>
      </div>
    );
  }

  const position = scrub === null ? eventCount : scrub;

  return (
    <div className="timeline">
      <input
        type="range"
        className="timeline-range"
        min={0}
        max={eventCount}
        value={position}
        onChange={(e) => {
          const next = Number(e.target.value);
          if (next >= eventCount) {
            jumpToLatest();
          } else {
            scrubTo(next);
          }
        }}
      />
      <div className="timeline-meta">
        <span className="timeline-position">
          Event {position} / {eventCount}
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
