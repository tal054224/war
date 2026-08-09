-- 0: Cleanup existing tables (to allow for schema changes)

DROP TABLE IF EXISTS tick_log CASCADE;
DROP TABLE IF EXISTS tick_snapshots CASCADE;
DROP TABLE IF EXISTS agent_reasoning CASCADE;
DROP TABLE IF EXISTS agent_interviews CASCADE;
DROP TABLE IF EXISTS diplomacy_transcripts CASCADE;
DROP TABLE IF EXISTS game_state CASCADE;
DROP TABLE IF EXISTS intelligence_reports CASCADE;
DROP TABLE IF EXISTS agent_memories CASCADE;
DROP TABLE IF EXISTS agents CASCADE;
DROP TABLE IF EXISTS active_orders CASCADE;
DROP TABLE IF EXISTS units CASCADE;
DROP TABLE IF EXISTS sector_connections CASCADE;
DROP TABLE IF EXISTS sectors CASCADE;
DROP TABLE IF EXISTS factions CASCADE;

-- Domain 1: The World State (The Board Game)

-- Table: factions
-- Defines the main actors in the war.
CREATE TABLE factions (
    faction_id VARCHAR(50) PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    ideology VARCHAR(100),
    national_morale INTEGER DEFAULT 100, -- 0 to 100
    resource_points INTEGER DEFAULT 1000 -- Abstract economy/supplies
);

-- Table: sectors (The Map)
-- Defines the terrain (Node Graph).
CREATE TABLE sectors (
    sector_id VARCHAR(50) PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    terrain_type VARCHAR(50) NOT NULL, -- 'plains', 'mountains', 'urban', etc.
    strategic_value INTEGER DEFAULT 1, -- How important this is to capture
    controlling_faction_id VARCHAR(50) REFERENCES factions(faction_id),
    pos_x INTEGER NOT NULL DEFAULT 0, -- X coordinate for map visualization
    pos_y INTEGER NOT NULL DEFAULT 0, -- Y coordinate for map visualization
    is_capital BOOLEAN DEFAULT FALSE -- Whether this sector is a faction capital
);

-- Table: sector_connections (Map Movement)
-- Defines which sectors connect to which (vital for calculating movement/attack paths).
CREATE TABLE sector_connections (
    sector_a_id VARCHAR(50) REFERENCES sectors(sector_id),
    sector_b_id VARCHAR(50) REFERENCES sectors(sector_id),
    travel_time_ticks INTEGER DEFAULT 1, -- Base time to move between them
    PRIMARY KEY (sector_a_id, sector_b_id)
);

-- Table: units (The Military)
-- The physical armies on the board.
CREATE TABLE units (
    unit_id VARCHAR(50) PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    faction_id VARCHAR(50) REFERENCES factions(faction_id),
    current_sector_id VARCHAR(50) REFERENCES sectors(sector_id),
    commander_agent_id VARCHAR(50), -- Links to the agent controlling it
    unit_type VARCHAR(50), -- 'infantry', 'armor', 'artillery'
    combat_effectiveness INTEGER DEFAULT 100, -- 0 to 100 (Health/Strength)
    status VARCHAR(50) DEFAULT 'idle' -- 'idle', 'moving', 'in_combat'
);

-- Domain 2: The Orchestrator Queue (Time-Delayed Actions)

-- Table: active_orders
CREATE TABLE active_orders (
    order_id SERIAL PRIMARY KEY,
    tick_issued INTEGER NOT NULL, -- The day the order was given
    agent_id VARCHAR(50) NOT NULL, -- Who gave it
    unit_id VARCHAR(50) REFERENCES units(unit_id),
    action_type VARCHAR(50) NOT NULL, -- 'move', 'attack', 'defend', 'retreat'
    target_sector_id VARCHAR(50) REFERENCES sectors(sector_id),
    ticks_remaining INTEGER NOT NULL, -- Counts down every Night phase
    status VARCHAR(50) DEFAULT 'pending' -- 'pending', 'resolved', 'cancelled'
);

-- Domain 3: The Agent Minds (Memory & Intelligence)

-- Enable the vector extension first
CREATE EXTENSION IF NOT EXISTS vector;

-- Table: agents
-- The personas in the simulation.
CREATE TABLE agents (
    agent_id VARCHAR(50) PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    role VARCHAR(50) NOT NULL, -- 'pm', 'general', 'battalion_cmdr'
    faction_id VARCHAR(50) REFERENCES factions(faction_id),
    system_prompt TEXT NOT NULL, -- The core persona definition for the LLM
    clearance_level INTEGER DEFAULT 1, -- 1: Public, 5: Top Secret (Determines what intel they receive)
    superior_agent_id VARCHAR(50) REFERENCES agents(agent_id), -- Chain of command: battalion_cmdr -> general -> pm
    memory_budget_chars INTEGER -- Per-agent cap on retrieved-memory chars injected at plan time (NULL -> env/default). Capacity/recall trait, not a quality dial.
);

-- Table: agent_memories
-- The core memory stream for every agent.
CREATE TABLE agent_memories (
    memory_id SERIAL PRIMARY KEY,
    agent_id VARCHAR(50) REFERENCES agents(agent_id),
    tick_created INTEGER NOT NULL,
    
    -- Categorizes the memory
    type VARCHAR(50) NOT NULL, -- 'observation', 'reflection', 'directive', 'plan'
    
    -- The actual text the LLM reads
    description TEXT NOT NULL,
    
    -- The semantic vector for relevance search (Vertex AI uses 768 dimensions for text-embedding-004)
    embedding vector(768), 
    
    -- The calculated weights
    importance_score INTEGER CHECK (importance_score BETWEEN 1 AND 10),
    
    -- Optimization: So we don't recalculate everything constantly
    last_accessed_tick INTEGER
);

