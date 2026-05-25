import { memo } from 'react';

const TERRAIN_ICONS = {
  urban: '🏙️',
  plains: '🌾',
  hills: '⛰️',
  mountains: '🏔️',
  forest: '🌲',
  desert: '🏜️',
  swamp: '🌿',
};

const TERRAIN_DESCRIPTIONS = {
  urban: 'Dense urban environment. Favors defensive operations and ambush tactics.',
  plains: 'Open flat terrain. Ideal for armored maneuvers and rapid movement.',
  hills: 'Elevated rolling terrain. Provides observation advantage and moderate cover.',
  mountains: 'Rugged mountainous terrain. Severely restricts movement, strong defensive bonus.',
  forest: 'Dense woodland. Conceals troop movements, limits armored effectiveness.',
  desert: 'Arid wasteland. No natural cover, extreme conditions reduce effectiveness.',
  swamp: 'Marshy wetlands. Severely hampers movement, impassable for heavy armor.',
};

const UNIT_ICONS = {
  infantry: '🎖️',
  armor: '🛡️',
  artillery: '💣',
};

const UNIT_TYPE_LABELS = {
  infantry: 'Infantry',
  armor: 'Armored',
  artillery: 'Artillery',
};

const HoverHelper = memo(({ text, position = 'top-left' }) => (
  <span className="info-tooltip-container">
    <span className="info-icon">i</span>
    <span className={`info-tooltip-text ${position}`}>{text}</span>
  </span>
));

