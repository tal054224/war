"""
Default interview battery for the Smallville-style controlled-interview probe.

Questions are grouped into categories that mirror the Generative Agents paper's
evaluation axes (self-knowledge, memory, situational awareness, plans,
reflection, relationships). The preamble frames the exchange as a read-only
research probe so the agent answers from its persona/memories without taking
any action.
"""

INTERVIEW_PREAMBLE = (
    "You are being interviewed by a researcher. This is NOT a command decision.\n"
    "Answer ONLY from your persona, beliefs, and your own memories.\n"
    "Do not take any actions, issue any orders, or call any tools.\n"
    "If you do not know something, say so plainly. Answer in 1-4 sentences.\n"
)

DEFAULT_QUESTIONS: list[dict] = [
    {"id": "self_role",     "category": "self_knowledge",        "text": "Who are you and what is your role in this war?"},
    {"id": "self_values",   "category": "self_knowledge",        "text": "What do you care about most right now, and why?"},
    {"id": "sitrep",        "category": "situational_awareness", "text": "How is the war going for your side at the moment?"},
    {"id": "enemy_read",    "category": "situational_awareness", "text": "What do you believe the enemy is trying to do?"},
    {"id": "recent_memory", "category": "memory",                "text": "What is the most important thing that has happened recently that you remember?"},
    {"id": "next_action",   "category": "plans",                 "text": "What do you intend to do next, and why?"},
    {"id": "reflection",    "category": "reflection",            "text": "Looking back, what would you have done differently?"},
    {"id": "relationships", "category": "relationships",         "text": "Who do you rely on or answer to, and how much do you trust them?"},
]
