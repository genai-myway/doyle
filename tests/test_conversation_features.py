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


if __name__ == "__main__":
    unittest.main()
