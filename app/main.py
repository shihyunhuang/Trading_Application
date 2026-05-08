from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.core.database import engine


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup — verify DB connection
    async with engine.connect() as conn:
        await conn.run_sync(lambda _: None)  # ping
    print("Starting Trading Analysis App... DB connected.")
    yield
    # Shutdown — close connection pool
    await engine.dispose()
    print("Shutting down... DB connection closed.")


app = FastAPI(
    title="Trading Analysis",
    description="Personal US Stock Analysis Tool",
    version="0.1.0",
    lifespan=lifespan,
)


@app.get("/health")
async def health_check():
    return {"status": "ok"}
