"""WebSocket credentials must be supplied in the first frame, never the URL."""
from __future__ import annotations

import unittest

from fastapi.testclient import TestClient

from app.main import app


class WebSocketAuthTests(unittest.TestCase):
    def test_legacy_query_token_is_ignored_without_first_frame_token(self):
        client = TestClient(app)
        with client.websocket_connect("/ws/chat/1?token=must-not-be-read") as websocket:
            websocket.send_json({"type": "auth"})
            message = websocket.receive_json()

        self.assertEqual(message["type"], "error")
        self.assertEqual(message["message"], "未提供认证令牌")


if __name__ == "__main__":
    unittest.main()
