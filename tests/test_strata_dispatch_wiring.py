import ast
import unittest
from pathlib import Path

SOURCE = Path(__file__).parents[1] / "agent" / "conversation_loop.py"
TREE = ast.parse(SOURCE.read_text())


class DispatchWiringTests(unittest.TestCase):
    def test_witness_is_created_inside_actual_dispatch_callback(self):
        callbacks = [n for n in ast.walk(TREE) if isinstance(n, ast.FunctionDef) and n.name == "_perform_api_call"]
        self.assertEqual(len(callbacks), 1)
        callback = callbacks[0]
        calls = [n for n in ast.walk(callback) if isinstance(n, ast.Call)]
        prepare = [n for n in calls if isinstance(n.func, ast.Name) and n.func.id == "prepare_dispatch"]
        self.assertEqual(len(prepare), 1)
        fields = {k.arg for k in prepare[0].keywords}
        self.assertTrue({"home", "session", "turn", "request_id", "provider", "endpoint", "model", "api_mode"}.issubset(fields))

    def test_callback_is_wrapped_by_execution_middleware(self):
        calls = [n for n in ast.walk(TREE) if isinstance(n, ast.Call)]
        wrapped = [n for n in calls if isinstance(n.func, ast.Name) and n.func.id == "run_llm_execution_middleware"]
        self.assertEqual(len(wrapped), 1)
        self.assertGreaterEqual(len(wrapped[0].args), 2)
        self.assertIsInstance(wrapped[0].args[1], ast.Name)
        self.assertEqual(wrapped[0].args[1].id, "_perform_api_call")


if __name__ == "__main__":
    unittest.main()