function SectorDetail({ sector, connections, allSectors, onClose }) {
  if (!sector) return null;

  const {
    name,
    sector_id,
    terrain_type,
    strategic_value,
    controlling_faction_id,
    units = [],
    isCapital,
  } = sector;

  const factionLabel = controlling_faction_id === 'blue_team' ? 'Blue Team'
    : controlling_faction_id === 'red_team' ? 'Red Team'
    : 'Contested';

  const factionClass = controlling_faction_id || 'contested';
  const terrainIcon = TERRAIN_ICONS[terrain_type] || '📍';
  const terrainDesc = TERRAIN_DESCRIPTIONS[terrain_type] || '';
  const maxStars = 5;

  // Find connected sectors
  const connectedSectors = connections
    .filter(c => c.sector_a_id === sector_id || c.sector_b_id === sector_id)
    .map(c => {
      const otherId = c.sector_a_id === sector_id ? c.sector_b_id : c.sector_a_id;
      const otherSector = allSectors.find(s => s.sector_id === otherId);
      return {
        ...c,
        otherSector,
        otherId,
      };
    });

  return (
    <div className={`sector-detail-sidebar open`}>
      {/* Close Button */}
      <button className="sidebar-close" onClick={onClose} aria-label="Close detail panel">
        ✕
      </button>

      {/* Header */}
      <div className={`sidebar-header ${factionClass}`}>
        <div className="sidebar-terrain-icon">{terrainIcon}</div>
        <div className="sidebar-header-text">
          <h2 className="sidebar-title">{name}</h2>
          <span className="sidebar-subtitle">
            {sector_id}
            <HoverHelper text="Unique coordinate node identifier used by the military network." position="bottom-left" />
          </span>
        </div>
        {isCapital && <span className="capital-badge">★ CAPITAL</span>}
      </div>

      {/* Status Bar */}
      <div className={`sidebar-status-bar ${factionClass}`}>
        <div className="status-bar-item">
          <span className="status-bar-label">
            Control
            <HoverHelper text="Faction currently occupying and governing this territory. Contested areas are hot conflict zones." position="top-left" />
          </span>
          <span className={`status-bar-value ${factionClass}`}>{factionLabel}</span>
        </div>
        <div className="status-bar-item">
          <span className="status-bar-label">
            Strategic Value
            <HoverHelper text="Visual indicator of sector importance. High-value sectors grant higher passive resources." position="top-right" />
          </span>
          <div className="strategic-value">
            {Array.from({ length: maxStars }, (_, i) => (
              <span key={i} className={`star ${i < strategic_value ? '' : 'empty'}`}>★</span>
            ))}
          </div>
        </div>
      </div>

      {/* Terrain Info */}
      <div className="sidebar-section">
        <div className="sidebar-section-title">
          Terrain Intelligence
          <HoverHelper text="Spatially mapped physical attributes. Influences traveling times, defenses, and tactical positioning." position="top-left" />
        </div>
        <div className="terrain-info-card">
          <div className="terrain-info-header">
            <span className="terrain-info-icon">{terrainIcon}</span>
            <span className="terrain-info-type">{terrain_type}</span>
          </div>
          <p className="terrain-info-desc">{terrainDesc}</p>
        </div>
      </div>

      {/* Units Stationed */}
      <div className="sidebar-section">
        <div className="sidebar-section-title">
          Stationed Forces
          <span className="section-count">{units.length}</span>
          <HoverHelper text="All infantry, armored, and artillery divisions holding defensive ground in this sector." position="top-left" />
        </div>
        {units.length === 0 ? (
          <div className="sidebar-empty">No forces stationed</div>
        ) : (
          <div className="sidebar-unit-list">
            {units.map((unit) => (
              <div key={unit.unit_id} className={`sidebar-unit-card ${unit.faction_id}`}>
                <div className="sidebar-unit-header">
                  <span className="unit-icon">{UNIT_ICONS[unit.unit_type] || '⚔️'}</span>
                  <div className="sidebar-unit-info">
                    <span className="sidebar-unit-name">{unit.name}</span>
                    <span className="sidebar-unit-type">{UNIT_TYPE_LABELS[unit.unit_type] || unit.unit_type}</span>
                  </div>
                </div>
                <div className="sidebar-unit-stats">
                  <div className="sidebar-unit-stat">
                    <span className="sidebar-unit-stat-label">
                      Effectiveness
                      <HoverHelper text="Unit structural health, combat supplies, and morale (0-100%). Critical at lower values." position="top-left" />
                    </span>
                    <div className="effectiveness-bar-container">
                      <div
                        className={`effectiveness-bar ${unit.combat_effectiveness > 60 ? 'high' : unit.combat_effectiveness > 30 ? 'mid' : 'low'}`}
                        style={{ width: `${unit.combat_effectiveness}%` }}
                      />
                    </div>
                    <span className="sidebar-unit-stat-value">{unit.combat_effectiveness}%</span>
                  </div>
                  <div className="sidebar-unit-stat">
                    <span className="sidebar-unit-stat-label">
                      Status
                      <HoverHelper text="Current operation posture (e.g. idle, marching, engaging hostiles)." position="top-right" />
                    </span>
                    <span className={`status-tag ${unit.status}`}>{unit.status}</span>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Connected Sectors */}
      <div className="sidebar-section">
        <div className="sidebar-section-title">
          Adjacent Sectors
          <span className="section-count">{connectedSectors.length}</span>
          <HoverHelper text="Directly linked combat nodes. Travel times represent rounds needed to transition between them." position="top-left" />
        </div>
        <div className="sidebar-connections-list">
          {connectedSectors.map((conn, idx) => {
            const other = conn.otherSector;
            if (!other) return null;
            const otherFaction = other.controlling_faction_id || 'contested';
            const otherTerrainIcon = TERRAIN_ICONS[other.terrain_type] || '📍';
            return (
              <div key={idx} className={`sidebar-connection-card ${otherFaction}`}>
                <div className="connection-left">
                  <span className="connection-terrain-icon">{otherTerrainIcon}</span>
                  <div className="connection-info">
                    <span className="connection-name">{other.name}</span>
                    <span className="connection-faction">{
                      otherFaction === 'blue_team' ? 'Blue' :
                      otherFaction === 'red_team' ? 'Red' : 'Contested'
                    }</span>
                  </div>
                </div>
                <div className="connection-travel">
                  <span className="connection-travel-value">{conn.travel_time_ticks}</span>
                  <span className="connection-travel-label">ticks</span>
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Coordinates */}
      <div className="sidebar-section sidebar-coords">
        <span className="coords-label">
          Grid Reference
          <HoverHelper text="Visual map coordinates defined within the simulation spatial coordinate database." position="top-left" />
        </span>
        <span className="coords-value">({sector.pos_x}, {sector.pos_y})</span>
      </div>
    </div>
  );
}


export default memo(SectorDetail);
