"""Static release gates for XSS and deployment hardening configuration."""

from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


class FrontendDeploySecurityTests(unittest.TestCase):
    def test_mermaid_output_is_strict_and_sanitized_before_v_html(self):
        workflow = (
            ROOT / "admin_frontend/src/views/workflows/index.vue"
        ).read_text(encoding="utf-8")
        sanitizer = (
            ROOT / "admin_frontend/src/utils/mermaidSecurity.ts"
        ).read_text(encoding="utf-8")
        self.assertIn("securityLevel: 'strict'", workflow)
        self.assertNotIn("securityLevel: 'loose'", workflow)
        self.assertIn("sanitizeMermaidSvg(svg)", workflow)
        self.assertIn("DOMPurify.sanitize", sanitizer)
        self.assertIn("foreignObject", sanitizer)

    def test_deploy_requires_known_host_and_hides_api_schema(self):
        push = (ROOT / "deploy/push.sh").read_text(encoding="utf-8")
        update = (
            ROOT / "deploy/server_update.sh"
        ).read_text(encoding="utf-8")
        self.assertNotIn("StrictHostKeyChecking=no", push)
        self.assertIn("StrictHostKeyChecking=yes", push)
        self.assertIn("HostKeyAlias", push)
        self.assertIn("location = /docs { return 404; }", update)
        self.assertIn("location = /openapi.json { return 404; }", update)
        self.assertIn("Strict-Transport-Security", update)
        self.assertIn("Content-Security-Policy", update)
        self.assertIn("umask 077", update)
        self.assertIn("chmod 600 .env", update)


if __name__ == "__main__":
    unittest.main()
