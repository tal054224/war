import { memo, useState, useCallback } from 'react';

const STATUS_LABELS = {
  paused: 'Paused',
  running: 'Running',
  finished: 'Finished',
};

function SimControls({
  gameState,
  onAdvanceTick,
  onStartSimulation,
  onStopSimulation,
}) {
  const [loading, setLoading] = useState(false);
  const [tickSpeed, setTickSpeed] = useState(30);

  const status = gameState?.status || 'paused';
  const isRunning = status === 'running';
  const isFinished = status === 'finished';

  const handleStep = useCallback(async () => {
    if (loading || isFinished) return;
    setLoading(true);
    await onAdvanceTick();
    setLoading(false);
  }, [loading, isFinished, onAdvanceTick]);

  const handleStart = useCallback(async () => {
    if (loading || isFinished) return;
    setLoading(true);
    await onStartSimulation(tickSpeed);
    setLoading(false);
  }, [loading, isFinished, tickSpeed, onStartSimulation]);

  const handleStop = useCallback(async () => {
    if (loading) return;
    setLoading(true);
    await onStopSimulation();
    setLoading(false);
  }, [loading, onStopSimulation]);

  return (
    <div className="sim-controls">
      {/* Status indicator */}
      <div className={`sim-status ${status}`}>
        <span className={`sim-status-dot ${status}`} />
        <span className="sim-status-label">{STATUS_LABELS[status] || status}</span>
      </div>

      {/* Divider */}
      <div className="sim-controls-divider" />

      {/* Speed selector */}
      <div className="sim-speed-control">
        <label className="sim-speed-label" htmlFor="tick-speed">Interval</label>
        <select
          id="tick-speed"
          className="sim-speed-select"
          value={tickSpeed}
          onChange={(e) => setTickSpeed(Number(e.target.value))}
          disabled={isRunning || isFinished}
        >
          <option value={10}>10s</option>
          <option value={30}>30s</option>
          <option value={60}>60s</option>
          <option value={120}>2m</option>
        </select>
      </div>

      {/* Action buttons */}
      <div className="sim-buttons">
        {!isRunning ? (
          <>
            <button
              className="sim-btn sim-btn-step"
              onClick={handleStep}
              disabled={loading || isFinished}
              title="Advance one tick"
            >
              {loading ? (
                <span className="sim-btn-spinner" />
              ) : (
                <>⏭ Step</>
              )}
            </button>
            <button
              className="sim-btn sim-btn-start"
              onClick={handleStart}
              disabled={loading || isFinished}
              title="Start auto-advance"
            >
              ▶ Start
            </button>
          </>
        ) : (
          <button
            className="sim-btn sim-btn-stop"
            onClick={handleStop}
            disabled={loading}
            title="Pause simulation"
          >
            ⏸ Pause
          </button>
        )}
      </div>
    </div>
  );
}

export default memo(SimControls);
