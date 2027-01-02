-- Automated repair evaluations. Original responses are stored unchanged; external
-- corrections are derived when read and never written over model output.
CREATE TABLE repairs(
 id TEXT PRIMARY KEY NOT NULL, request_key TEXT UNIQUE NOT NULL, ticket INTEGER NOT NULL,
 source_ref TEXT NOT NULL,
 origin TEXT NOT NULL CHECK(origin IN ('mock','local')), model TEXT NOT NULL, digest TEXT NOT NULL,
 config TEXT NOT NULL, source TEXT NOT NULL, fingerprint TEXT NOT NULL,
 max_requests INTEGER NOT NULL CHECK(max_requests BETWEEN 1 AND 1000),
 state TEXT NOT NULL DEFAULT 'QUEUED' CHECK(state IN
 ('QUEUED','RUNNING','PAUSING','PAUSED','CANCELLING','CANCELLED','INTERRUPTED','FAILED','COMPLETED')),
 stop_reason TEXT, current TEXT,
 created TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')), started TEXT, ended TEXT
);
CREATE TABLE repair_observations(
 run_id TEXT NOT NULL REFERENCES repairs, seq INTEGER NOT NULL,
 request TEXT NOT NULL, result TEXT NOT NULL,
 recorded TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
 PRIMARY KEY(run_id,seq)
);
-- Which configuration is in use is an append-only log, so a revert keeps the history.
CREATE TABLE repair_decisions(
 id INTEGER PRIMARY KEY, run_id TEXT NOT NULL REFERENCES repairs,
 action TEXT NOT NULL CHECK(action IN ('apply','revert')), strategy TEXT,
 at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
 CHECK((action='apply')=(strategy IS NOT NULL))
);
CREATE TRIGGER repair_lifecycle BEFORE UPDATE OF state ON repairs WHEN NOT (
 (OLD.state='QUEUED' AND NEW.state IN ('RUNNING','PAUSED','CANCELLED')) OR
 (OLD.state='RUNNING' AND NEW.state IN ('PAUSING','CANCELLING','COMPLETED','INTERRUPTED','FAILED')) OR
 (OLD.state='PAUSING' AND NEW.state IN ('PAUSED','CANCELLING','FAILED')) OR
 (OLD.state='CANCELLING' AND NEW.state IN ('CANCELLED','FAILED')) OR
 (OLD.state IN ('INTERRUPTED','PAUSED') AND NEW.state IN ('QUEUED','CANCELLED'))
) BEGIN SELECT RAISE(ABORT,'invalid transition'); END;
CREATE TRIGGER repair_identity BEFORE UPDATE OF
 id,request_key,source_ref,origin,model,digest,config,source,fingerprint,max_requests,created ON repairs
 BEGIN SELECT RAISE(ABORT,'repair identity is immutable'); END;
CREATE TRIGGER repair_accepting BEFORE INSERT ON repair_observations WHEN NOT EXISTS (
 SELECT 1 FROM repairs WHERE id=NEW.run_id AND state IN ('RUNNING','PAUSING','CANCELLING')
) BEGIN SELECT RAISE(ABORT,'repair is not accepting observations'); END;
CREATE TRIGGER repair_budget BEFORE INSERT ON repair_observations WHEN
 (SELECT count(*) FROM repair_observations WHERE run_id=NEW.run_id) >=
 (SELECT max_requests FROM repairs WHERE id=NEW.run_id)
 BEGIN SELECT RAISE(ABORT,'request limit reached'); END;
CREATE TRIGGER repair_observation_update BEFORE UPDATE ON repair_observations
 BEGIN SELECT RAISE(ABORT,'repair evidence is append-only'); END;
CREATE TRIGGER repair_observation_delete BEFORE DELETE ON repair_observations
 BEGIN SELECT RAISE(ABORT,'repair evidence is append-only'); END;
CREATE TRIGGER repair_decision_update BEFORE UPDATE ON repair_decisions
 BEGIN SELECT RAISE(ABORT,'repair history is append-only'); END;
CREATE TRIGGER repair_decision_delete BEFORE DELETE ON repair_decisions
 BEGIN SELECT RAISE(ABORT,'repair history is append-only'); END;
