from sqlalchemy import Column, String, Integer, Boolean, ForeignKey, Text, DateTime, JSON
from sqlalchemy.orm import relationship
from pgvector.sqlalchemy import Vector
from core.db import Base


class Faction(Base):
    __tablename__ = "factions"

    faction_id = Column(String(50), primary_key=True)
    name = Column(String(100), nullable=False)
    ideology = Column(String(100))
    national_morale = Column(Integer, default=100)
    resource_points = Column(Integer, default=1000)

    # Relationships
    sectors = relationship("Sector", back_populates="controlling_faction")
    units = relationship("Unit", back_populates="faction")
    agents = relationship("Agent", back_populates="faction")


class Sector(Base):
    __tablename__ = "sectors"

    sector_id = Column(String(50), primary_key=True)
    name = Column(String(100), nullable=False)
    terrain_type = Column(String(50), nullable=False)
    strategic_value = Column(Integer, default=1)
    controlling_faction_id = Column(String(50), ForeignKey("factions.faction_id"))
    pos_x = Column(Integer, nullable=False, default=0)
    pos_y = Column(Integer, nullable=False, default=0)
    is_capital = Column(Boolean, default=False)

    # Relationships
    controlling_faction = relationship("Faction", back_populates="sectors")
    units = relationship("Unit", back_populates="current_sector")


class SectorConnection(Base):
    __tablename__ = "sector_connections"

    sector_a_id = Column(String(50), ForeignKey("sectors.sector_id"), primary_key=True)
    sector_b_id = Column(String(50), ForeignKey("sectors.sector_id"), primary_key=True)
    travel_time_ticks = Column(Integer, default=1)


class Unit(Base):
    __tablename__ = "units"

    unit_id = Column(String(50), primary_key=True)
    name = Column(String(100), nullable=False)
    faction_id = Column(String(50), ForeignKey("factions.faction_id"))
    current_sector_id = Column(String(50), ForeignKey("sectors.sector_id"))
    commander_agent_id = Column(String(50))
    unit_type = Column(String(50))
    combat_effectiveness = Column(Integer, default=100)
    status = Column(String(50), default="idle")

    # Relationships
    faction = relationship("Faction", back_populates="units")
    current_sector = relationship("Sector", back_populates="units")


class Agent(Base):
    __tablename__ = "agents"

    agent_id = Column(String(50), primary_key=True)
    name = Column(String(100), nullable=False)
    role = Column(String(50), nullable=False)
    faction_id = Column(String(50), ForeignKey("factions.faction_id"))
    system_prompt = Column(Text, nullable=False)
    clearance_level = Column(Integer, default=1)
    superior_agent_id = Column(String(50), ForeignKey("agents.agent_id"))  # Chain of command: battalion_cmdr -> general -> pm
    memory_budget_chars = Column(Integer)  # Per-agent cap on retrieved-memory chars at plan time (NULL -> env/default)

    # Relationships
    faction = relationship("Faction", back_populates="agents")


class AgentMemory(Base):
    """Maps to the agent_memories table — the core memory stream for every agent."""
    __tablename__ = "agent_memories"

    memory_id = Column(Integer, primary_key=True, autoincrement=True)
    agent_id = Column(String(50), ForeignKey("agents.agent_id"))
    tick_created = Column(Integer, nullable=False)
    type = Column(String(50), nullable=False)  # 'observation', 'reflection', 'directive', 'plan'
    description = Column(Text, nullable=False)
    embedding = Column(Vector(768))  # Vertex AI text-embedding-004 produces 768-dim vectors
    importance_score = Column(Integer)
    last_accessed_tick = Column(Integer)

    # Relationships
    agent = relationship("Agent")


class IntelligenceReport(Base):
    """Maps to the intelligence_reports table — the communication hub / message bus."""
    __tablename__ = "intelligence_reports"

    report_id = Column(Integer, primary_key=True, autoincrement=True)
    tick_published = Column(Integer, nullable=False)
    classification_level = Column(Integer, nullable=False)
    faction_id = Column(String(50))
    sender_agent_id = Column(String(50))
    target_agent_id = Column(String(50))
    topic = Column(String(50))
    content = Column(Text, nullable=False)
    is_priority = Column(Boolean, nullable=False, default=False)


class ActiveOrder(Base):
    """Maps to the active_orders table — time-delayed action queue."""
    __tablename__ = "active_orders"

    order_id = Column(Integer, primary_key=True, autoincrement=True)
    tick_issued = Column(Integer, nullable=False)
    agent_id = Column(String(50), nullable=False)
    unit_id = Column(String(50), ForeignKey("units.unit_id"))
    action_type = Column(String(50), nullable=False)
    target_sector_id = Column(String(50), ForeignKey("sectors.sector_id"))
    ticks_remaining = Column(Integer, nullable=False)
    status = Column(String(50), default="pending")


class GameState(Base):
    """Singleton row tracking the simulation clock and status."""
    __tablename__ = "game_state"

    id = Column(Integer, primary_key=True, default=1)
    current_tick = Column(Integer, default=0)
    status = Column(String(20), default="paused")
    winner_faction_id = Column(String(50), ForeignKey("factions.faction_id"))
    tick_interval_seconds = Column(Integer, default=30)
    started_at = Column(DateTime)
    last_tick_at = Column(DateTime)


class TickLog(Base):
    """Structured event log per tick/phase for debugging and frontend replay."""
    __tablename__ = "tick_log"

    log_id = Column(Integer, primary_key=True, autoincrement=True)
    tick = Column(Integer, nullable=False)
    phase = Column(String(20), nullable=False)
    agent_id = Column(String(50))
    event_type = Column(String(50))
    detail = Column(JSON, nullable=False)
    created_at = Column(DateTime)


class TickSnapshot(Base):
    """Per-tick world snapshot (ADR 0001): full world captured as of each tick."""
    __tablename__ = "tick_snapshots"

    tick = Column(Integer, primary_key=True)
    world = Column(JSON, nullable=False)
    created_at = Column(DateTime)
