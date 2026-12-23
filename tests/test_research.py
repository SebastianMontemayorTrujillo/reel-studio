"""Check research outputs without contacting the external services."""

import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

from scripts import ig_scrape, post_media, rank_outliers


class ResearchTests(unittest.TestCase):
    @patch.dict(os.environ, APIFY_TOKEN="test")
    @patch.object(ig_scrape, "run_actor")
    def test_research_outputs_cannot_replace_inputs(self, actor):
        with tempfile.TemporaryDirectory() as folder:
            for script, name, content, flags in [
                (ig_scrape, "handles.md", "@example", ["--handles-file", "handles.md", "--out", "handles.md"]),
                (rank_outliers, "picks.json", '[{"likesCount": 1}]', ["picks.json"]),
                (post_media, "breakdown_manifest.json", "[]", ["breakdown_manifest.json"]),
            ]:
                path = Path(folder) / name
                path.write_text(content, encoding="utf-8")
                error = io.StringIO()
                with self.subTest(script=script.__name__), patch.object(script, "PROJECT_ROOT", path.parent), \
                        patch.object(sys, "argv", [script.__name__, *flags]), redirect_stderr(error):
                    with self.assertRaises(SystemExit):
                        script.main()
                    self.assertIn("separate", error.getvalue())
                    self.assertEqual(path.read_text(encoding="utf-8"), content)
        actor.assert_not_called()
