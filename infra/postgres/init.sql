-- Initialize required PostgreSQL extensions before schema.sql executes
CREATE EXTENSION IF NOT EXISTS timescaledb;
CREATE EXTENSION IF NOT EXISTS pgcrypto;
