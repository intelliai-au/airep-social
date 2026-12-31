"""buffer_api.py against canned replies: what is sent, and how each kind of failure reads."""

from __future__ import annotations

import json
import unittest
from unittest import mock

import requests

import buffer_api

KEY = "secret-buffer-key"


def reply(body: object, status: int = 200) -> requests.Response:
    """A real Response, so .json() and .text behave as they do live."""
    response = requests.Response()
    response.status_code = status
    response._content = (body if isinstance(body, str) else json.dumps(body)).encode()
    return response


class BufferApiTests(unittest.TestCase):
    def setUp(self) -> None:
        patcher = mock.patch.object(buffer_api.requests, "post")
        self.post = patcher.start()
        self.addCleanup(patcher.stop)

    def _create(self, body: object, status: int = 200) -> str:
        self.post.side_effect = [reply(body, status)]
        return buffer_api.create_post(KEY, {"channelId": "c1"})

    def test_create_post_sends_the_input_and_returns_the_id(self) -> None:
        ok = {"data": {"createPost": {"__typename": "PostActionSuccess", "post": {"id": 7}}}}
        self.assertEqual(self._create(ok), "7")
        (url,), sent = self.post.call_args
        self.assertEqual(url, "https://api.buffer.com")
        self.assertEqual(sent["headers"]["Authorization"], f"Bearer {KEY}")
        self.assertEqual(sent["json"]["variables"], {"input": {"channelId": "c1"}})
        self.assertIn("mutation CreatePost", sent["json"]["query"])
        self.assertGreater(sent["timeout"], 0)  # a hung Buffer must not hang the Sunday job

    def test_every_refusal_is_an_error_not_a_post(self) -> None:
        # Buffer answers a refused post with HTTP 200, so each of these must raise: a post
        # recorded in state/pushed.json without being in Buffer is never tried again.
        cases = [
            ({"data": {"createPost": {"__typename": "LimitError", "message": "queue full"}}}, 200),
            ({"data": {"createPost": {"__typename": "PostActionSuccess", "post": None}}}, 200),
            ({"data": {"createPost": None}}, 200),
            ({"errors": [{"message": "Not authorized"}]}, 200),
            ("<html>gateway</html>", 200),
            ({"message": "slow down"}, 429),
        ]
        reasons = ["queue full", "no post id", "no post id", "Not authorized", "non-JSON", "429"]
        for (body, status), reason in zip(cases, reasons, strict=True):
            with self.assertRaisesRegex(buffer_api.BufferError, reason):
                self._create(body, status)

    def test_a_network_failure_is_a_buffer_error_without_the_key(self) -> None:
        self.post.side_effect = requests.ConnectTimeout("timed out")
        with self.assertRaises(buffer_api.BufferError) as caught:
            buffer_api.create_post(KEY, {})
        self.assertIn("timed out", str(caught.exception))
        self.assertNotIn(KEY, str(caught.exception))

    def test_channels_of_every_organization_are_listed(self) -> None:
        self.post.side_effect = [
            reply({"data": {"account": {"organizations": [{"id": "o1"}, {"id": "o2"}]}}}),
            reply({"data": {"channels": [{"id": "l", "service": "linkedin", "name": "li"}]}}),
            reply(
                {
                    "data": {
                        "channels": [
                            {
                                "id": "f",
                                "service": "facebook",
                                "name": "fb",
                                "displayName": "Intelli AI",
                                "isDisconnected": True,
                            }
                        ]
                    }
                }
            ),
        ]
        first, second = buffer_api.list_channels(KEY)
        self.assertEqual((first["id"], first["name"], first["isDisconnected"]), ("l", "li", False))
        self.assertEqual(
            second,
            {
                "id": "f",
                "service": "facebook",
                "name": "Intelli AI",
                "organization_id": "o2",
                "isDisconnected": True,
            },
        )
        asked = [call.kwargs["json"].get("variables") for call in self.post.call_args_list]
        self.assertEqual(asked, [None, {"id": "o1"}, {"id": "o2"}])

    def test_sent_posts_asks_for_sent_only_and_unwraps_the_nodes(self) -> None:
        self.post.side_effect = [reply({"data": {"posts": {"edges": [{"node": {"id": "p"}}]}}})]
        self.assertEqual(buffer_api.sent_posts(KEY, "o", ["l"]), [{"id": "p"}])
        asked = self.post.call_args.kwargs["json"]["variables"]["input"]
        self.assertEqual(asked["filter"], {"status": ["sent"], "channelIds": ["l"]})


if __name__ == "__main__":
    unittest.main()
