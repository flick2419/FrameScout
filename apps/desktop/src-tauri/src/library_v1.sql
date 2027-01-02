CREATE TABLE runs (
  id TEXT PRIMARY KEY,
  signature TEXT NOT NULL,
  source TEXT NOT NULL,
  model TEXT NOT NULL,
  status TEXT NOT NULL,
  frames INTEGER,
  warning INTEGER NOT NULL,
  terms TEXT NOT NULL,
  details TEXT NOT NULL
) STRICT;
CREATE INDEX runs_by_source ON runs(source, id);
CREATE TABLE crossings (
  run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED,
  frame INTEGER NOT NULL,
  ordinal INTEGER NOT NULL,
  track_id INTEGER NOT NULL,
  label TEXT NOT NULL,
  direction TEXT NOT NULL,
  PRIMARY KEY (run_id, frame, ordinal)
) STRICT, WITHOUT ROWID;
PRAGMA user_version=1;
