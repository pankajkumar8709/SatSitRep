"""Connectivity check for the configured Neon database. Prints no secrets."""
from sqlalchemy import text

import app.envload  # noqa: F401
from app.db.session import admin_engine

with admin_engine().connect() as c:
    print("connected:", tuple(c.execute(text("select current_user, current_database()")).one()))
    print("server:", c.execute(text("show server_version")).scalar())
    print("postgis available:", c.execute(text("select default_version from pg_available_extensions where name='postgis'")).scalar())
    print("postgis installed:", c.execute(text("select extversion from pg_extension where extname='postgis'")).scalar())
    print("events table exists:", c.execute(text("select to_regclass('public.events') is not null")).scalar())