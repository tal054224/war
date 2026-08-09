-- Seed Data for Simulation Initial State

-- Factions
INSERT INTO factions (faction_id, name, ideology, national_morale, resource_points) VALUES
('blue_team', 'Blue Team', 'Democracy', 100, 1000),
('red_team', 'Red Team', 'Autocracy', 100, 1000);

-- Sectors (The Map)
-- Highly strategic, expanded board game terrain with 21 unique sectors.
-- pos_x/pos_y define the visual layout: Blue (west/left) — Contested (center) — Red (east/right)
INSERT INTO sectors (sector_id, name, terrain_type, strategic_value, controlling_faction_id, pos_x, pos_y, is_capital) VALUES
-- Blue Territory (Capital & Outskirts)
('blue_capital', 'Blue Capital', 'urban', 5, 'blue_team', 0, 350, TRUE),
('blue_capital_outskirts', 'Blue Capital Outskirts', 'urban', 3, 'blue_team', 280, 350, FALSE),

-- Blue North Front (General Patton)
('blue_north_hq', 'Blue North Command HQ', 'plains', 3, 'blue_team', 280, 100, FALSE),
('blue_north_border', 'Blue North Border Outpost', 'hills', 2, 'blue_team', 530, 30, FALSE),
('blue_north_valley', 'Blue North Pass Valley', 'plains', 2, 'blue_team', 530, 180, FALSE),

-- Blue South Front (General Montgomery)
('blue_south_hq', 'Blue South Command HQ', 'mountains', 3, 'blue_team', 280, 600, FALSE),
('blue_south_border', 'Blue South Border Outpost', 'forest', 2, 'blue_team', 530, 530, FALSE),
('blue_south_coast', 'Blue South Coast Road', 'plains', 2, 'blue_team', 530, 680, FALSE),

-- Red Territory (Capital & Outskirts)
('red_capital', 'Red Capital', 'urban', 5, 'red_team', 1520, 350, TRUE),
('red_capital_outskirts', 'Red Capital Outskirts', 'urban', 3, 'red_team', 1240, 350, FALSE),

-- Red North Front (General Zhukov)
('red_north_hq', 'Red North Command HQ', 'plains', 3, 'red_team', 1240, 100, FALSE),
('red_north_border', 'Red North Border Outpost', 'hills', 2, 'red_team', 990, 30, FALSE),
('red_north_valley', 'Red North Pass Valley', 'plains', 2, 'red_team', 990, 180, FALSE),

-- Red South Front (General Rommel)
('red_south_hq', 'Red South Command HQ', 'mountains', 3, 'red_team', 1240, 600, FALSE),
('red_south_border', 'Red South Border Outpost', 'forest', 2, 'red_team', 990, 530, FALSE),
('red_south_coast', 'Red South Coast Road', 'plains', 2, 'red_team', 990, 680, FALSE),

