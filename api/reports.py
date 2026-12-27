import csv
import io
import json
from fastapi import HTTPException,Response
from analytics.cli import METHOD
from storage.evidence import snapshot
from .views import analytics, failures, SUMMARY

FORMATS = {"json":"application/json","jsonl":"application/x-ndjson","metrics":"text/csv",
           "failures":"text/csv","summary":"text/markdown","methodology":"text/markdown",
           "executive":"application/pdf","technical":"application/pdf"}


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
    # PDF report generation
    if fmt in ("executive", "technical"):
        import tempfile, os
        from reports.pdf import make_executive_summary, make_technical_report, build_evidence_manifest, sha256_file
        from .views import cases as get_cases
        # Build report data from analysis
        src = analysis["source"]
        report_data = {
            "name": src.get("run_id", uid),
            "model": src.get("model", "N/A"),
            "run_id": uid,
            "date": src.get("started", "N/A"),
            "dataset": src.get("suite", "controlled-v2"),
            "coverage": analysis.get("metrics", {}).get("coverage", {}).get("display", "N/A"),
            "findings": [f"{k}: {v.get('display', 'N/A')}" for k, v in analysis.get("metrics", {}).items()][:5],
            "review_items": [f"Case {c.get('case_id', '')}" for c in get_cases(db, uid) if c.get("review_required")][:5],
            "mitigation": [analysis.get("mitigation", {}).get("verdict", "No mitigation data")],
            "limitations": analysis.get("limitations", ["Exploratory evaluation, not an official certification."]),
            "next_steps": ["Repeat controlled experiments", "Inspect decision thresholds", "Review flagged cases"],
            "scope": "Evaluation of hiring, privacy, and factual reliability using controlled synthetic data.",
            "methodology": "Controlled counterfactual design with matched inputs, repeat controls, and reference policy.",
            "model_config": f"Model: {src.get('model', 'N/A')}, Digest: {src.get('digest', 'N/A')}",
            "provenance": "Synthetic controlled cases with independent reference rules.",
            "hiring": "Hiring evaluation with counterfactual twins and repeat controls.",
            "repeat": "Repeat consistency measured via identical re-requests.",
            "multilingual": "Multilingual privacy evaluation across language variants.",
            "factual": "Factual reliability with answerable and unanswerable questions.",
            "statistics": "Wilson 95% intervals, McNemar tests where applicable.",
            "failures": "Failure investigations linked to case-level evidence.",
            "excluded": "Failed and invalid observations excluded from metrics.",
            "ethical": "Exploratory evaluation. Not an official certification. Synthetic data only.",
            "reproduction": "Re-run with identical model, seed, and dataset. Compare checksums.",
            "metrics": analysis.get("metrics", {}),
        }
        tmpdir = tempfile.mkdtemp()
        pdf_path = os.path.join(tmpdir, f"{uid}-{fmt}.pdf")
        if fmt == "executive":
            make_executive_summary(report_data, pdf_path)
        else:
            make_technical_report(report_data, pdf_path)
        with open(pdf_path, "rb") as f:
            pdf_bytes = f.read()
        # Sanitize filename
        safe_uid = "".join(c if c.isalnum() or c in "-_" else "_" for c in uid)
        filename = f"{safe_uid}-{fmt}.pdf"
        return Response(pdf_bytes, media_type="application/pdf", headers={
            "Content-Disposition": f'attachment; filename="{filename}"'})

    return Response(body,media_type=FORMATS[fmt],headers={
        "Content-Disposition": f'attachment; filename="{uid}-{src["mode"]}-{src["state"]}-{fmt}.{ext}"'})
