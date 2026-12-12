"""Live leaderboard: hub broadcast + unauthenticated socket rejection."""
import asyncio
import unittest

from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.main import app
from app.modules.game.realtime import LeaderboardHub


class HubBroadcastTestCase(unittest.TestCase):
    def test_broadcast_reaches_all_subscribers(self):
        async def scenario():
            hub = LeaderboardHub()
            first = await hub.connect()
            second = await hub.connect()
            payload = {"type": "leaderboard", "entries": [{"rank": 1}]}
            await hub.broadcast(payload)
            self.assertEqual(await first.get(), payload)
            self.assertEqual(await second.get(), payload)
            hub.disconnect(first)
            self.assertEqual(hub.subscriber_count, 1)

        asyncio.run(scenario())


class WebSocketAuthTestCase(unittest.TestCase):
    def test_socket_without_cookie_is_rejected(self):
        client = TestClient(app, raise_server_exceptions=False)
        with self.assertRaises(WebSocketDisconnect) as caught:
            with client.websocket_connect("/game/leaderboard/live") as ws:
                ws.receive_json()
        self.assertEqual(caught.exception.code, 4401)


if __name__ == "__main__":
    unittest.main()
