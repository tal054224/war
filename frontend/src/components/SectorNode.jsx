import { memo } from 'react';
import { Handle, Position } from '@xyflow/react';

const TERRAIN_ICONS = {
  urban: '🏙️',
  plains: '🌾',
  hills: '⛰️',
  mountains: '🏔️',
  forest: '🌲',
  desert: '🏜️',
  swamp: '🌿',
};

const UNIT_ICONS = {
  infantry: '🎖️',
  armor: '🛡️',
  artillery: '💣',
};

function SectorNode({ data }) {
  const {
    name,
    terrain_type,
    strategic_value,
    controlling_faction_id,
    units = [],
    isCapital,
    inCombat = false,
  } = data;

  const factionClass = controlling_faction_id || 'contested';
  const capitalClass = isCapital ? 'capital' : '';
  const combatClass = inCombat ? 'in-combat' : '';
  const terrainIcon = TERRAIN_ICONS[terrain_type] || '📍';
  const maxStars = 5;

  return (
    <div className={`sector-node ${factionClass} ${capitalClass} ${combatClass}`}>
      <Handle type="target" position={Position.Left} />
      <Handle type="source" position={Position.Right} />
      <Handle type="target" position={Position.Top} />
      <Handle type="source" position={Position.Bottom} />

      {inCombat && <div className="sector-combat-badge">⚔️ Combat</div>}

      {/* Header */}
      <div className="sector-header">
        <span className="terrain-icon">{terrainIcon}</span>
        <span className="sector-name">{name}</span>
      </div>

      {/* Body */}
      <div className="sector-body">
        <span className="terrain-tag">{terrain_type}</span>
        <div className="strategic-value">
          {Array.from({ length: maxStars }, (_, i) => (
            <span key={i} className={`star ${i < strategic_value ? '' : 'empty'}`}>
              ★
            </span>
          ))}
        </div>
      </div>

      {/* Units */}
      {units.length > 0 && (
        <div className="sector-units">
          {units.map((unit) => (
            <div key={unit.unit_id} className={`unit-badge ${unit.faction_id}`}>
              <span className="unit-icon">{UNIT_ICONS[unit.unit_type] || '⚔️'}</span>
              <span>{unit.name.replace(/^(Blue|Red)\s/, '').replace(/Division|Brigade/, '').trim()}</span>
              <span className="unit-effectiveness">{unit.combat_effectiveness}%</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export default memo(SectorNode);
