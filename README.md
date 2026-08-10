<div align="center">
  <img src="assets/theme.svg" width="576" height="288" alt="War theme banner" />
</div>

<h1 align="center">
  <img src="assets/logo.svg" width="36" height="36" alt="War logo - hierarchical command structure" style="vertical-align: middle; margin-right: 10px;" />
  <span>War: A Hierarchical Multi-Agent Simulation Based on Smallville</span>
</h1>


## Table of Contents

- 🧭 [Introduction](#introduction)
- 🕯️ [Origin & Context](#origin--context)
- 🚀 [Quick Start](#quick-start)
  - [Prerequisites](#prerequisites)
  - [Setup](#setup)
- ⚙️ [How It Works](#how-it-works)
  - [Visual: Orchestrator Tick & Memory Flow](#visual-orchestrator-tick--memory-flow)
  - [The Memory System: Three Problems, Three Mechanisms](#the-memory-system-three-problems-three-mechanisms)
  - [Part 1: Saving Memories — Importance Scoring](#part-1-saving-memories--importance-scoring)
  - [Part 2: Retrieving Memories — The Ranking Formula](#part-2-retrieving-memories--the-ranking-formula)
  - [Part 3: Reflecting Memories — Threshold-Triggered Synthesis](#part-3-reflecting-memories--threshold-triggered-synthesis)
  - [Memory Types: Labels, Not Separate Systems](#memory-types-labels-not-separate-systems)
  - [How This Differs from Standard Approaches](#how-this-differs-from-standard-approaches)
  - [How War Extends Smallville](#how-war-extends-smallville)
  - [Visual: Memory Ranking Flow](#visual-memory-ranking-flow)
  - [Visual: Reflection Threshold Accumulation](#visual-reflection-threshold-accumulation)
  - [Intent Reflection: Explicit Reasoning About "Why"](#intent-reflection-explicit-reasoning-about-why)
- 🌟 [Key Features](#key-features)
- 🏗️ [Architecture](#architecture)
  - [System Map](#system-map)
  - [Backend Responsibilities](#backend-responsibilities)
  - [Data and Replay Model](#data-and-replay-model)
  - [Frontend Responsibilities](#frontend-responsibilities)
  - [Design Principle](#design-principle)
- 🔭 [Future Vectors](#future-vectors)
  - [Expanding the Agent Space](#expanding-the-agent-space)
  - [Dynamic Constraints & World Events](#dynamic-constraints--world-events)
  - [Decision Support Integration](#decision-support-integration)
  - [Persona & Belief Engineering](#persona--belief-engineering)
  - [Geo-LLM: Real-World Terrain Integration](#geo--llm-real-world-terrain-integration)
  - [Asymmetric Resource Modeling](#asymmetric-resource-modeling)
- 🤝 [Contributing](#contributing)
  - [Contribution Checklist](#contribution-checklist)
- 📚 [References](#references)

## 🖼️ Visual Preview

| Live Simulation | Timeline Replay |
|---|---|
| ![Main simulation view](assets/main_page.png) | ![Timeline scrubbed view](assets/timeline.png) |

## Introduction

> 🧠 **Review focus:** Why this project exists and what research questions it answers.

Large language models (LLMs) have demonstrated remarkable capabilities in reasoning, planning, and interaction. However, understanding how these models behave when operating as multiple autonomous agents in complex social and strategic contexts remains an open question. The Smallville project (Park et al., 2023) introduced an agent memory architecture that enables LLM-based agents to maintain persistent memories, exhibit emergent social behaviors, and navigate multi-agent worlds. This work successfully demonstrated that agents could exhibit believable autonomy within a village setting.

This project extends that foundational work to explore a fundamentally different domain: **multi-agent coordination and strategic behavior in a military context**. By placing LLM agents in a hierarchical chain of command and tasking them with waging war (including diplomacy, planning, resource allocation, and combat), we investigate how these models grasp the *persona-based* aspects of military strategy and the *social engineering* dimensions of warfare. Specifically, we ask:

- **How do LLM agents reason about role-specific objectives** (e.g., a general defending a sector vs. a diplomat negotiating terms) when operating within a formalized chain of command?
- **How effectively do agents reason about deception, trust, and betrayal** when they have access to incomplete information and must communicate across hierarchical levels?
- **What emergent coordination patterns emerge** when multiple agents with conflicting objectives interact over repeated engagements?

War implements a turn-based simulation (called a *Tick*) in which agents navigate six sequential phases: observing the world state, engaging in diplomacy, planning orders, committing to actions, resolving combat, and reflecting on outcomes. A structured hierarchy - Prime Ministers directing Generals, who direct Battalion Commanders - mediates communication and decision-making. The system captures every decision, message, and outcome in an event stream. A time-travel frontend allows researchers to replay any moment in the simulation and inspect the full history.

This repository contains the simulation engine (Python/FastAPI backend), frontend (React), event database, and documentation. The backend uses Google's Generative AI SDK for agent reasoning.

![Main simulation interface](assets/main_page.png)

---

## Origin & Context

> 💔 **On October 7th, 2023**, Hamas launched a premeditated, industrially organized massacre against Israeli civilians. 1,200 people — families, children, Holocaust survivors, young people at a music festival — were systematically murdered in their homes and kibbutzim. Over 250 were taken hostage into Gaza. It was the largest single-day massacre of Jewish people since the Holocaust, and it was executed with a level of hierarchical coordination, tactical deception, and ideological conviction that shocked the world.

The attack was not a spontaneous uprising. It was a planned military operation with command structures, phase objectives, and mass civilian targeting as explicit doctrine. Understanding *how* an organization reasons its way to those decisions — through chains of command, through partial information, through belief systems that justify atrocity — is one of the most urgent questions AI research can address.

This project was born from that urgency. The goal is to use rigorous multi-agent simulation to understand **how belief, command hierarchy, and information asymmetry drive decisions toward or away from catastrophic violence** — and whether those trajectories can be modeled, predicted, or redirected.

### Current Simulation Context

The simulation is seeded with the **Israel–Hamas conflict** as its operational context:

- **Blue Team — IDF / State of Israel** — A democratic military accountable to civilian government, operating under international law with publicly stated rules of engagement. Agents model the tension between military effectiveness, hostage recovery, and legal and moral constraints.
- **Red Team — Hamas** — A hierarchical militant organization whose founding charter calls for the destruction of Israel, and whose military doctrine deliberately embeds command infrastructure within civilian population centers to exploit humanitarian law as a shield.

Each agent carries **persona-specific beliefs, military doctrine, and ideological priors** that shape how they interpret intelligence, plan operations, and respond to outcomes. The simulation models agent behavior as faithfully as possible given each side's stated goals, documented doctrine, and information environment — it does not treat the two sides as morally equivalent, because the documented record does not support that framing.

The research questions this context uniquely enables:
- How does a command structure that deliberately co-locates military and civilian infrastructure affect escalation decisions by the opposing side?
- How do agents reason about hostage situations, tunnel networks, and dual-use infrastructure under incomplete information?
- Can ideologically maximalist agents (ones whose stated goal is annihilation of the other side) be induced to de-escalate through diplomatic pressure alone?
- How does information asymmetry — one side knowing underground routes, the other having satellite and signals intelligence — propagate through the decision tree across ticks?

---

## Quick Start

> 🚀 **Review focus:** Get backend + frontend running quickly with the seeded simulation.

### Prerequisites
- Python 3.9+
- Node.js 18+
- Docker and Docker Compose
- Google Cloud credentials (for LLM access)

### Setup

1. **Clone the repository:**
   ```bash
   git clone https://github.com/tal054224/war.git
   cd war
   ```

2. **Authenticate with Google Cloud:**
   ```bash
   gcloud auth application-default login
   ```

3. **Add backend environment variables:**
   Create `backend/.env` with:
   ```bash
   WAR_AGENT_MODEL="gemini-2.5-flash"
   DATABASE_URL="postgresql://user:password@localhost:5432/warsim"

   # GCP Configuration (for Vertex AI embeddings)
   GCP_PROJECT_ID=""
   GCP_REGION="europe-west1"

   # Google GenAI SDK standard env vars (for Agent and Memory)
   GOOGLE_GENAI_USE_VERTEXAI="1"
   GOOGLE_CLOUD_PROJECT=""
   GOOGLE_CLOUD_LOCATION="europe-west1"

   # Retrieval weights (paper default: all 1.0)
   WEIGHT_RECENCY=1.0
   WEIGHT_IMPORTANCE=1.0
   WEIGHT_RELEVANCE=1.0

   # Reflection threshold (paper default: 150)
   REFLECTION_THRESHOLD=150

   # Retrieval top-K
   RETRIEVAL_TOP_K=10
   REFLECTION_CANDIDATE_K=100

   # Tick settings
   DEFAULT_TICK_INTERVAL=30
   MAX_TICKS=50
   ```

   Prefer copying the boilerplate instead of typing it by hand:
   ```bash
   cp backend/.env.example backend/.env
   ```

4. **Set up the database:**
   ```bash
   docker-compose up -d
   ```

5. **Initialize database schema and seed data:**
   ```bash
   # Wait for the database to be ready, then run:
   sqlite3 war.db < backend/schema.sql
   sqlite3 war.db < backend/seed.sql
   ```

6. **Install backend dependencies:**
   ```bash
   cd backend
   python -m venv venv
   source venv/bin/activate  # On Windows: venv\Scripts\activate
   pip install -r requirements.txt
   ```

7. **Install frontend dependencies:**
   ```bash
   cd ../frontend
   npm install
   ```

8. **Start the backend server:**
   ```bash
   cd ../backend
   source venv/bin/activate
   uvicorn main:app --reload
   ```

8. **Start the frontend (in a new terminal):**
   ```bash
   cd frontend
   npm run dev
   ```

9. **Open the simulation:**
   Navigate to `http://localhost:5173` in your browser.

---

## How It Works

> ⚙️ **Review focus:** Tick-phase orchestration, memory ranking, reflection, and intent tracking.

![Timeline replay at a scrubbed tick](assets/timeline.png)

### Visual: Orchestrator Tick & Memory Flow

Here's how the orchestrator coordinates the six phases and memory injection:

```
┌──────────────────────────────────────────────────────────────────┐
│                  TICK N BEGINS                                   │
│             (e.g., Day 5 of the war)                             │
└──────────────────────────────────────────────────────────────────┘
                          ↓
        ┌─────────────────────────────────────────┐
        │ PHASE 1: OBSERVE                        │
        ├─────────────────────────────────────────┤
        │ - Sensors report enemy positions        │
        │ - Weather, supply status                │
        │ - Created: observation memories         │
        │   (low importance initially)            │
        └─────────────────────────────────────────┘
                          ↓
        ┌─────────────────────────────────────────┐
        │ PHASE 2: DIPLOMACY                      │
        ├─────────────────────────────────────────┤
        │ - PM↔PM negotiations (if active)        │
        │ - Statements, threats, commitments      │
        │ - No memory injection yet                │
        └─────────────────────────────────────────┘
                          ↓
        ┌─────────────────────────────────────────┐
        │ PHASE 3: PLAN                           │
        ├─────────────────────────────────────────┤
        │ For each agent (PM → General → Bn Cmdr):│
        │   1. _inject_memories()                 │
        │      ↳ Retrieve top-ranked memories    │
        │      ↳ Pack into character budget      │
        │   2. Agent queries LLM                 │
        │   3. Agent proposes plan + INTENT      │
        │   4. store_plan() saves INTENT memory  │
        └─────────────────────────────────────────┘
                          ↓
        ┌─────────────────────────────────────────┐
        │ PHASE 4: COMMIT                         │
        ├─────────────────────────────────────────┤
        │ - Orders locked in                      │
        │ - Diplomatic agreements finalized       │
        │ - No memory changes                     │
        └─────────────────────────────────────────┘
                          ↓
        ┌─────────────────────────────────────────┐
        │ PHASE 5: RESOLVE                        │
        ├─────────────────────────────────────────┤
        │ - Combat executes                       │
        │ - Casualties, terrain control updates   │
        │ - Created: observation memories         │
        │   (scored for importance by outcome)    │
        └─────────────────────────────────────────┘
                          ↓
        ┌─────────────────────────────────────────┐
        │ PHASE 6: REFLECT                        │
        ├─────────────────────────────────────────┤
        │ For each agent:                         │
        │   1. Accumulate importance since last   │
        │      reflection                         │
        │   2. If total importance > THRESHOLD:   │
        │      ↳ Call check_and_generate_        │
        │        reflections()                    │
        │      ↳ LLM asks: "What 3 insights?"    │
        │      ↳ Store as type='reflection'      │
        │   3. Update last_reflection_tick       │
        └─────────────────────────────────────────┘
                          ↓
        ┌──────────────────────────────────────────┐
        │ TICK N COMPLETE                          │
        │ → Advance to Tick N+1                    │
        └──────────────────────────────────────────┘
```

**Memory's Role:**

- **Phase 1 (Observe)**: Creates observations (low importance until LLM scores)
- **Phase 3 (Plan)**: Injects ranked memories → agent reasoning → stores INTENT
- **Phase 5 (Resolve)**: Creates observations with importance tied to outcome
- **Phase 6 (Reflect)**: Checks threshold, triggers synthesis if enough importance accumulated

---

### The Memory System: Three Problems, Three Mechanisms

**Problem 1: Information is not equally important.**

A general recalls an ambush from 5 ticks ago. The lesson is recent and tactically relevant. But a RAG system might rank a 20-tick-old treaty discussion as more semantically similar (both mention valleys, terrain, strategy). Result: the recent, actionable lesson is buried.

Similarly, a battalion loss from 10 ticks ago should never be forgotten — it's emotionally and strategically significant. But a flat memory system treats it the same as a routine weather report.

**Solution: Importance scoring (1-10 scale) + recency.**

Every memory gets scored for significance when it is saved. High scores (7-10) mean strategic weight. Low scores (1-3) mean noise. During retrieval, high-scoring memories rank higher even if they're slightly less semantically similar.

But importance alone isn't enough. Recent memories also rank higher because they're more actionable. A major strategic loss from 20 ticks ago matters, but an enemy battalion spotted *this tick* matters more — even if it scores lower for importance.

---

**Problem 2: Memory grows unbounded.**

Without structure, agents accumulate thousands of observations. The prompt window fills with noise, and the signal-to-noise ratio degrades. Context is wasted.

**Solution: Hard character budget (not top-k).**

Each agent has a `memory_budget_chars` field (e.g., 2000 characters). When retrieving memories, the system ranks them and injects only what fits the budget. Low-scoring memories are dropped first.

Why not top-k (retrieve top 10 or top 20 memories)?
- **Top-k varies in size.** Top 10 memories might be 500 characters or 5000 characters. The prompt footprint is unpredictable.
- **Character budget is predictable.** You always inject ~2000 characters. A verbose, important memory consumes more space. A terse memory takes less. The budget is respected.
- **Budget prioritizes quality over count.** A single 2000-char reflection (strategic synthesis) is more useful than 20 one-line observations.

**Why quality over count matters:**

Top-k scenario (retrieve top 10 memories):
```
1. Enemy battalion at sector 6
2. Enemy PM violated ceasefire
3. Our supply line cut
4. General reported morale low
5. Sector 7 terrain is hilly
6. Enemy artillery range is 2km
7. Our casualty count: 150
8. Enemy troop count: ~2500
9. Last peace negotiation failed
10. Sector 3 has water access
```

10 fragmented facts. The agent sees a disconnected list of data points. To act, the LLM must re-synthesize every tick: "What does this mean? Why should I care? What should I do?"

Character budget scenario (2000 chars, might fit 2-3 memories):
```
[reflection] (accumulated importance: 51)
The enemy PM is pursuing a deception strategy. Five ticks ago, they 
publicly committed to a ceasefire, but satellite intel shows they've 
mobilized 3 additional battalions in sector 6. Their stated position 
(we seek peace) conflicts directly with their actions (aggressive 
repositioning). This suggests they're buying time. Trust is broken.

Recommendation: Assume hostile intent. Reinforce sector 7 and prepare 
contingency for northern assault within 3 ticks.

[observation] (importance: 9, recency: tick 49)
Enemy battalion reinforcement arrived at sector 6 (strength 2500). 
Previously estimated at 1500. Confirms mobilization hypothesis.
```

2-3 memories, but *coherent reasoning*. The reflection draws a line between evidence. It surfaces strategy, not just facts. The LLM doesn't re-synthesize—it reads a conclusion and acts.

**Why this scales:**

- With top-10, every decision is made from scattered facts. The LLM burns tokens re-synthesizing.
- With character budget + reflections, the agent carries forward strategic conclusions. Each reflection is a *compressed insight* that takes work out of the LLM's hands.

This is why reflection matters: it's not just memory compression, it's *reasoning compression*.

---

**Problem 3: Agents don't remember *why* they acted.**

Smallville preserves events and facts, but not intent. An agent might decide in Tick 1 to attack sector 7, regret it in Tick 2, but have no record of "why I decided to attack." The gap between stated intent and actual outcome becomes invisible.

**Solution: Plan memories.**

Every agent ends its decision with an explicit `INTENT` statement. This line is extracted, embedded, and stored as a `type='plan'` memory. Later, the agent can reflect: "Did I achieve that intent? Did the opponent's intent match their actions?"

---

### Part 1: Saving Memories — Importance Scoring

When the orchestrator or the agent creates a memory, the system:

1. Embeds the text (pgvector embedding for semantic search)
2. Scores importance 1-10 via LLM
3. Writes to `agent_memories` table

**Conceptually:**

The agent or observer notes an event: "Enemy battalion at sector 6." The system asks the LLM: "On a scale of 1-10, how strategically significant is this to a wartime [ROLE]?" The LLM might respond: "8 — it's a major enemy presence." That score is stored with the memory.

High-scoring memories:
- Rank higher during retrieval
- Survive budget cuts
- Are more likely to trigger reflection

Low-scoring memories:
- Rank lower
- Get dropped first when context is tight
- Rarely trigger reflection

**Example scoring logic:**
```
"Enemy battalion detected at sector 6, strength 2500"
  → Score: 8 (major tactical fact)

"Light rain reported in sector 1"
  → Score: 1 (routine weather)

"Enemy PM violated the ceasefire we negotiated"
  → Score: 9 (strategic betrayal)

"Friendly unit morale is normal"
  → Score: 2 (expected baseline)
```

---

### Part 2: Retrieving Memories — The Ranking Formula

When an agent plans, the orchestrator asks: "What should this agent remember right now?"

The system retrieves the top-ranked memories using one composite score:

**Conceptually:**

The score combines three signals:

1. **Recency**: Older memories decay exponentially. Recent memories rank higher.
2. **Importance**: The 1-10 score from saving. High-importance memories rank higher.
3. **Relevance**: How semantically similar the memory is to the current query. The query is typically the agent's current observation.

A memory that is recent, important, and relevant scores highest.

**Trade-off example:**

- Memory A: "Enemy mobilized 2 weeks ago" (old, high importance, relevant)
- Memory B: "Light rain yesterday" (recent, low importance, somewhat relevant)

Memory A scores higher because importance outweighs recency for strategic decisions.

**After ranking:**

The system injects memories into the prompt in rank order, stopping when the character budget is full. Lower-ranked memories are dropped.

What the agent sees:
```text
=== RELEVANT MEMORIES (your prior observations, plans, and reflections) ===
- [plan] (tick 47): Attack sector 7 to draw enemy reserves
- [observation] (tick 47): Enemy battalion at sector 6, strength 2500
- [reflection] (tick 46): Enemy PM's peace claims conflict with mobilization
```

---

### Part 3: Reflecting Memories — Threshold-Triggered Synthesis

Agents don't reflect after every tick. Instead, the system accumulates importance and triggers reflection when enough significance has accumulated.

**Conceptually:**

Imagine an agent collecting experiences. Each memory has importance. The system sums importance since the last reflection:

- Tick 45: Lost battalion (importance 9)
- Tick 46: Enemy mobilized (importance 8)
- Tick 47: Strategic decision point (importance 9)

Total importance: 26

When accumulated importance exceeds a threshold (~50 points), the Reflect phase triggers automatic synthesis. The agent is prompted:

"You have experienced significant events. What are 3 important strategic insights?"

The LLM generates high-level conclusions ("Enemy PM is deceptive," "My battalion is too weak for frontal assault"). These are stored as `type='reflection'` memories and compete with observations in future retrievals.

**Why threshold-based?**

- Prevents over-reflection: agents don't synthesize after every routine tick
- Prevents under-reflection: major events accumulate until the system notices
- Keeps memory loops efficient: synthesis happens when there's meaningful signal

---

### Memory Types: Labels, Not Separate Systems

All memories live in one `agent_memories` table. The `type` field is a label:

- `observation`: "Enemy battalion detected at sector 6"
- `plan`: "Attack sector 7 to draw reserves"
- `reflection`: "Enemy PM is deceptive based on 5 ticks of broken commitments"

These types help humans understand the memory, but they do not create separate retrieval paths. **All memories compete in the same rank.** A high-importance reflection might rank above a low-importance observation.

---

### How This Differs from Standard Approaches

| Aspect | RAG-only | War's Memory |
|---|---|---|
| What matters | Semantic similarity | Similarity + recency + importance |
| Budget | No budget; context grows unbounded | Hard character limit; low-scoring memories dropped first |
| Intent tracking | No intent stored | Every decision stores explicit INTENT |
| Synthesis | Manual or never | Automatic when importance threshold crossed |

---

### How War Extends Smallville

**Smallville's memory system** (Park et al., 2023) introduced the foundational architecture: a memory stream storing observations and reflections, with retrieval based on recency and semantic relevance. Smallville's key insight was that agents needed to *synthesize* higher-level reflections from scattered facts to exhibit believable long-term reasoning.

**War extends Smallville's architecture in four key ways:**

| Aspect | Smallville | War |
|---|---|---|
| **Ranking signals** | Recency + semantic relevance | Recency + importance (1-10 LLM score) + relevance |
| **Context management** | Unbounded or top-k | Hard character budget (~2000 chars) |
| **Decision trace** | Implicit (what happened) | Explicit (what happened + why I decided it) |
| **Reflection** | After-the-fact synthesis | Threshold-triggered synthesis linked to intent vs outcome |

**The key additions:**

1. **Importance scoring**: Smallville relied on recency and similarity. War adds a 1-10 LLM score for strategic significance. A major betrayal from 10 ticks ago now ranks higher than a minor observation from this tick (if importance > recency decay).

2. **Character budget**: Smallville might retrieve top-10 memories (unpredictable size). War injects a fixed memory block (e.g., 2000 chars), so high-importance memories get more space and low-scoring memories drop first when context is tight.

3. **Plan memories**: Smallville doesn't track intent. War stores an explicit `INTENT` line from each agent decision, enabling reflection to compare stated intent vs actual outcome.

4. **Intent-linked reflection**: Smallville reflects on patterns. War reflects on *the gap* between stated intent and achieved outcome, surfacing deception and enabling opponent modeling based on behavior vs claims.

---

### Visual: Memory Ranking Flow

Here's how War ranks and injects memories each tick:

```
┌─────────────────────────────────────────────────────────────────┐
│ AGENT PLANNING (Phase 3)                                        │
└─────────────────────────────────────────────────────────────────┘
                          ↓
        Orchestrator calls: _inject_memories()
                          ↓
        Query: "What is the current situation?"
        (Embedded via pgvector)
                          ↓
┌─────────────────────────────────────────────────────────────────┐
│ RETRIEVE & RANK (One composite score per memory)                │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  Memory 1: "Enemy battalion at sector 6" (Tick 47)             │
│    - Recency score:   0.74  (recent, light decay)              │
│    - Importance:      0.9   (score 9 / 10)                     │
│    - Relevance:       0.85  (cosine similarity)                │
│    → RANK SCORE = 0.74 × 0.9 × 0.85 = 0.566                   │
│                                                                 │
│  Memory 2: "Light rain in sector 1" (Tick 48)                 │
│    - Recency score:   0.95  (very recent)                      │
│    - Importance:      0.2   (score 2 / 10)                     │
│    - Relevance:       0.15  (low similarity)                   │
│    → RANK SCORE = 0.95 × 0.2 × 0.15 = 0.029                   │
│                                                                 │
│  Memory 3: "Enemy PM violated ceasefire" (Tick 45)            │
│    - Recency score:   0.52  (old, heavy decay)                │
│    - Importance:      1.0   (score 10 / 10)                   │
│    - Relevance:       0.78  (high similarity)                  │
│    → RANK SCORE = 0.52 × 1.0 × 0.78 = 0.406                   │
│                                                                 │
│  Ranking: Memory 1 (0.566) > Memory 3 (0.406) > Memory 2      │
│           (0.029)                                               │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
                          ↓
┌─────────────────────────────────────────────────────────────────┐
│ PACK INTO CHARACTER BUDGET (e.g., 2000 chars)                   │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  === RELEVANT MEMORIES ===                                      │
│  [observation] (Tick 47): Enemy battalion at sector 6,        │
│  strength 2500 ........................... (580 chars)          │
│                                                                 │
│  [reflection] (Tick 46): Enemy PM is deceptive; violated       │
│  ceasefire while claiming peace ......... (410 chars)          │
│                                                                 │
│  [plan] (Tick 46): Hold sector 7; prepare for assault   │
│  (310 chars)                                                    │
│                                                                 │
│  Total: 1300 / 2000 chars. Next memory would exceed budget.    │
│  Memory 2 dropped (too low rank).                              │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
                          ↓
        Injected into agent's planning prompt
                          ↓
        Agent plans decisions with full context
```

---

### Visual: Reflection Threshold Accumulation

Here's when and why reflections are triggered:

```
Tick 45:
  ├─ Observation: "Enemy mobilized 2 battalions"     → Importance: 8
  └─ Accumulated importance: 8

Tick 46:
  ├─ Observation: "Our battalion suffered heavy loss" → Importance: 9
  └─ Accumulated importance: 8 + 9 = 17

Tick 47:
  ├─ Observation: "Enemy PM violated ceasefire"      → Importance: 10
  ├─ Accumulated importance: 17 + 10 = 27
  └─ Reflect phase: 27 < THRESHOLD (50) → no reflection yet

Tick 48:
  ├─ Observation: "Strategic supply route cut"       → Importance: 9
  ├─ Observation: "Sensor detected reinforcements"   → Importance: 8
  ├─ Accumulated importance: 27 + 9 + 8 = 44
  └─ Reflect phase: 44 < THRESHOLD → no reflection yet

Tick 49:
  ├─ Observation: "Enemy battalion breakthrough!"    → Importance: 10
  ├─ Accumulated importance: 44 + 10 = 54
  └─ Reflect phase: 54 > THRESHOLD (50) ✓ TRIGGER REFLECTION
     
     LLM prompt: "What are 3 important strategic insights?"
     
     Response:
     1. "Enemy PM is employing feint-and-breakthrough tactics"
     2. "Our defensive posture is too static; we're outmaneuvered"
     3. "Supply vulnerability is critical weakness"
     
     Stored as type='reflection' memories:
     - "Insight: Enemy uses feint-then-breakthrough"
     - "Insight: Static defense failed; need mobile reserve"
     - "Critical: Enemy targeting supply lines deliberately"
     
     Reset: last_reflection_tick = 49, accumulated_importance = 0

Tick 50:
  ├─ New observations start accumulating
  └─ Accumulated importance: 0 (reset after reflection)
```

**Why threshold-based?**

- **Too low threshold** (e.g., 10): Agent reflects after every couple ticks → wasteful synthesis, noisy reasoning
- **Too high threshold** (e.g., 200): Agent never reflects → drowns in episodic details, can't strategize
- **Optimal threshold** (~50): Reflects when enough signal has accumulated, not every tick

---

War adds one critical mechanism: **every agent stores its intent before acting.**

### Intent Reflection: Explicit Reasoning About "Why"

![Agent Inspector in god-mode](assets/inspector.png)

**Why This Was Needed:**

Without explicit intent tracking, agents make inconsistent decisions. An agent might decide in Tick 1 to occupy sector 7, regret it in Tick 2 when the situation worsens, but have no record of original intent. Downstream agents can't distinguish between:
- A deliberate strategic pivot (good: agent learned and adapted)
- A failure to execute (bad: orders weren't followed)
- Chaotic or deceptive behavior (very bad: agent can't be trusted)

**The Solution:**

Every agent ends its decision with an explicit INTENT statement:

```
INTENT: <one concise sentence explaining WHY you made these decisions this tick>
```

Examples:

```
PM (Tick 47):
  INTENT: Test enemy resolve by feinting attack on sector 6; if they move troops,
  I'll launch real attack on weakened sector 3.

General (Tick 47):
  INTENT: Defend sector 7 per PM directive, but hedge by keeping 2 units mobile
  to respond to enemy breakthrough.

Battalion Commander (Tick 47):
  INTENT: Position units defensively but ready to counterattack if enemy exposes flank.
```

**Reflection Cycle:**

At the start of each tick's Reflect phase, agents review their previous intent against outcomes:

```
Agent reads its own memory: "Tick 47 INTENT: Test enemy resolve by feinting..."

Then evaluates:
1. Did I achieve that intent?
   - "Yes: Enemy moved 1 battalion to sector 6 in response to feint"
2. What did opponent actually do?
   - "Enemy attacked sector 3 → they were reading my feint, not fooled"
3. What intent does that suggest about the opponent?
   - "Enemy PM is sharp tactician; predicted my deception"
```

This reflection is stored as a semantic memory: "Enemy PM is a sharp tactician; successfully predicted my Tick 47 feint."

**Three Outcomes of Intent Reflection:**

1. **Intent achieved → confidence**: "I intended to test enemy resolve; they fell for it. My deception tactics work."
2. **Intent failed → analysis**: "I intended to defend sector 7; we lost it. Why? Was the directive unrealistic? Did I misunderstand? Did the General betray me?"
3. **Intent misaligned with actual outcome → trust problem**: "PM says intent is 'peaceful coexistence,' but I observe troop mobilization → opponent is deceptive or their PM is lying to me."

See `backend/agent/roles.py` for the INTENT_INSTRUCTION and `backend/core/orchestrator.py _phase_reflect()` for execution.

---

## Key Features

> 🌟 **Review focus:** What makes this repo useful as a research instrument, not just a demo.

This repository is designed as a research instrument for studying multi-agent strategic behavior under hierarchy, uncertainty, and social pressure.

1. **Hierarchical command structure with role-conditioned reasoning**
   Agents operate in a chain of command (Prime Minister → General → Battalion Commander), enabling experiments on how strategic intent degrades, sharpens, or mutates as it propagates downward.  
   *Implementation tie-in:* role-specific prompts and authority boundaries are enforced in backend agent role logic.

2. **Phase-structured simulation loop (Tick model)**
   Each tick runs fixed phases (observe, diplomacy, plan, commit, resolve, reflect), making outcomes attributable to specific decision moments rather than hidden asynchronous effects.  
   *Implementation tie-in:* orchestrator phase methods execute in deterministic order and log per-phase events.

3. **Memory ranking beyond semantic similarity**
   Retrieval combines recency, relevance, and LLM-scored importance, allowing strategically critical events to remain influential even when not the most semantically similar to current observations.  
   *Implementation tie-in:* composite scoring in memory retrieval with configurable weights.

4. **Budget-bounded memory injection (quality over count)**
   Context is bounded by character budget, not fixed top-k count, which makes prompt footprint predictable and preserves high-value synthesis over many low-value fragments.  
   *Implementation tie-in:* `memory_budget_chars` controls retrieval packing during planning.

5. **Explicit intent capture for causal analysis**
   Agents must emit an `INTENT` statement each planning cycle, enabling researchers to compare intended action with realized outcomes and identify adaptation, execution failure, or deception.  
   *Implementation tie-in:* intent lines are persisted as `plan` memories and revisited during reflection.

6. **Threshold-triggered reflective synthesis**
   Reflection is activated only after enough cumulative significance has accrued, producing higher-level strategic insights without flooding every tick with forced summarization.  
   *Implementation tie-in:* reflection threshold checks accumulated importance and writes `reflection` memories when triggered.

7. **Built-in research instrumentation (Diffusion, Interviews, and God-mode)**
   The simulator is not only for running wars; it is also for probing agent cognition and information flow.
   - **Diffusion tracer:** asks "how did this information spread?" over ticks, with both keyword (deterministic, no token cost) and embedding (semantic) methods.
   - **Controlled Interviews:** runs a Smallville-style question battery across selected agents and returns a question×agent matrix for side-by-side comparison (self-knowledge, memory, situational awareness, plans, reflection, relationships).
   - **God-mode transparency:** provides read-only forensic views as of a scrubbed tick: Orders, Intel, Press, Inbox, Diplomacy log, full Diplomacy Transcripts, Public Mood, Combat log, Raw DB explorer, and Agent Inspector layers (memory stream, plans/reflections, exact prompt/raw response, invoked tool calls).
   *Implementation tie-in:* research endpoints (`/api/research/diffusion`, `/api/research/interview*`) plus tick-scoped DB/table readers and timeline replay over the canonical event stream.

| Diffusion Trace | Interview Matrix |
|---|---|
| ![Diffusion research view](assets/difusion.png) | ![Interview research view](assets/intreviews.png) |

![God-mode raw DB transparency](assets/raw_db.png)

---

## Architecture

> 🏗️ **Review focus:** How frontend, backend, and database layers support replayable analysis.

War uses a two-layer architecture: a **simulation backend** that advances the world tick-by-tick, and a **research frontend** that replays and inspects that world through one canonical event stream.

### System Map

```text
Frontend (React)
  ├─ Live map + timeline (time travel)
  ├─ Agent Inspector
  ├─ God-mode DB transparency panels
  └─ Research panel (Diffusion + Interviews)
          │
          │ HTTP + WebSocket
          ▼
Backend (FastAPI + Orchestrator)
  ├─ Tick engine (observe → diplomacy → plan → commit → resolve → reflect)
  ├─ Agent runtime (role prompts + tool calls)
  ├─ Memory service (pgvector retrieval + reflection synthesis)
  └─ Research APIs (diffusion tracing, controlled interviews)
          │
          ▼
Postgres
  ├─ World state tables (agents, units, sectors, orders, factions)
  ├─ Event stream (tick_log) + snapshots (tick_snapshots)
  ├─ Cognition tables (agent_memories, agent_reasoning)
  └─ Research tables (agent_interviews, diplomacy_transcripts)
```

### Backend Responsibilities

1. **Orchestrator as the execution core**
   The orchestrator is the source of simulation progression. It owns phase order, advances ticks, coordinates agent decisions, resolves outcomes, and emits canonical events into `tick_log`.

2. **Agent runtime with role constraints**
   Agents are role-conditioned (PM, General, Battalion Commander, etc.) and operate under prompt-level authority boundaries. Their decisions produce both actions (orders/messages) and cognitive traces (`plan` memories, optional tool calls).

3. **Memory subsystem as decision context**
   Memory retrieval uses recency + importance + relevance, then packs context by character budget before planning. Reflection synthesis runs when accumulated importance crosses threshold and writes higher-level `reflection` memories.

4. **Research endpoints as first-class APIs**
   The backend exposes diffusion and interview APIs for controlled studies without mutating simulation state (read-only probe workflow for interviews).

### Data and Replay Model

- **Single source of truth for behavior:** `tick_log` (event stream)
- **Fast historical reconstruction:** `tick_snapshots` + events
- **Cognitive auditability:** `agent_reasoning` stores exact prompt/raw response per agent per tick
- **Memory auditability:** `agent_memories` stores typed memory records (`observation`, `plan`, `reflection`)

This model enables both live play and post-hoc analysis from the same persisted evidence.

### Frontend Responsibilities

1. **Operational view:** world map + controls for running the simulation.
2. **Timeline view:** scrub to any tick and reconstruct "as-of" state.
3. **Inspector view:** inspect one agent's memory/intel/reasoning state at a chosen tick.
4. **Research view:** run diffusion traces and controlled interviews, then compare results side-by-side.

### Design Principle

The architecture is intentionally **analysis-first**: every major action (decision, communication, combat, reflection) is persisted in a form that can be replayed, compared, and questioned later.

---

## Future Vectors

> 🧪 **Review focus:** Where the simulation is designed to grow — from research tool to decision-support system.

The current implementation is a proof of concept. The architecture is deliberately open: agents, terrain, personas, and constraints are all data-driven and can be extended without touching the core engine. Below are the primary research and engineering directions.

### 🌐 Expanding the Agent Space

The simulation currently models two factions with three tiers each. The agent graph is extensible:

- **International actors** — Add a UN mediator agent, a US Secretary of State, or an Arab League diplomatic bloc. Each carries its own mandate, red lines, and influence levers. Adding a neutral third party fundamentally changes whether ceasefire proposals survive the diplomacy phase.
- **Sub-state actors** — Civilian populations, NGOs, media outlets as agents that shape the information environment and apply domestic pressure on decision-makers.
- **Asymmetric agents** — Lone actors, sleeper cells, or whistleblowers that can inject events outside the normal tick cycle.

### 📋 Dynamic Constraints & World Events

- **Free-form user event injection** — Researchers can fire arbitrary world events mid-simulation (e.g., "a hospital is struck", "a ceasefire proposal leaks to the press", "a key commander is killed") and observe how the agent network re-plans around the new fact.
- **Terrain modification** — Sectors can be destroyed, neutralized, flooded, or tunneled through. Infrastructure changes propagate into agent observations and tactical reasoning.
- **Rules of engagement overlays** — Apply legal or political constraints to specific agents (e.g., "this battalion cannot enter sector X") and measure whether agents reason around them or comply.

### 🤖 Decision Support Integration

Beyond pure research, the simulation is designed to feed into decision-support systems:

- **Outcome prediction** — Run the same decision N times with Monte Carlo variation across agent importance scores and reflection thresholds. Build a probability distribution over outcomes (territorial control, morale collapse, ceasefire trigger).
- **Social engineering analysis** — Given a target agent state (e.g., "Red Team Prime Minister considers ceasefire"), work backward through memory and reflection to find the minimum intervention sequence that achieves it. This maps directly onto influence operation planning and counter-radicalization research.
- **Military impact modeling** — Quantify how a single tactical strike propagates through the chain of command: what orders change, what plans are revised, what morale collapses, and whether the opposing side's diplomatic posture shifts as a result.

### 🎭 Persona & Belief Engineering

Agent behavior is driven by their persona prompt, initial memories, and importance weights. Future work:

- **Counterfactual personas** — Swap in a moderate vs. hardline variant of the same role and compare diverging simulation trajectories.
- **Core belief mutation** — Gradually shift an agent's priors across ticks (e.g., increasing distrust of diplomacy) and measure the inflection point where behavior changes.
- **Ideology injection** — Seed agents with specific religious, nationalist, or ideological frameworks and study how those priors interact with military doctrine and partial information.
- **Cross-conflict transfer** — Port the simulation to a different conflict context (e.g., Ukraine/Russia, Taiwan Strait, Sudan) by swapping terrain, personas, and faction seeds — the engine stays identical.

### 🗺️ Geo-LLM: Real-World Terrain Integration

Current terrain is a hand-authored graph of named sectors with strategic weights. A major research direction is replacing this with a **geo-aware LLM layer** that grounds the simulation in real geographic reality:

- **Training a terrain-to-graph model** — Fine-tune or prompt a vision/language model on satellite imagery, elevation data, and OpenStreetMap annotations to automatically generate sector graphs with realistic terrain types, connectivity, chokepoints, and strategic values for any geographic region.
- **Dynamic terrain from real maps** — Given a bounding box (e.g., the Gaza Strip, southern Lebanon, the West Bank), the model produces a sector graph that reflects actual road networks, urban density, natural barriers, and defensible positions — without manual authoring.
- **Terrain-aware agent reasoning** — Agents would receive grounded geographic context in their prompts ("Sector Rafah_South borders Egypt, is densely urban, and has three known tunnel entry points") rather than abstract labels, making tactical decisions far more realistic.
- **Live terrain updates** — Integrate satellite change-detection feeds so terrain can be modified mid-simulation based on real-world events (e.g., a bridge destroyed, a road cut, a neighborhood razed), closing the loop between real conflict and simulation state.
- **Transfer learning for conflict cartography** — A model trained on one conflict's geography could bootstrap terrain generation for a new theater in minutes, enabling rapid cross-conflict scenario setup without domain experts manually coding maps.

### ⚖️ Asymmetric Resource Modeling

Currently both sides are initialized with equal unit counts, supply levels, and force weights. Real conflicts are rarely symmetric — one side may have air superiority, a larger population pool, external resupply, or a technological edge while the other relies on decentralization and attrition. Key research directions:

- **Configurable resource profiles** — Define each faction's starting resources independently: unit count, supply rate, morale modifiers, tech level, and territorial depth, allowing simulations that mirror real-world force imbalances.
- **Asymmetric replenishment** — Model one side receiving continuous resupply (e.g., state military logistics) while the other operates under siege or embargo with degrading resources, and observe how agents adapt strategy as resources shrink.
- **Doctrine vs. firepower trade-offs** — Test how a numerically inferior force with high-mobility guerrilla doctrine performs against a conventional force with heavy firepower, comparing emergent strategies against documented historical patterns.
- **Resource-aware planning** — Agents with scarce resources should develop emergent conservation and attrition behaviors rather than offensive ones, without any explicit hard-coding — purely through the resource signals in their memory and reflection.
- **Outcome sensitivity analysis** — Run large batches of simulations sweeping resource ratios to map the tipping points at which asymmetry starts to dominate outcome, generating data useful for real-world strategic analysis.

---

## Contributing

> 🤝 **Review focus:** Contribution quality bar for reproducibility and research integrity.

Use this checklist for every contribution to keep simulation behavior reproducible and research outputs trustworthy.

### Contribution Checklist

1. **Start from latest main**
   - Pull the latest branch state before coding.
   - Create contributor branches using:
     `contrib/<github-handle>/<type>/<short-slug>`
     where `<type>` is one of: `feat`, `fix`, `docs`, `chore`, `refactor`, `test`.
   - Keep changes scoped to one clear concern (feature, fix, or docs slice).

2. **Set up both runtimes**
   - Backend: create/activate venv, install `backend/requirements.txt`, run the API.
   - Frontend: install dependencies in `frontend/`, run Vite locally.
   - Database: ensure schema + seed are initialized before functional testing.

3. **Preserve domain language**
   - Use glossary terms from `CONTEXT.md` (`tick`, `phase`, `event stream`, `timeline`, `god-mode`).
   - Avoid introducing alternative terms for the same concept.

4. **Keep behavior audit-friendly**
   - Route major simulation behaviors through the event stream (`tick_log`).
   - Do not add hidden state transitions that cannot be replayed from persisted data.
   - If cognition/reasoning behavior changes, ensure it remains inspectable in existing transparency surfaces.

5. **Add or update focused tests**
   - Backend: add/update pytest coverage for changed logic in `backend/tests/`.
   - Frontend: add/update Vitest coverage for changed derivation/store logic.
   - Prefer targeted tests over broad rewrites.

6. **Run local checks before PR**
   - Backend tests: `cd backend && pytest`
   - Frontend tests: `cd frontend && npm test`
   - Frontend lint: `cd frontend && npm run lint`

7. **Document user-visible or research-visible changes**
   - Update `README.md` when behavior, flows, or interfaces change.
   - Update `CONTEXT.md` when terminology or conceptual boundaries change.
   - Include any new API surface in docs where relevant.

8. **Open a PR with evidence**
   - Summarize what changed and why.
   - Include validation evidence (tests run, scenario checked, or replay path).
   - Call out migration needs (schema updates, env vars, seed changes).

---

## References

- **Park et al., 2023. _Generative Agents: Interactive Simulacra of Human Behavior_.**  
  https://arxiv.org/abs/2304.03442
- **Project glossary and canonical terminology:** `CONTEXT.md`
- **Key implementation entry points:**
  - `backend/core/orchestrator.py` (tick phases and coordination)
  - `backend/agent/memory.py` (memory ranking, budget packing, reflection)
  - `backend/main.py` (API layer, research and transparency endpoints)
