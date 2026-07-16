import { useState } from 'react';
import TerrainMap from './components/TerrainMap';
import SimControls from './components/SimControls';
import GameOverOverlay from './components/GameOverOverlay';
import Timeline from './components/Timeline';
import VerticalSplit from './components/VerticalSplit';
import ResizablePanel from './components/ResizablePanel';
import AgentInspector from './components/AgentInspector';
import GodModePanels from './components/GodModePanels';
import CostHud from './components/CostHud';
import { useGameState } from './hooks/useGameState';

export default function App() {
  const {
    gameState,
    world,
    timeline,
    connected,
    error,
    advanceTick,
    startSimulation,
    stopSimulation,
    fetchAgentMemories,
    fetchAgentReasoning,
    fetchAgentIntel,
    fetchSnapshot,
    fetchTables,
    fetchTable,
  } = useGameState();

  const [showGameOver, setShowGameOver] = useState(true);
  // God-mode layers full DB transparency (Agent Inspector, ungated intel, the
  // exact prompt + raw LLM response) on top of the clean spectator view (#6).
  const [godMode, setGodMode] = useState(false);
  // Collapse state for the resizable cockpit panels (lifted so the resizable
  // wrapper can collapse to content height when the panel is hidden).
  const [inspectorCollapsed, setInspectorCollapsed] = useState(false);
  const [godPanelsCollapsed, setGodPanelsCollapsed] = useState(false);

  if (!gameState) {
    return (
      <div className="loading-screen">
        <div className="loading-spinner" />
        <div className="loading-text">
          {error ? 'Reconnecting to Command Center...' : 'Establishing Uplink...'}
        </div>
      </div>
    );
  }

  const winner = gameState.winner;

  return (
    <div className="app-container">
      {/* Header */}
      <header className="header-bar">
        <div className="header-title">
          <span className="icon">⚔️</span>
          War Simulation — Theater of Operations
        </div>
        <div className="header-meta">
          {/* Simulation Controls */}
          <SimControls
            gameState={gameState}
            connected={connected}
            onAdvanceTick={advanceTick}
            onStartSimulation={startSimulation}
            onStopSimulation={stopSimulation}
          />

          <div className="header-meta-divider" />

          <button
            className={`god-mode-toggle ${godMode ? 'active' : ''}`}
            onClick={() => setGodMode((g) => !g)}
            title="Toggle god-mode transparency"
          >
            {godMode ? '👁️ God-mode ON' : '👁️ God-mode'}
          </button>

          <div className="tick-display">
            Day {gameState.tick}
          </div>
          <CostHud cost={gameState.cost} />
          <div className={`connection-status ${connected ? 'connected' : 'disconnected'}`}>
            <span className="status-dot" />
            {connected ? 'Live' : 'Offline'}
          </div>
        </div>
      </header>

      {/* Resizable split: the live map (top) vs. the Timeline / Live section and
          transparency panels (bottom). Drag the divider to trade space. */}
      <VerticalSplit
        top={<TerrainMap gameState={world} />}
        bottom={
          <div className="cockpit-bottom">
            {/* Timeline — scrub the unified event stream */}
            <Timeline timeline={timeline} />

            {/* Agent Inspector — transparency into what each agent thinks, as of
                the scrubbed tick. God-mode layers ungated intel + prompt/raw. */}
            <ResizablePanel collapsed={inspectorCollapsed} initialHeight={260}>
              <AgentInspector
                agents={gameState.agents}
                scrubTick={timeline.currentTick}
                godMode={godMode}
                collapsed={inspectorCollapsed}
                onToggleCollapse={() => setInspectorCollapsed((c) => !c)}
                onFetchMemories={fetchAgentMemories}
                onFetchIntel={fetchAgentIntel}
                onFetchReasoning={fetchAgentReasoning}
              />
            </ResizablePanel>

            {/* God-mode DB transparency (#7): orders queue, intel, combat log,
                raw explorer — layered on the spectator view, scoped to the scrub
                tick. Thin readers of the pure godModeStore; strictly read-only. */}
            {godMode && (
              <ResizablePanel collapsed={godPanelsCollapsed} initialHeight={340}>
                <GodModePanels
                  events={timeline.events}
                  scrubTick={timeline.currentTick}
                  collapsed={godPanelsCollapsed}
                  onToggleCollapse={() => setGodPanelsCollapsed((c) => !c)}
                  onFetchTable={fetchTable}
                  onFetchTables={fetchTables}
                  onFetchSnapshot={fetchSnapshot}
                />
              </ResizablePanel>
            )}
          </div>
        }
      />

      {/* Game Over Overlay */}
      {winner && showGameOver && (
        <GameOverOverlay
          winner={winner}
          onClose={() => setShowGameOver(false)}
        />
      )}
    </div>
  );
}
