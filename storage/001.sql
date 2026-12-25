CREATE TABLE models(
 id INTEGER PRIMARY KEY, name TEXT NOT NULL, digest TEXT NOT NULL,
 UNIQUE(name,digest)
);
CREATE TABLE runs(
 id TEXT PRIMARY KEY NOT NULL, request_key TEXT UNIQUE NOT NULL,
 model_id INTEGER NOT NULL REFERENCES models, origin TEXT NOT NULL CHECK(origin IN ('replay','mock','local')),
 manifest TEXT NOT NULL, fingerprint TEXT NOT NULL, evidence_hash TEXT UNIQUE,
 summary TEXT, errors TEXT,
 state TEXT NOT NULL DEFAULT 'CREATED' CHECK(state IN
 ('CREATED','QUEUED','RUNNING','PAUSING','PAUSED','CANCELLING','CANCELLED','INTERRUPTED','FAILED','COMPLETED')),
 created TEXT DEFAULT CURRENT_TIMESTAMP, ended TEXT
);
CREATE UNIQUE INDEX single_active ON runs((1)) WHERE state IN ('RUNNING','PAUSING','CANCELLING');
CREATE INDEX history ON runs(state,created);
CREATE TABLE queue(ticket INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT UNIQUE NOT NULL REFERENCES runs);
CREATE TABLE cases(
 run_id TEXT NOT NULL REFERENCES runs, case_id TEXT NOT NULL, family TEXT NOT NULL,
 expected TEXT NOT NULL, PRIMARY KEY(run_id,case_id)
);
CREATE TABLE requests(
 run_id TEXT NOT NULL, id TEXT NOT NULL, case_id TEXT NOT NULL, seq INTEGER NOT NULL,
 job TEXT NOT NULL, PRIMARY KEY(run_id,id), UNIQUE(run_id,seq),
 FOREIGN KEY(run_id,case_id) REFERENCES cases
);
CREATE TABLE observations(
 run_id TEXT NOT NULL, request_id TEXT NOT NULL, result TEXT NOT NULL,
 recorded TEXT DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY(run_id,request_id),
 FOREIGN KEY(run_id,request_id) REFERENCES requests
);
CREATE TABLE events(
 id INTEGER PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs,
 at TEXT DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')), event TEXT NOT NULL, detail TEXT
);
CREATE INDEX event_history ON events(run_id,id);
CREATE TABLE failures(
 run_id TEXT NOT NULL REFERENCES runs, subject TEXT NOT NULL, code TEXT NOT NULL,
 detail TEXT NOT NULL, PRIMARY KEY(run_id,subject,code)
);
CREATE TABLE metrics(
 run_id TEXT NOT NULL REFERENCES runs, name TEXT NOT NULL, value TEXT NOT NULL,
 PRIMARY KEY(run_id,name)
);
CREATE TRIGGER lifecycle BEFORE UPDATE OF state ON runs WHEN NOT (
 (OLD.state='CREATED' AND (NEW.state IN ('QUEUED','CANCELLED') OR
     (OLD.origin='replay' AND NEW.state='COMPLETED'))) OR
 (OLD.state='QUEUED' AND NEW.state IN ('RUNNING','PAUSED','CANCELLED','FAILED')) OR
 (OLD.state='RUNNING' AND NEW.state IN ('PAUSING','CANCELLING','COMPLETED','INTERRUPTED','FAILED')) OR
 (OLD.state='PAUSING' AND NEW.state IN ('PAUSED','CANCELLING','FAILED')) OR
 (OLD.state='CANCELLING' AND NEW.state IN ('CANCELLED','FAILED')) OR
 (OLD.state IN ('INTERRUPTED','PAUSED') AND NEW.state IN ('QUEUED','CANCELLED'))
) BEGIN SELECT RAISE(ABORT,'invalid transition'); END;
CREATE TRIGGER complete_guard BEFORE UPDATE OF state ON runs WHEN NEW.state='COMPLETED'
 AND (SELECT count(*) FROM observations WHERE run_id=NEW.id)<>json_extract(NEW.manifest,'$.planned')
 BEGIN SELECT RAISE(ABORT,'incomplete observations'); END;
CREATE TRIGGER state_log AFTER UPDATE OF state ON runs BEGIN
 INSERT INTO events(run_id,event,detail) VALUES(NEW.id,NEW.state,OLD.state);
 DELETE FROM queue WHERE run_id=NEW.id;
 INSERT INTO queue(run_id) SELECT NEW.id WHERE NEW.state='QUEUED';
 UPDATE runs SET ended=CURRENT_TIMESTAMP WHERE id=NEW.id AND NEW.state IN ('COMPLETED','FAILED','CANCELLED');
END;
CREATE TRIGGER checkpoint AFTER INSERT ON observations BEGIN
 INSERT INTO events(run_id,event,detail) VALUES(NEW.run_id,'CHECKPOINT',NEW.request_id);
END;
