"""In-process pub/sub for the live leaderboard.

The app runs as a single Uvicorn process (Render free plan), so subscribers
live in memory. ``publish_leaderboard`` is safe to call from sync endpoint
threads: it schedules the broadcast on the event loop captured at connect
time and is a no-op when nobody is subscribed.
"""
import asyncio
import logging

logger = logging.getLogger(__name__)


class LeaderboardHub:
    def __init__(self):
        self._queues: set[asyncio.Queue] = set()
        self.loop: asyncio.AbstractEventLoop | None = None

    async def connect(self) -> asyncio.Queue:
        self.loop = asyncio.get_running_loop()
        queue: asyncio.Queue = asyncio.Queue(maxsize=10)
        self._queues.add(queue)
        return queue

    def disconnect(self, queue: asyncio.Queue) -> None:
        self._queues.discard(queue)

    @property
    def subscriber_count(self) -> int:
        return len(self._queues)

    async def broadcast(self, payload: dict) -> None:
        for queue in list(self._queues):
            try:
                queue.put_nowait(payload)
            except asyncio.QueueFull:
                try:
                    queue.get_nowait()
                    queue.put_nowait(payload)
                except Exception:
                    self._queues.discard(queue)
            except Exception:
                self._queues.discard(queue)


hub = LeaderboardHub()


def leaderboard_snapshot() -> list:
    from app.db.session import SessionLocal
    from app.modules.game.services.leaderboard_service import get_leaderboard

    db = SessionLocal()
    try:
        return get_leaderboard(db, scope="lifetime", limit=10)
    finally:
        db.close()


def publish_leaderboard() -> None:
    """Broadcast the current standings to live subscribers (no-op if none)."""
    if hub.loop is None or hub.subscriber_count == 0:
        return
    try:
        payload = {"type": "leaderboard", "entries": leaderboard_snapshot()}
        asyncio.run_coroutine_threadsafe(hub.broadcast(payload), hub.loop)
    except Exception as exc:
        logger.warning("Leaderboard publish failed: %s", type(exc).__name__)
