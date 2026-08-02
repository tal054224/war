import { memo } from 'react';
import { useSimControls } from '../hooks/useSimControls';
import FeatureToggles from './FeatureToggles';

const STATUS_LABELS = {
  paused: 'Paused',
  running: 'Running',
  finished: 'Finished',
};

function SimControls({
  gameState,
  connected,
  onAdvanceTick,
  onStartSimulation,
  onStopSimulation,
  featureFlags,
  onFeatureFlagsChange,
}) {
  const { control, start, stop, step, setInterval } = useSimControls({
    status: gameState?.status,
    connected,
    api: {
      startSimulation: (interval) => onStartSimulation(interval, featureFlags),
      stopSimulation: onStopSimulation,
      advanceTick: () => onAdvanceTick(featureFlags),
    },
  });

  const status = control.status;
  const isRunning = status === 'running';
  const isFinished = status === 'finished';
  const isStepping = control.pending === 'step';

  const handleStep = () => {
    if (isStepping || isFinished) return;
    step();
  };

  const handleStart = () => {
    if (isFinished) return;
    start(control.interval);
  };

  const handleStop = () => {
    stop();
  };

  return (
    <div className="sim-controls">
      {/* Status indicator */}
      <div className={`sim-status ${status}`}>
        <span className={`sim-status-dot ${status}`} />
        <span className="sim-status-label">{STATUS_LABELS[status] || status}</span>
      </div>

      {/* Divider */}
      <div className="sim-controls-divider" />

      {/* Feature toggles — visible when not running/finished */}
      {featureFlags && onFeatureFlagsChange && (
        <FeatureToggles
          flags={featureFlags}
          onChange={onFeatureFlagsChange}
          disabled={isRunning || isFinished}
        />
      )}

      {featureFlags && <div className="sim-controls-divider" />}

      {/* Speed selector */}
      <div className="sim-speed-control">
        <label className="sim-speed-label" htmlFor="tick-speed">Interval</label>
        <select
          id="tick-speed"
          className="sim-speed-select"
          value={control.interval}
          onChange={(e) => setInterval(Number(e.target.value))}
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
              disabled={isStepping || isFinished}
              title="Advance one tick"
            >
              {isStepping ? (
                <span className="sim-btn-spinner" />
              ) : (
                <>⏭ Step</>
              )}
            </button>
            <button
              className="sim-btn sim-btn-start"
              onClick={handleStart}
              disabled={isFinished}
              title="Start auto-advance"
            >
              ▶ Start
            </button>
          </>
        ) : (
          <button
            className="sim-btn sim-btn-stop"
            onClick={handleStop}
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