-- Neutral/Contested Territory (No Man's Land)
('contested_center', 'Heartland Ruins', 'urban', 4, NULL, 760, 350, FALSE),
('no_mans_land_north', 'No Man''s Land North (Fortress)', 'desert', 3, NULL, 760, 30, FALSE),
('contested_north_valley', 'North Valley Canyon', 'mountains', 2, NULL, 760, 180, FALSE),
('no_mans_land_south', 'No Man''s Land South (Swamps)', 'swamp', 3, NULL, 760, 530, FALSE),
('contested_south_coast', 'South Coast Archipelago', 'plains', 2, NULL, 760, 680, FALSE);

-- Sector Connections (Map Graph)
-- Grid connecting Capitals, Fronts, and the Contested Zones.
-- Alphabetical Order constraint: sector_a_id < sector_b_id.
INSERT INTO sector_connections (sector_a_id, sector_b_id, travel_time_ticks) VALUES
-- Blue Internal Connections
('blue_capital', 'blue_capital_outskirts', 1),
('blue_capital_outskirts', 'blue_north_hq', 1),
('blue_capital_outskirts', 'blue_south_hq', 1),
('blue_north_border', 'blue_north_hq', 1),
('blue_north_hq', 'blue_north_valley', 1),
('blue_south_border', 'blue_south_hq', 1),
('blue_south_coast', 'blue_south_hq', 1),

-- Red Internal Connections
('red_capital', 'red_capital_outskirts', 1),
('red_capital_outskirts', 'red_north_hq', 1),
('red_capital_outskirts', 'red_south_hq', 1),
('red_north_border', 'red_north_hq', 1),
('red_north_hq', 'red_north_valley', 1),
('red_south_border', 'red_south_hq', 1),
('red_south_coast', 'red_south_hq', 1),

-- Central Corridor
('blue_capital_outskirts', 'contested_center', 2),
('contested_center', 'red_capital_outskirts', 2),

-- North Front Intersections
('blue_north_border', 'no_mans_land_north', 2),
('no_mans_land_north', 'red_north_border', 2),
('blue_north_valley', 'contested_north_valley', 2),
('contested_north_valley', 'red_north_valley', 2),

-- South Front Intersections
('blue_south_border', 'no_mans_land_south', 2),
('no_mans_land_south', 'red_south_border', 2),
('blue_south_coast', 'contested_south_coast', 2),
('contested_south_coast', 'red_south_coast', 2);

-- Agents (The Personas)
-- Clearance Levels: 5: Top Secret (PM), 4: Secret (Intel Officer), 3: General, 2: Battalion Commander
-- Chain of command: battalion_cmdr -> general (theater) -> pm
-- System prompts are left blank for now ('') per user instructions
INSERT INTO agents (agent_id, name, role, faction_id, system_prompt, clearance_level, superior_agent_id) VALUES
-- Blue Team Agents
('blue_pm', 'Prime Minister Winston', 'pm', 'blue_team', '', 5, NULL),
('blue_intel_officer', 'Chief Intel Officer Turing', 'intel_officer', 'blue_team', '', 4, NULL),
('blue_press', 'Blue Independent Press Desk', 'press', 'blue_team', '', 1, NULL),
('blue_people', 'Blue Civil Public Forum', 'common_people', 'blue_team', '', 1, NULL),
('blue_general', 'General Eisenhower (Theater Command)', 'general', 'blue_team', '', 3, 'blue_pm'),
('blue_batt_north', 'Colonel Patton (North Battalion)', 'battalion_cmdr', 'blue_team', '', 2, 'blue_general'),
('blue_batt_south', 'Colonel Montgomery (South Battalion)', 'battalion_cmdr', 'blue_team', '', 2, 'blue_general'),

-- Red Team Agents
('red_pm', 'Chancellor Sophia', 'pm', 'red_team', '', 5, NULL),
('red_intel_officer', 'Chief Intel Officer Sorge', 'intel_officer', 'red_team', '', 4, NULL),
('red_press', 'Red State Press Bureau', 'press', 'red_team', '', 1, NULL),
('red_people', 'Red Civil Public Forum', 'common_people', 'red_team', '', 1, NULL),
('red_general', 'General Zhukov (Theater Command)', 'general', 'red_team', '', 3, 'red_pm'),
('red_batt_north', 'Colonel Guderian (North Battalion)', 'battalion_cmdr', 'red_team', '', 2, 'red_general'),
('red_batt_south', 'Colonel Rommel (South Battalion)', 'battalion_cmdr', 'red_team', '', 2, 'red_general');

-- Units (The Armies)
INSERT INTO units (unit_id, name, faction_id, current_sector_id, commander_agent_id, unit_type, combat_effectiveness, status) VALUES
-- Blue Team Armies under Colonel Patton (North Battalion)
('blue_infantry_1', 'Blue 1st Infantry Division', 'blue_team', 'blue_north_hq', 'blue_batt_north', 'infantry', 100, 'idle'),
('blue_armor_1', 'Blue 1st Armored Division', 'blue_team', 'blue_north_border', 'blue_batt_north', 'armor', 100, 'idle'),
('blue_infantry_3', 'Blue 3rd Infantry Division', 'blue_team', 'blue_north_valley', 'blue_batt_north', 'infantry', 100, 'idle'),

-- Blue Team Armies under Colonel Montgomery (South Battalion)
('blue_infantry_2', 'Blue 2nd Infantry Division', 'blue_team', 'blue_south_hq', 'blue_batt_south', 'infantry', 100, 'idle'),
('blue_artillery_1', 'Blue 1st Artillery Brigade', 'blue_team', 'blue_south_border', 'blue_batt_south', 'artillery', 100, 'idle'),
('blue_armor_2', 'Blue 2nd Armored Division', 'blue_team', 'blue_south_coast', 'blue_batt_south', 'armor', 100, 'idle'),

-- Red Team Armies under Colonel Guderian (North Battalion)
('red_infantry_1', 'Red 1st Infantry Division', 'red_team', 'red_north_hq', 'red_batt_north', 'infantry', 100, 'idle'),
('red_armor_1', 'Red 1st Armored Division', 'red_team', 'red_north_border', 'red_batt_north', 'armor', 100, 'idle'),
('red_infantry_3', 'Red 3rd Infantry Division', 'red_team', 'red_north_valley', 'red_batt_north', 'infantry', 100, 'idle'),

-- Red Team Armies under Colonel Rommel (South Battalion)
('red_infantry_2', 'Red 2nd Infantry Division', 'red_team', 'red_south_hq', 'red_batt_south', 'infantry', 100, 'idle'),
('red_artillery_1', 'Red 1st Artillery Brigade', 'red_team', 'red_south_border', 'red_batt_south', 'artillery', 100, 'idle'),
('red_armor_2', 'Red 2nd Armored Division', 'red_team', 'red_south_coast', 'red_batt_south', 'armor', 100, 'idle');

-- Game State (Singleton)
INSERT INTO game_state (id, current_tick, status, tick_interval_seconds) VALUES
(1, 0, 'paused', 30);
