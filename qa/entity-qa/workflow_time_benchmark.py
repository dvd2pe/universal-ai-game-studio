"""Portable GitHub Actions wall-clock benchmark; no third-party dependencies."""
import argparse
import datetime as dt
import json
import os
from pathlib import Path
import urllib.request

def timestamp(value):
    return dt.datetime.fromisoformat(value.replace("Z","+00:00")) if value else None

def seconds(start,end):
    a,b=timestamp(start),timestamp(end)
    return round(max(0,(b-a).total_seconds()),3) if a and b else None

def api(path):
    req=urllib.request.Request("https://api.github.com"+path,headers={
        "Authorization":"Bearer "+os.environ["GH_TOKEN"],
        "Accept":"application/vnd.github+json","User-Agent":"qa-time-benchmark"})
    with urllib.request.urlopen(req,timeout=15) as response:
        return json.load(response)

def build(run,jobs,qa,now):
    rows=[]
    for job in jobs:
        end=job.get("completed_at") or now
        rows.append({"name":job["name"],"id":job["id"],"status":job.get("status"),
            "conclusion":job.get("conclusion"),"queue_from_run_creation_s":seconds(run.get("created_at"),job.get("started_at")),
            "elapsed_s":seconds(job.get("started_at"),end),"elapsed_is_final":bool(job.get("completed_at")),
            "steps":[{"name":step["name"],"conclusion":step.get("conclusion"),"elapsed_s":seconds(step.get("started_at"),step.get("completed_at"))} for step in job.get("steps",[])]})
    elapsed=seconds(run.get("created_at"),run.get("updated_at") if run.get("status")=="completed" else now)
    data={"schema":"qa-time-benchmark-v1","run_id":run["id"],"run_attempt":run.get("run_attempt"),"head_sha":run.get("head_sha"),
        "status":run.get("status"),"conclusion":run.get("conclusion"),"wall_from_run_creation_s":elapsed,
        "wall_is_final":run.get("status")=="completed","jobs":rows,
        "job_seconds_sum":round(sum(j["elapsed_s"] or 0 for j in rows),3),"quality":None}
    if qa:
        hist=qa.get("history",[])
        initial=qa.get("initial",{}).get("means",{}).get("full")
        best=qa.get("best",{}).get("means",{}).get("full")
        delta=best-initial if initial is not None and best is not None else None
        net=sum(x.get("seconds",0) for x in hist)
        data["quality"]={"scope":qa.get("scope"),"family":qa.get("family"),"generation":qa.get("generation"),
            "initial_ssim":initial,"best_ssim":best,"reference_v6":qa.get("reference_v6_full"),"delta_ssim":delta,
            "rounds":len(hist),"accepted":sum(bool(x.get("accepted")) for x in hist),"cuda_round_seconds":net,
            "cuda_worker_elapsed_s":qa.get("elapsed_s"),"steps":qa.get("steps"),
            "delta_per_cuda_round_min":delta*60/net if delta is not None and net>0 else None,
            "delta_per_wall_min":delta*60/elapsed if delta is not None and elapsed and elapsed>0 else None,
            "stop_reason":qa.get("stop_reason"),"diagnostic_085":qa.get("diagnostic_085"),
            "diagnostic_090":qa.get("diagnostic_goal_reached"),"native_goal_reached":qa.get("native_goal_reached")}
    return data

def self_test():
    run={"id":1,"created_at":"2026-01-01T00:00:00Z","status":"completed","updated_at":"2026-01-01T00:02:00Z"}
    jobs=[{"id":2,"name":"gpu","started_at":"2026-01-01T00:00:20Z","completed_at":"2026-01-01T00:02:00Z","steps":[]}]
    q={"initial":{"means":{"full":.6}},"best":{"means":{"full":.66}},"history":[{"seconds":30,"accepted":True}]}
    result=build(run,jobs,q,run["updated_at"])
    assert result["wall_from_run_creation_s"]==120 and result["jobs"][0]["queue_from_run_creation_s"]==20
    assert abs(result["quality"]["delta_per_wall_min"]-.03)<1e-8
    assert abs(result["quality"]["delta_per_cuda_round_min"]-.12)<1e-8
    assert build(run,jobs,None,run["updated_at"])["quality"] is None
    print("TIME_BENCHMARK_SELF_TEST_PASS")

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--self-test",action="store_true")
    parser.add_argument("--run-id",default=os.environ.get("GITHUB_RUN_ID"))
    parser.add_argument("--qa-summary",type=Path)
    parser.add_argument("--output",type=Path)
    args=parser.parse_args()
    if args.self_test:
        self_test()
        return
    base="/repos/"+os.environ["GITHUB_REPOSITORY"]+"/actions/runs/"+str(args.run_id)
    run=api(base)
    jobs=[]
    for page in range(1,101):
        batch=api(base+"/jobs?per_page=100&page="+str(page))["jobs"]
        jobs.extend(batch)
        if len(batch)<100:break
    else:raise RuntimeError("job pagination limit reached")
    qa=json.loads(args.qa_summary.read_text()) if args.qa_summary and args.qa_summary.is_file() else None
    result=build(run,jobs,qa,dt.datetime.now(dt.timezone.utc).isoformat())
    payload=json.dumps(result,indent=2,allow_nan=False)
    if args.output:args.output.write_text(payload)
    print("WORKFLOW_TIME_BENCHMARK "+json.dumps(result,allow_nan=False))

if __name__=="__main__":
    main()
