PRAGMA foreign_keys = ON;
CREATE TABLE runs (
 id TEXT PRIMARY KEY, request_key TEXT UNIQUE NOT NULL,
 state TEXT NOT NULL, config_json TEXT NOT NULL, fingerprint TEXT NOT NULL,
 created_utc TEXT NOT NULL, ended_utc TEXT, cancel INTEGER DEFAULT 0
);
CREATE TABLE cases (
 run_id TEXT REFERENCES runs(id), case_id TEXT, family TEXT NOT NULL,
 split TEXT NOT NULL, input_json TEXT NOT NULL, expected_json TEXT NOT NULL,
 PRIMARY KEY(run_id,case_id)
);
CREATE TABLE calls (
 id INTEGER PRIMARY KEY, run_id TEXT, case_id TEXT, stage TEXT NOT NULL,
 slot TEXT NOT NULL, seq INTEGER NOT NULL, prompt TEXT NOT NULL,
 state TEXT NOT NULL, result_json TEXT, error_code TEXT, elapsed_ms INTEGER,
 UNIQUE(run_id,case_id,stage,slot), UNIQUE(run_id,seq),
 FOREIGN KEY(run_id,case_id) REFERENCES cases(run_id,case_id)
);
CREATE TABLE attempts (
 call_id INTEGER REFERENCES calls(id), attempt INTEGER, started_utc TEXT,
 elapsed_ms INTEGER, status TEXT, reason TEXT, PRIMARY KEY(call_id,attempt)
);
CREATE INDEX queue_idx ON calls(run_id,state,seq);
