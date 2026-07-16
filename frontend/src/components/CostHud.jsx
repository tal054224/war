/**
 * Compact live cost estimate for the running simulation.
 *
 * Shows the running USD total and total tokens billed so far, derived from the
 * backend cost tracker (Gemini input/output + embedding tokens) that ships with
 * every game-state broadcast.
 */

function formatUsd(value) {
  const n = Number(value) || 0;
  // Show enough precision to see small runs tick up, but keep it compact.
  if (n > 0 && n < 0.01) return `$${n.toFixed(4)}`;
  return `$${n.toFixed(2)}`;
}

function formatTokens(value) {
  const n = Number(value) || 0;
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(2)}M`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(1)}K`;
  return `${n}`;
}

export default function CostHud({ cost }) {
  if (!cost) return null;

  const title =
    `Estimated API cost\n` +
    `Input: ${cost.input_tokens?.toLocaleString() ?? 0} tokens\n` +
    `Output: ${cost.output_tokens?.toLocaleString() ?? 0} tokens\n` +
    `Embeddings: ${cost.embedding_tokens?.toLocaleString() ?? 0} tokens\n` +
    `LLM calls: ${cost.llm_calls ?? 0} · Embedding calls: ${cost.embedding_calls ?? 0}`;

  return (
    <div className="cost-hud" title={title}>
      <span className="cost-hud-icon">💲</span>
      <span className="cost-hud-usd">{formatUsd(cost.total_cost_usd)}</span>
      <span className="cost-hud-tokens">{formatTokens(cost.total_tokens)} tok</span>
    </div>
  );
}