-- Index to dramatically speed up vector similarity searches
CREATE INDEX ON agent_memories USING hnsw (embedding vector_cosine_ops);

-- Table: intelligence_reports (The Communication Hub)
CREATE TABLE intelligence_reports (
    report_id SERIAL PRIMARY KEY,
    tick_published INTEGER NOT NULL,
    classification_level INTEGER NOT NULL, -- Matches agent clearance_level
    faction_id VARCHAR(50), -- Which faction can see this (NULL for public/global news)
    sender_agent_id VARCHAR(50), -- Who sent it (NULL if it's an objective system report)
    target_agent_id VARCHAR(50), -- Direct message (NULL for broadcast)
    topic VARCHAR(50), -- 'combat_result', 'intel_intercept', 'direct_order'
    content TEXT NOT NULL,
    is_priority BOOLEAN NOT NULL DEFAULT FALSE -- Optional urgent-priority inbox flag
);

-- Domain 4: Simulation Control

-- Table: game_state (Singleton)
-- Tracks the simulation clock and status. Enforced as a single row.
CREATE TABLE game_state (
    id INTEGER PRIMARY KEY DEFAULT 1,
    current_tick INTEGER DEFAULT 0,
    status VARCHAR(20) DEFAULT 'paused', -- 'paused', 'running', 'finished'
    winner_faction_id VARCHAR(50) REFERENCES factions(faction_id),
    tick_interval_seconds INTEGER DEFAULT 30,
    started_at TIMESTAMP,
    last_tick_at TIMESTAMP,
    CONSTRAINT single_row CHECK (id = 1)
);

-- Table: tick_log
-- Structured log of events per tick/phase for debugging and frontend replay.
CREATE TABLE tick_log (
    log_id SERIAL PRIMARY KEY,
    tick INTEGER NOT NULL,
    phase VARCHAR(20) NOT NULL, -- 'observe', 'plan', 'commit', 'resolve', 'reflect'
    agent_id VARCHAR(50),
    event_type VARCHAR(50),     -- 'observation_injected', 'directive_issued', 'order_placed', 'combat_result', 'reflection_generated'
    detail JSONB NOT NULL,
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX idx_tick_log_tick ON tick_log(tick);

-- Table: tick_snapshots
-- Per-tick world history (ADR 0001): the full world (units, sector control,
-- faction stats, active orders) captured as of each tick so any past moment can
-- be reconstructed accurately. Snapshots over full event-sourcing for simplicity.
CREATE TABLE tick_snapshots (
    tick INTEGER PRIMARY KEY,
    world JSONB NOT NULL,
    created_at TIMESTAMP DEFAULT NOW()
);

-- Table: agent_reasoning
-- Per-agent per-tick record of the exact prompt sent to the LLM, its raw
-- response, and the tool calls it invoked (issue #6). Moved out of debug.log
-- into the DB so god-mode can audit the literal reasoning behind every
-- decision. One row per agent per tick; re-running a tick overwrites it.
-- tool_calls is a JSON array of {name, args}.
CREATE TABLE agent_reasoning (
    agent_id VARCHAR(50) NOT NULL REFERENCES agents(agent_id),
    tick INTEGER NOT NULL,
    prompt TEXT NOT NULL,
    response TEXT NOT NULL,
    tool_calls TEXT,
    created_at TIMESTAMP DEFAULT NOW(),
    PRIMARY KEY (agent_id, tick)
);

-- Table: agent_interviews
-- Smallville-style controlled-interview probe (research tooling). Each row is
-- one (agent, question) answer within a batch. Interviews are read-only w.r.t.
-- the simulation: they never mutate world/memory state. Migration note:
-- init_db() only runs schema.sql when the `factions` table is missing, so an
-- existing DB must apply the CREATE TABLE IF NOT EXISTS below manually.
CREATE TABLE agent_interviews (
    interview_id SERIAL PRIMARY KEY,
    batch_id     VARCHAR(64)  NOT NULL,
    label        VARCHAR(120),
    tick         INTEGER      NOT NULL,
    agent_id     VARCHAR(50)  NOT NULL REFERENCES agents(agent_id),
    category     VARCHAR(50),
    question_id  VARCHAR(50)  NOT NULL,
    question     TEXT         NOT NULL,
    answer       TEXT         NOT NULL,
    created_at   TIMESTAMP    DEFAULT NOW()
);
CREATE INDEX idx_agent_interviews_batch ON agent_interviews(batch_id);
CREATE INDEX idx_agent_interviews_tick  ON agent_interviews(tick);

-- Table: diplomacy_transcripts
-- Full, untruncated record of every PM<->PM negotiation session — including
-- FAILED talks (END_TALKS or exhausted exchanges), which the 500-char-per-turn
-- event log and the agreement-only inbox would otherwise lose. One row per
-- session. Migration note: init_db() only runs schema.sql when the `factions`
-- table is missing, so an existing DB must apply the CREATE TABLE IF NOT EXISTS
-- below manually.
CREATE TABLE diplomacy_transcripts (
    session_id     SERIAL PRIMARY KEY,
    tick           INTEGER      NOT NULL,
    requester_id   VARCHAR(50)  NOT NULL,
    acceptor_id    VARCHAR(50)  NOT NULL,
    exchanges      INTEGER      NOT NULL,
    outcome        VARCHAR(20)  NOT NULL, -- 'agreement' | 'end_talks' | 'max_exchanges'
    agreement_text TEXT,                  -- NULL when no agreement was reached
    transcript     TEXT         NOT NULL, -- full untruncated back-and-forth
    created_at     TIMESTAMP    DEFAULT NOW()
);
CREATE INDEX idx_diplomacy_transcripts_tick ON diplomacy_transcripts(tick);
