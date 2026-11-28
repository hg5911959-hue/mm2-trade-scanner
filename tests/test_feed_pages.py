import json

from test_support import IsolatedDataTestCase

import scanner
from tools.feed_pages import _extract_balanced_json_object


class BalancedJsonObjectTests(IsolatedDataTestCase):
    def test_extracts_nested_object_and_ignores_braces_in_strings(self):
        payload = json.dumps({
            "initialPage": {"items": [{"name": 'brace } and quote " ok'}]}
        }) + " trailing"
        expected = {"items": [{"name": 'brace } and quote " ok'}]}
        self.assertEqual(
            _extract_balanced_json_object(payload, '"initialPage":'),
            expected,
        )

    def test_preserves_scanner_compatibility_alias(self):
        self.assertIs(scanner._extract_balanced_json_object, _extract_balanced_json_object)

    def test_returns_none_when_marker_or_object_is_missing(self):
        self.assertIsNone(_extract_balanced_json_object('{"items":[]}', '"initialPage":'))
        self.assertIsNone(_extract_balanced_json_object('"initialPage": no-object', '"initialPage":'))

    def test_returns_none_for_unbalanced_or_invalid_json(self):
        self.assertIsNone(_extract_balanced_json_object('"initialPage":{"items":[}', '"initialPage":'))
        self.assertIsNone(_extract_balanced_json_object('"initialPage":{bad}', '"initialPage":'))


if __name__ == "__main__":
    import unittest

    unittest.main()
