"""The HTML teardown site: one configurable package, generated from a subject folder's evidence.

Entry points: `teardown-kit site build|check|selftest` (see cli.py); the page modules are imported only after the subject's
`site.toml` has been bound (build.py does that), because they read the evidence once and hold it for the build.
"""
