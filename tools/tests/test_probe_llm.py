from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

TOOLS = Path(__file__).resolve().parent.parent
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import probe_llm   # noqa: E402


class ProbeResolve(unittest.TestCase):
    def test_env_source_is_paths_not_secret_values(self):
        with tempfile.TemporaryDirectory() as temp:
            env_path = Path(temp) / ".env"
            env_path.write_text("AGENT_API_KEY=sk-secret-value\n", encoding="utf-8")
            with mock.patch.object(probe_llm, "ENV_CANDIDATES", [env_path]):
                base, key, model, paths = probe_llm.resolve(
                    SimpleNamespace(base_url="", api_key="", model=""))
        self.assertEqual(key, "sk-secret-value")
        self.assertEqual(paths, [env_path])
        # 配置来源只返回路径，绝不能把 key 带进日志
        self.assertNotIn("sk-secret-value", repr(paths))
        self.assertTrue(base.startswith("https://"))
        self.assertEqual(model, "qwen-plus")


if __name__ == "__main__":
    unittest.main()