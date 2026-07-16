import { useState } from 'react';
import TerrainMap from './components/TerrainMap';
import SimControls from './components/SimControls';
import GameOverOverlay from './components/GameOverOverlay';
import DebugPanel from './components/DebugPanel';
import { useGameState } from './hooks/useGameState';

export default function App() {
  const {
    gameState,
    connected,
    error,
    advanceTick,
    startSimulation,
    stopSimulation,
    fetchAgentMemories,
    fetchTickLog,
  } = useGameState();

  const [showGameOver, setShowGameOver] = useState(true);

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

          <div className="tick-display">
            Day {gameState.tick}
          </div>
          <div className={`connection-status ${connected ? 'connected' : 'disconnected'}`}>
            <span className="status-dot" />
            {connected ? 'Live' : 'Offline'}
          </div>
        </div>
      </header>

      {/* Map */}
      <TerrainMap gameState={gameState} />

      {/* Debug Panel */}
      <DebugPanel
        gameState={gameState}
        onFetchMemories={fetchAgentMemories}
        onFetchTickLog={fetchTickLog}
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
