import importlib
import os
import sys
import types
import unittest
from unittest.mock import patch


def module(name, **attributes):
    result = types.ModuleType(name)
    result.__dict__.update(attributes)
    return result


class ClientError(Exception):
    pass


class ConversationFeaturesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        dependencies = {
            "boto3": module("boto3"),
            "botocore": module("botocore"),
            "botocore.exceptions": module("botocore.exceptions", ClientError=ClientError),
            "rag_config": module("rag_config", BOT_TOKEN="", BUCKET="", KB_ID="",
                                 DATA_SOURCE_ID="", s3=None, bedrock_agent=None),
        }
        with patch.dict(sys.modules, dependencies):
            cls.memory = importlib.import_module("conversation_memory")
            cls.telegram = importlib.import_module("telegram_service")

    def test_history_limit(self):
        with patch.dict(os.environ, {"MAX_MESSAGES": "3"}):
            self.assertEqual(self.memory._max_messages(), 3)
        for value in ("0", "-1", "invalid"):
            with patch.dict(os.environ, {"MAX_MESSAGES": value}):
                with self.assertRaises(ValueError):
                    self.memory._max_messages()

    def test_response_formatting_skill_loads(self):
        from agent_skills import load_skill_content

        body = load_skill_content("response_formatting")
        self.assertTrue(body.startswith("# Response Formatting"))
        self.assertIn("<code>", body)
        self.assertIn("facts", body)
        self.assertTrue(load_skill_content("document_retrieval").startswith("# Document Retrieval"))

    def test_individual_copy_buttons(self):
        keyboard = self.telegram.copy_keyboard(
            "Registration: <code>AB123</code> Chassis: <code>A&amp;B</code>",
            [{"label": "Registration", "value": "AB123"},
             {"label": "Chassis", "value": "A&B"},
             {"label": "Missing", "value": "invented"},
             {"label": "Duplicate", "value": "AB123"}],
        )
        self.assertEqual(
            [row[0]["copy_text"]["text"] for row in keyboard["inline_keyboard"]],
            ["AB123", "A&B"],
        )

    def test_copy_length_limit(self):
        value = "x" * 257
        self.assertIsNone(self.telegram.copy_keyboard(value, [{"label": "Value", "value": value}]))

    def test_normalize_model_markup(self):
        raw = '<answer>Chassis: <code>ABC&amp;123</code></answer><parameter name="facts">[]</parameter>'
        expected = 'Chassis: <code>ABC&amp;123</code>[]'
        self.assertEqual(self.telegram.normalize_telegram_html(raw), expected)
        self.assertEqual(self.telegram.normalize_telegram_html(expected), expected)

    def test_normalize_unbalanced_markup(self):
        self.assertEqual(self.telegram.normalize_telegram_html('<b>Hello <i>world</b> & 2'),
                         '<b>Hello <i>world</i></b> &amp; 2')

    def test_remove_trailing_fact_metadata(self):
        answer = 'Registration number: <code>DL2CBF5849</code>'
        leaked = '\n\n[{"label": "Registration number", "value": "DL2CBF5849"}]'
        self.assertEqual(self.telegram.remove_trailing_fact_metadata(answer + leaked), answer)
        self.assertEqual(self.telegram.remove_trailing_fact_metadata('Values: [1, 2]'), 'Values: [1, 2]')
        self.assertEqual(self.telegram.remove_trailing_fact_metadata('Answer' + leaked), 'Answer' + leaked)

    def test_long_message_uses_plain_text(self):
        with patch.object(self.telegram, 'telegram_call') as call:
            self.telegram.send_telegram('123', '<b>' + 'x' * 4100 + '</b>')
        payload = call.call_args.args[1]
        self.assertEqual(payload['text'], 'x' * 4096)
        self.assertNotIn('parse_mode', payload)


if __name__ == "__main__":
    unittest.main()
