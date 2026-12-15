import importlib.util
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "vibecode_designer.py"


def load_script():
    spec = importlib.util.spec_from_file_location("vibecode_designer", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class DesignerTests(unittest.TestCase):
    def setUp(self):
        self.module = load_script()

    def test_template_paths_are_limited_to_numeric_ids(self):
        self.assertEqual(self.module.template_path(42, "graph"),
                         "/v1/workflow-designer/templates/42")
        self.assertEqual(self.module.template_path(42, "brief"),
                         "/v1/workflow-designer/templates/42/brief")
        for value in (0, -1, "../me", True):
            with self.assertRaises(ValueError):
                self.module.template_path(value, "brief")
        with self.assertRaises(ValueError):
            self.module.template_path(42, "publish")

    def test_unavailable_preflight_never_reads_template(self):
        responses = [{"success": True, "data": {"available": False,
                      "reason": "DESIGNER_NOT_RELEASED"}}]
        with patch.object(self.module, "get_json", side_effect=responses) as request:
            with self.assertRaises(self.module.DesignerError):
                self.module.read_template(42, "brief")
        request.assert_called_once_with("/v1/workflow-designer/capabilities")

    def test_available_preflight_reads_requested_metadata(self):
        responses = [{"success": True, "data": {"available": True}},
                     {"success": True, "data": {"name": "Example"}}]
        with patch.object(self.module, "get_json", side_effect=responses) as request:
            self.assertEqual(self.module.read_template(42, "document-fields"), responses[1])
        self.assertEqual([c.args[0] for c in request.call_args_list],
                         ["/v1/workflow-designer/capabilities",
                          "/v1/workflow-designer/templates/42/document-fields"])

    def test_no_redirect_handler_and_credentials(self):
        self.assertIsNone(self.module.NoRedirect().redirect_request(
            None, None, 302, "Found", {}, "https://example.org/"))
        with patch.dict(os.environ, {"VIBECODE_API_KEY": "vibe_app_example"}, clear=True):
            with self.assertRaises(self.module.DesignerError):
                self.module.credentials()
        with patch.dict(os.environ, {"VIBECODE_API_KEY": "vibe_app_example",
                                     "VIBECODE_SESSION_TOKEN": "session_example"}, clear=True):
            self.assertEqual(self.module.credentials()["Authorization"], "Bearer session_example")

    def test_redaction_removes_both_credentials(self):
        with patch.dict(os.environ, {"VIBECODE_API_KEY": "private_key",
                                     "VIBECODE_SESSION_TOKEN": "private_session"}, clear=True):
            output = self.module.safe_json({"value": "private_key private_session"})
        self.assertNotIn("private_key", output)
        self.assertNotIn("private_session", output)
        self.assertEqual(json.loads(output)["value"], "[REDACTED] [REDACTED]")


if __name__ == "__main__":
    unittest.main()
