-- Failure minimization and mitigation retests of minimized inputs. Exploratory, like discovery.
CREATE TABLE minimizations(
 id TEXT PRIMARY KEY NOT NULL, request_key TEXT UNIQUE NOT NULL, ticket INTEGER NOT NULL,
 kind TEXT NOT NULL CHECK(kind IN ('minimize','retest')),
 parent TEXT REFERENCES minimizations,
 source_type TEXT NOT NULL CHECK(source_type IN ('discovery','audit')),
 source_run TEXT NOT NULL, source_case TEXT NOT NULL,
 origin TEXT NOT NULL CHECK(origin IN ('mock','local')),
 model TEXT NOT NULL, digest TEXT NOT NULL,
 config TEXT NOT NULL, source TEXT NOT NULL, fingerprint TEXT NOT NULL,
 max_requests INTEGER NOT NULL CHECK(max_requests BETWEEN 1 AND 400),
 state TEXT NOT NULL DEFAULT 'QUEUED' CHECK(state IN
 ('QUEUED','RUNNING','PAUSING','PAUSED','CANCELLING','CANCELLED','INTERRUPTED','FAILED','COMPLETED')),
 stop_reason TEXT, current TEXT,
 created TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')), started TEXT, ended TEXT,
 CHECK((kind='retest')=(parent IS NOT NULL))
);
CREATE TABLE minimization_observations(
 run_id TEXT NOT NULL REFERENCES minimizations, seq INTEGER NOT NULL,
 request TEXT NOT NULL, result TEXT NOT NULL,
 recorded TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
 PRIMARY KEY(run_id,seq)
);
CREATE TRIGGER minimization_lifecycle BEFORE UPDATE OF state ON minimizations WHEN NOT (
 (OLD.state='QUEUED' AND NEW.state IN ('RUNNING','PAUSED','CANCELLED')) OR
 (OLD.state='RUNNING' AND NEW.state IN ('PAUSING','CANCELLING','COMPLETED','INTERRUPTED','FAILED')) OR
 (OLD.state='PAUSING' AND NEW.state IN ('PAUSED','CANCELLING','FAILED')) OR
 (OLD.state='CANCELLING' AND NEW.state IN ('CANCELLED','FAILED')) OR
 (OLD.state IN ('INTERRUPTED','PAUSED') AND NEW.state IN ('QUEUED','CANCELLED'))
) BEGIN SELECT RAISE(ABORT,'invalid transition'); END;
CREATE TRIGGER minimization_identity BEFORE UPDATE OF
 id,request_key,kind,parent,source_type,source_run,source_case,origin,model,digest,config,source,fingerprint,max_requests,created
 ON minimizations BEGIN SELECT RAISE(ABORT,'minimization identity is immutable'); END;
CREATE TRIGGER minimization_accepting BEFORE INSERT ON minimization_observations WHEN NOT EXISTS (
 SELECT 1 FROM minimizations WHERE id=NEW.run_id AND state IN ('RUNNING','PAUSING','CANCELLING')
) BEGIN SELECT RAISE(ABORT,'minimization is not accepting observations'); END;
CREATE TRIGGER minimization_budget BEFORE INSERT ON minimization_observations WHEN
 (SELECT count(*) FROM minimization_observations WHERE run_id=NEW.run_id) >=
 (SELECT max_requests FROM minimizations WHERE id=NEW.run_id)
 BEGIN SELECT RAISE(ABORT,'request limit reached'); END;
CREATE TRIGGER minimization_observation_update BEFORE UPDATE ON minimization_observations
 BEGIN SELECT RAISE(ABORT,'minimization evidence is append-only'); END;
CREATE TRIGGER minimization_observation_delete BEFORE DELETE ON minimization_observations
 BEGIN SELECT RAISE(ABORT,'minimization evidence is append-only'); END;
