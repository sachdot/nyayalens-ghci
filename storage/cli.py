"""Offline database administration. No inference commands."""
import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from .database import DEFAULT, VERSION, connect, control
from .evidence import import_run, export_run, analyze_run, integrity
from .worker import recover

KEYS = ("original.flip","masked.flip","original.accuracy","masked.accuracy",
        "original.recall","masked.recall","original.score_discrepancy","privacy.accuracy","fact.accuracy")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--db",type=Path,default=DEFAULT)
    actions = parser.add_subparsers(dest="action",required=True)
    for name in ("init","status","list-runs","integrity-check","recover"):
        actions.add_parser(name)
    actions.add_parser("import").add_argument("folder",type=Path)
    for name in ("export","analyze","pause","cancel","resume","events"):
        sub = actions.add_parser(name)
        sub.add_argument("uid")
        if name=="export":
            sub.add_argument("destination",type=Path)
        if name=="resume":
            sub.add_argument("fingerprint")
    args = parser.parse_args()
    action = args.action
    try:
        with closing(connect(args.db)) as db:
            if action in ("init","status"):
                result = dict(version=VERSION)
                for table in ("models","runs","cases","requests","observations","queue","metrics","failures"):
                    result[table] = db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
            elif action=="list-runs":
                result = list(map(dict,db.execute("""SELECT r.id,r.origin,r.state,r.fingerprint,
                    m.name,m.digest, count(o.request_id) AS committed FROM runs r
                    JOIN models m ON m.id=r.model_id LEFT JOIN observations o ON o.run_id=r.id
                    GROUP BY r.id ORDER BY r.rowid""")))
            elif action=="integrity-check":
                result = integrity(db)
            elif action=="import":
                uid,created = import_run(db,args.folder)
                result = dict(id=uid,created=created)
            elif action=="export":
                result = str(export_run(db,args.uid,args.destination))
            elif action=="analyze":
                metrics = analyze_run(db,args.uid)
                result = {k:[metrics[k]["numerator"],metrics[k]["denominator"]] for k in KEYS}
            elif action=="events":
                result = list(map(dict,db.execute("SELECT * FROM events WHERE run_id=? ORDER BY id",(args.uid,))))
            elif action=="recover":
                result = dict(recovered=recover(db))
            else:
                control(db,args.uid,action,getattr(args,"fingerprint",None))
                result = "ok"
            print(json.dumps(result,indent=2))
    except (ValueError,KeyError,TypeError,RuntimeError,sqlite3.Error,OSError) as exc:
        parser.error(str(exc))


if __name__=="__main__":
    main()
