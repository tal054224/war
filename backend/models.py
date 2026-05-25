from sqlalchemy import Column, String, Integer, Boolean, ForeignKey, Text
from sqlalchemy.orm import relationship
from backend.db import Base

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

    # Relationships
    faction = relationship("Faction", back_populates="agents")
