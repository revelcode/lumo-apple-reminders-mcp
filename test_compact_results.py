"""Use synthetic data only. No access to any connected application."""
import json
import os
import unittest
from unittest.mock import patch

from mcp.types import ImageContent, TextContent
from pydantic_core import to_json

import compact_results as fmt


def block(value):
    return TextContent(type="text", text=to_json(value, indent=2).decode())


class CompactResults(unittest.TestCase):
    def test_client_modes(self):
        for name, parent, expected in [
            ("auto", True, True), ("auto", False, False), ("portable", True, False),
            ("structured", False, True), ("typo", True, False),
        ]:
            with patch.dict(os.environ, LUMO_MCP_OUTPUT=name), patch.object(fmt, "_lumo_parent", return_value=parent):
                self.assertEqual(fmt.structured_mode(), expected)

    def test_preserve_values_and_output_contract(self):
        a = {"name": 'Line 1\n  🎂 "Café"\t\\', "id": "00001", "next": None, "value": [True, 12.5, -0.0]}
        b = {"confirmation": "A B", "preview_id": "abc", "warning": "Do not repeat"}
        for blocks, data in [([block(a)], a), ([block(a), block(b)], {"result": [a, b]})]:
            raw = (blocks, data)
            compact, kept = fmt.compact_result(raw)
            self.assertIs(kept, data)
            self.assertEqual([json.loads(x.text) for x in compact], [json.loads(x.text) for x in blocks])
            self.assertNotIn("\n", compact[0].text)
            self.assertEqual(fmt.compact_result(raw, structured=True), ([], data))
        self.assertEqual(json.loads(fmt.compact_result([block(a)], structured=True)[0].text), a)
        self.assertEqual(fmt.compact_result(([], {"result": []}), structured=True), ([], {"result": []}))

    def test_never_drop_distinct_data(self):
        a, b = {"x": 1}, {"x": True}
        for raw in [
            ([block(a)], b), ([block(a)], {"x": 1.0}),
            ([block(a), block(b)], {"result": [b, a]}),
            ([block(a)], {"result": [a], "warning": "More"}),
        ]:
            self.assertTrue(fmt.compact_result(raw, structured=True)[0])
        for other in [
            ImageContent(type="image", data="/9j/2Q==", mimeType="image/jpeg"),
            TextContent(type="text", text="Please verify"),
            TextContent(type="text", text='{"x":2,"x":1}'),
            TextContent(type="text", text=block(a).text, annotations={"priority": 0.8}),
        ]:
            raw = ([block(a), other], {"result": [a, a]})
            self.assertIs(fmt.compact_result(raw, structured=True), raw)
