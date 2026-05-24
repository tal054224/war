from fastapi import FastAPI

app = FastAPI()


@app.get("/")
def read_root():
    return {"Hello": "World"}


@app.post("/wake-up")
async def wake_up():
    # agent = Agent()
    # await agent.wake_up()
    return {"message": "Agent is awake"}
