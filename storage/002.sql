CREATE UNIQUE INDEX one_checkpoint ON events(run_id,detail) WHERE event='CHECKPOINT';
CREATE TRIGGER observation_guard BEFORE INSERT ON observations WHEN NOT EXISTS (
 SELECT 1 FROM runs WHERE id=NEW.run_id AND (
    state IN ('RUNNING','PAUSING','CANCELLING') OR (state='CREATED' AND origin='replay')
 )
) BEGIN SELECT RAISE(ABORT,'audit is not accepting observations'); END;
CREATE TRIGGER initial_state BEFORE INSERT ON runs WHEN NEW.state<>'CREATED'
 BEGIN SELECT RAISE(ABORT,'initial state must be CREATED'); END;
