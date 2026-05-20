import os
import asyncio
from db import db
import vertexai
from vertexai.language_models import TextGenerationModel, TextEmbeddingModel

class AgentCognitiveLoop:
    def __init__(self):
        # Initialize Vertex AI - requires GCP_PROJECT and GCP_LOCATION to be set, or run environment to have them.
        self.use_vertex = False
        try:
            # If default init works, we use Vertex
            vertexai.init() 
            self.llm = TextGenerationModel.from_pretrained("gemini-1.5-pro-preview-0409")
            self.embedder = TextEmbeddingModel.from_pretrained("text-embedding-004")
            self.use_vertex = True
            print("Vertex AI initialized successfully.")
        except Exception as e:
            print(f"Vertex AI not fully initialized, using mock LLM. Ensure you are authenticated with GCP. Error: {e}")

    async def get_embedding(self, text: str):
        if self.use_vertex:
            embeddings = self.embedder.get_embeddings([text])
            return embeddings[0].values
        # Mock 768-dim vector for pgvector if GCP isn't available
        return [0.0] * 768

    async def generate_response(self, prompt: str) -> str:
        if self.use_vertex:
            response = self.llm.predict(prompt)
            return response.text
        return "MOCK LLM RESPONSE: Awaiting further orders."

    async def run_morning_phase(self, tick: int):
        """
        Agents read intel reports, form memories, reflect, and issue new orders.
        """
        print(f"Running Morning Phase for Tick {tick}")
        agents = await db.fetch("SELECT * FROM agents")
        
        for agent in agents:
            print(f"Processing agent: {agent['name']} ({agent['role']})")
            
            # 1. Read new intelligence reports from the previous tick
            reports = await db.fetch("""
                SELECT * FROM intelligence_reports 
                WHERE tick_published = $1 AND (faction_id IS NULL OR faction_id = $2)
                AND classification_level <= $3
            """, tick - 1, agent['faction_id'], agent['clearance_level'])

            for report in reports:
                # 2. Store as an observation memory
                content = f"Intel received: {report['topic']} - {report['content']}"
                embedding = await self.get_embedding(content)
                importance = 5 # In a full setup, the LLM scores this 1-10
                
                await db.execute("""
                    INSERT INTO agent_memories (agent_id, tick_created, type, description, embedding, importance_score, last_accessed_tick)
                    VALUES ($1, $2, 'observation', $3, $4, $5, $6)
                """, agent['agent_id'], tick, content, str(embedding), importance, tick)
            
            # 3. Retrieve relevant memories
            # Example: Fetch top 5 most relevant memories based on a context query
            # We would use: ORDER BY embedding <-> $1 LIMIT 5
            
            # 4. Generate next action (Planning)
            prompt = f"You are {agent['name']}, role: {agent['role']}. System config: {agent['system_prompt']}. What are your orders for today?"
            action_thought = await self.generate_response(prompt)
            print(f"Agent {agent['name']} thought: {action_thought}")
            
            # 5. Store reflection/plan in memory
            plan_emb = await self.get_embedding(action_thought)
            await db.execute("""
                INSERT INTO agent_memories (agent_id, tick_created, type, description, embedding, importance_score, last_accessed_tick)
                VALUES ($1, $2, 'reflection', $3, $4, $5, $6)
            """, agent['agent_id'], tick, action_thought, str(plan_emb), 7, tick)
