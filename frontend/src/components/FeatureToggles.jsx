import { memo } from 'react';

const FEATURES = [
  {
    key: 'enable_press',
    label: '🗞️ Press',
    title: 'Enable press agents — blue (independent/critical) and red (state-aligned)',
  },
  {
    key: 'enable_intel_officer',
    label: '🔭 Intel Officer',
    title: 'Enable intel officers — randomized collection, consult pull, priority push',
  },
  {
    key: 'enable_common_people',
    label: '👥 Common People',
    title: 'Enable common-people agents — public mood feeds national morale each tick',
  },
  {
    key: 'enable_diplomacy',
    label: '🤝 Diplomacy',
    title: 'Enable PM-to-PM diplomacy — consent handshake + bounded conversation (non-binding)',
  },
];

/**
 * FeatureToggles — per-simulation on/off switches for the PRD-15 agent features.
 * Shown when the simulation is not actively running; disabled once running.
 */
function FeatureToggles({ flags, onChange, disabled = false }) {
  return (
    <div className="feature-toggles">
      <span className="feature-toggles-label">Features:</span>
      {FEATURES.map(({ key, label, title }) => (
        <label
          key={key}
          className={`feature-toggle ${flags[key] ? 'on' : 'off'}${disabled ? ' disabled' : ''}`}
          title={title}
        >
          <input
            type="checkbox"
            checked={!!flags[key]}
            onChange={(e) => onChange({ ...flags, [key]: e.target.checked })}
            disabled={disabled}
          />
          {label}
        </label>
      ))}
    </div>
  );
}

export default memo(FeatureToggles);
