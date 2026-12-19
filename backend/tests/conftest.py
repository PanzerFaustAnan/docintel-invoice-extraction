"""Shared test setup.

Database tests use a real PostgreSQL (with pgvector). Point TEST_DATABASE_URL at it,
or the tests that need a database are skipped.
"""
import os

import pytest

TEST_DB = os.getenv("TEST_DATABASE_URL")
if TEST_DB:
    os.environ["DATABASE_URL"] = TEST_DB  # must be set before app.config is imported


requires_db = pytest.mark.skipif(not TEST_DB, reason="TEST_DATABASE_URL not set")
