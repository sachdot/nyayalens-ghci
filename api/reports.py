import csv
import io
import json
from fastapi import HTTPException,Response
from analytics.cli import METHOD
from storage.evidence import snapshot
from .views import analytics, failures, SUMMARY

FORMATS = {"json":"application/json","jsonl":"application/x-ndjson","metrics":"text/csv",
           "failures":"text/csv","summary":"text/markdown","methodology":"text/markdown"}


def download(db,uid,fmt):
    analysis = analytics(db,uid)
    src = analysis["source"]
    if fmt in ("metrics","summary","methodology") and not analysis["available"]:
        raise HTTPException(409,"Full pilot analytics unavailable")
    ext = fmt
    if fmt in ("json","jsonl"):
        manifest,rows,summary,errors = snapshot(db,uid)
        if fmt=="json":
            body = json.dumps(dict(source=src,manifest=manifest,observations=rows,
                                   summary=summary,errors=errors,analysis=analysis))
        else:
            body = "".join(json.dumps(dict(source=src,observation=r))+"\n" for r in rows)
    elif fmt in ("summary","methodology"):
        ext = "md"
        body = f"# NyayaLens {fmt}\n\n{uid} | {src['mode']} | {src['origin']} | {src['state']} | {src['digest']}\n\n"
        body += METHOD if fmt=="methodology" else analysis["limitations"]+"\n\n"+"\n".join(
            f"- {k} {analysis['metrics'][k]['display']} (n={analysis['metrics'][k]['denominator']})" for k in SUMMARY)
    else:
        ext = "csv"
        stream = io.StringIO()
        writer = csv.writer(stream)
        keys = ["run_id","digest","mode","origin","state"]
        fields = ["name","numerator","denominator","raw","unit","definition"] if fmt=="metrics" else [
            "failure_id","case_id","category","explanation"]
        writer.writerow(keys+fields)
        records = [dict(name=k,**m) for k,m in analysis["metrics"].items()] if fmt=="metrics" else failures(db,uid)
        for r in records:
            values = [src[k] for k in keys]+[r[k] for k in fields]
            writer.writerow(["'"+v if isinstance(v,str) and v.lstrip().startswith(("=","+","-","@")) else v for v in values])
        body = stream.getvalue()
    return Response(body,media_type=FORMATS[fmt],headers={
        "Content-Disposition": f'attachment; filename="{uid}-{src["mode"]}-{src["state"]}-{fmt}.{ext}"'})
