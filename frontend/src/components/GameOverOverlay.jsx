import { memo } from 'react';

function GameOverOverlay({ winner, onClose }) {
  if (!winner) return null;

  const isDraw = winner === 'draw';

  const title = isDraw
    ? 'Stalemate'
    : winner === 'blue_team'
      ? 'Blue Team Victory'
      : 'Red Team Victory';

  const subtitle = isDraw
    ? 'Maximum ticks reached — neither side achieved a decisive victory.'
    : winner === 'blue_team'
      ? 'The Blue Team has achieved its strategic objectives.'
      : 'The Red Team has achieved its strategic objectives.';

  const factionClass = isDraw ? 'draw' : winner;

  return (
    <div className="game-over-overlay">
      <div className="game-over-backdrop" onClick={onClose} />
      <div className={`game-over-card ${factionClass}`}>
        <div className="game-over-icon">
          {isDraw ? '⚖️' : '🏆'}
        </div>
        <h1 className="game-over-title">{title}</h1>
        <p className="game-over-subtitle">{subtitle}</p>
        <button className="game-over-dismiss" onClick={onClose}>
          Dismiss
        </button>
      </div>
    </div>
  );
}

export default memo(GameOverOverlay);
