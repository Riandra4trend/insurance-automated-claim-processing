-- Extensions used by the claim triage service (also created by the app at startup when AUTO_CREATE_SCHEMA=true).
CREATE EXTENSION IF NOT EXISTS vector;   -- image embeddings for reused-photo search (CL-FR-41)
CREATE EXTENSION IF NOT EXISTS pg_trgm;  -- fuzzy search on names / claim numbers
-- Optional: Apache AGE for large link-analysis investigations (CL-FR-63). The app works without it.
-- CREATE EXTENSION IF NOT EXISTS age;
