import { useMemo, useCallback, useState } from 'react';
import {
  ReactFlow,
  Background,
  Controls,
  MiniMap,
  useNodesState,
  useEdgesState,
} from '@xyflow/react';
import '@xyflow/react/dist/style.css';

import SectorNode from './SectorNode';
import SectorDetail from './SectorDetail';

// Custom node types registration
const nodeTypes = {
  sector: SectorNode,
};

function buildNodesAndEdges(gameState) {
  if (!gameState) return { nodes: [], edges: [] };

  const { sectors, connections, units, combats = [], tick } = gameState;

  // Group units by sector
  const unitsBySector = {};
  for (const unit of units) {
    if (!unitsBySector[unit.current_sector_id]) {
      unitsBySector[unit.current_sector_id] = [];
    }
    unitsBySector[unit.current_sector_id].push(unit);
  }

  // Sectors with a combat_result Event at the currently-derived tick light up,
  // so battles are legible on the map as their Events arrive.
  const combatSectors = new Set(
    combats.filter((c) => c.tick === tick).map((c) => c.sector_id)
  );

  // Build nodes — positions come from the DB (pos_x, pos_y)
  const nodes = sectors.map((sector) => {
    return {
      id: sector.sector_id,
      type: 'sector',
      position: { x: sector.pos_x * 1.3, y: sector.pos_y * 1.3 },
      data: {
        ...sector,
        units: unitsBySector[sector.sector_id] || [],
        isCapital: sector.is_capital,
        inCombat: combatSectors.has(sector.sector_id),
      },
    };
  });

  // Build edges
  const edges = connections.map((conn, idx) => {
    const isContested =
      conn.sector_a_id.startsWith('contested') ||
      conn.sector_b_id.startsWith('contested') ||
      conn.sector_a_id.startsWith('no_mans_land') ||
      conn.sector_b_id.startsWith('no_mans_land');

    // Determine edge color based on which factions are involved
    const aFaction = conn.sector_a_id.startsWith('blue') ? 'blue' :
                     conn.sector_a_id.startsWith('red') ? 'red' : 'neutral';
    const bFaction = conn.sector_b_id.startsWith('blue') ? 'blue' :
                     conn.sector_b_id.startsWith('red') ? 'red' : 'neutral';

    let strokeColor = 'rgba(148, 163, 184, 0.15)';
    if (aFaction === 'blue' && bFaction === 'blue') {
      strokeColor = 'rgba(59, 130, 246, 0.25)';
    } else if (aFaction === 'red' && bFaction === 'red') {
      strokeColor = 'rgba(239, 68, 68, 0.25)';
    } else if (isContested) {
      strokeColor = 'rgba(245, 158, 11, 0.25)';
    }

    return {
      id: `edge-${idx}`,
      source: conn.sector_a_id,
      target: conn.sector_b_id,
      animated: isContested,
      label: `${conn.travel_time_ticks}t`,
      labelStyle: {
        fontFamily: 'Rajdhani, sans-serif',
        fontSize: 10,
        fontWeight: 600,
        fill: 'rgba(148, 163, 184, 0.5)',
      },
      labelBgStyle: {
        fill: 'rgba(10, 14, 23, 0.8)',
        rx: 4,
        ry: 4,
      },
      labelBgPadding: [4, 2],
      style: {
        stroke: strokeColor,
        strokeWidth: isContested ? 2 : 1.5,
      },
    };
  });

  return { nodes, edges };
}

// MiniMap node color
function miniMapNodeColor(node) {
  const faction = node.data?.controlling_faction_id;
  if (faction === 'blue_team') return 'rgba(59, 130, 246, 0.6)';
  if (faction === 'red_team') return 'rgba(239, 68, 68, 0.6)';
  return 'rgba(107, 114, 128, 0.4)';
}

export default function TerrainMap({ gameState }) {
  const [selectedSector, setSelectedSector] = useState(null);

  const { initialNodes, initialEdges } = useMemo(() => {
    const { nodes, edges } = buildNodesAndEdges(gameState);
    return { initialNodes: nodes, initialEdges: edges };
  }, [gameState]);

  const [nodes, setNodes, onNodesChange] = useNodesState(initialNodes);
  const [edges, setEdges, onEdgesChange] = useEdgesState(initialEdges);

  // Update when gameState changes (real-time)
  useMemo(() => {
    if (initialNodes.length > 0) {
      setNodes(initialNodes);
      setEdges(initialEdges);
    }
  }, [initialNodes, initialEdges, setNodes, setEdges]);

  // Handle node click — open sidebar with sector details
  const onNodeClick = useCallback((_event, node) => {
    setSelectedSector(node.data);
  }, []);

  // Close sidebar
  const closeSidebar = useCallback(() => {
    setSelectedSector(null);
  }, []);

  // Close sidebar when clicking empty canvas
  const onPaneClick = useCallback(() => {
    setSelectedSector(null);
  }, []);

  const defaultViewport = { x: 50, y: 20, zoom: 0.85 };

  return (
    <div className="terrain-map-container">
      <ReactFlow
        nodes={nodes}
        edges={edges}
        onNodesChange={onNodesChange}
        onEdgesChange={onEdgesChange}
        onNodeClick={onNodeClick}
        onPaneClick={onPaneClick}
        nodeTypes={nodeTypes}
        defaultViewport={defaultViewport}
        fitView={false}
        minZoom={0.3}
        maxZoom={2}
        proOptions={{ hideAttribution: true }}
      >
        <Background
          color="rgba(148, 163, 184, 0.05)"
          gap={30}
          size={1}
          variant="dots"
        />
        <Controls
          showInteractive={false}
          position="bottom-right"
        />
        <MiniMap
          nodeColor={miniMapNodeColor}
          maskColor="rgba(10, 14, 23, 0.85)"
          position="top-right"
          pannable
          zoomable
        />
      </ReactFlow>

      {/* Faction Legend Panel */}
      {gameState && (
        <div className="faction-panel">
          <div className="faction-panel-title">Factions</div>
          {gameState.factions.map((faction) => {
            const unitCount = gameState.units.filter(
              (u) => u.faction_id === faction.faction_id
            ).length;
            const sectorCount = gameState.sectors.filter(
              (s) => s.controlling_faction_id === faction.faction_id
            ).length;
            const colorClass = faction.faction_id === 'blue_team' ? 'blue' : 'red';

            return (
              <div key={faction.faction_id} className="faction-row">
                <div className="faction-info">
                  <div className={`faction-color-dot ${colorClass}`} />
                  <span className="faction-name">{faction.name}</span>
                </div>
                <div className="faction-stats">
                  <div className="stat-item">
                    <span className="stat-icon">⚔️</span>
                    <span>{unitCount}</span>
                  </div>
                  <div className="stat-item">
                    <span className="stat-icon">📍</span>
                    <span>{sectorCount}</span>
                  </div>
                  <div className="stat-item">
                    <span className="stat-icon">❤️</span>
                    <span>{faction.national_morale}</span>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Sector Detail Sidebar */}
      {selectedSector && (
        <SectorDetail
          sector={selectedSector}
          connections={gameState.connections}
          allSectors={gameState.sectors}
          onClose={closeSidebar}
        />
      )}
    </div>
  );
}
