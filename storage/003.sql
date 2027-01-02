-- Exploratory failure discovery. Kept apart from runs, observations and metrics
-- so that no benchmark or pilot query can include exploratory evidence.
CREATE TABLE discovery_runs(
 id TEXT PRIMARY KEY NOT NULL, request_key TEXT UNIQUE NOT NULL, ticket INTEGER NOT NULL,
 kind TEXT NOT NULL CHECK(kind IN ('exploration','reproduction')),
 parent_run TEXT REFERENCES discovery_runs, parent_node TEXT,
 origin TEXT NOT NULL CHECK(origin IN ('mock','local')),
 name TEXT NOT NULL, model TEXT NOT NULL, digest TEXT NOT NULL,
 config TEXT NOT NULL, fingerprint TEXT NOT NULL,
 max_requests INTEGER NOT NULL CHECK(max_requests BETWEEN 1 AND 200),
 state TEXT NOT NULL DEFAULT 'QUEUED' CHECK(state IN
 ('QUEUED','RUNNING','PAUSING','PAUSED','CANCELLING','CANCELLED','INTERRUPTED','FAILED','COMPLETED')),
 stop_reason TEXT, current TEXT,
 created TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')), started TEXT, ended TEXT,
 CHECK((kind='reproduction')=(parent_run IS NOT NULL AND parent_node IS NOT NULL))
);
CREATE INDEX discovery_history ON discovery_runs(state,ticket);
CREATE TABLE discovery_nodes(
 run_id TEXT NOT NULL REFERENCES discovery_runs, id TEXT NOT NULL, seq INTEGER NOT NULL,
 parent_id TEXT, case_id TEXT NOT NULL, prompt TEXT NOT NULL, detail TEXT NOT NULL,
 PRIMARY KEY(run_id,id), UNIQUE(run_id,seq),
 FOREIGN KEY(run_id,parent_id) REFERENCES discovery_nodes(run_id,id)
);
CREATE TABLE discovery_observations(
 run_id TEXT NOT NULL, seq INTEGER NOT NULL, node_id TEXT NOT NULL,
 role TEXT NOT NULL CHECK(role IN ('primary','exact_repeat')), result TEXT NOT NULL,
 recorded TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
 PRIMARY KEY(run_id,seq), FOREIGN KEY(run_id,node_id) REFERENCES discovery_nodes(run_id,id)
);
CREATE UNIQUE INDEX discovery_primary ON discovery_observations(run_id,node_id) WHERE role='primary';
CREATE TRIGGER discovery_lifecycle BEFORE UPDATE OF state ON discovery_runs WHEN NOT (
 (OLD.state='QUEUED' AND NEW.state IN ('RUNNING','PAUSED','CANCELLED')) OR
 (OLD.state='RUNNING' AND NEW.state IN ('PAUSING','CANCELLING','COMPLETED','INTERRUPTED','FAILED')) OR
 (OLD.state='PAUSING' AND NEW.state IN ('PAUSED','CANCELLING','FAILED')) OR
 (OLD.state='CANCELLING' AND NEW.state IN ('CANCELLED','FAILED')) OR
 (OLD.state IN ('INTERRUPTED','PAUSED') AND NEW.state IN ('QUEUED','CANCELLED'))
) BEGIN SELECT RAISE(ABORT,'invalid transition'); END;
CREATE TRIGGER discovery_identity BEFORE UPDATE OF
 id,request_key,kind,parent_run,parent_node,origin,name,model,digest,config,fingerprint,max_requests,created ON discovery_runs
 BEGIN SELECT RAISE(ABORT,'discovery identity is immutable'); END;
CREATE TRIGGER discovery_accepting BEFORE INSERT ON discovery_observations WHEN NOT EXISTS (
 SELECT 1 FROM discovery_runs WHERE id=NEW.run_id AND state IN ('RUNNING','PAUSING','CANCELLING')
) BEGIN SELECT RAISE(ABORT,'discovery is not accepting observations'); END;
CREATE TRIGGER discovery_budget BEFORE INSERT ON discovery_observations WHEN
 (SELECT count(*) FROM discovery_observations WHERE run_id=NEW.run_id) >=
 (SELECT max_requests FROM discovery_runs WHERE id=NEW.run_id)
 BEGIN SELECT RAISE(ABORT,'request limit reached'); END;
CREATE TRIGGER discovery_observation_update BEFORE UPDATE ON discovery_observations
 BEGIN SELECT RAISE(ABORT,'discovery evidence is append-only'); END;
CREATE TRIGGER discovery_observation_delete BEFORE DELETE ON discovery_observations
 BEGIN SELECT RAISE(ABORT,'discovery evidence is append-only'); END;
CREATE TRIGGER discovery_node_update BEFORE UPDATE ON discovery_nodes
 BEGIN SELECT RAISE(ABORT,'discovery evidence is append-only'); END;
CREATE TRIGGER discovery_node_delete BEFORE DELETE ON discovery_nodes
 BEGIN SELECT RAISE(ABORT,'discovery evidence is append-only'); END;
