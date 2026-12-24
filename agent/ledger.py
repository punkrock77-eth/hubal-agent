import json, pathlib, datetime
def append_decisions(path, decisions):
    p=pathlib.Path(path); p.parent.mkdir(parents=True, exist_ok=True)
    ts=datetime.datetime.now(datetime.timezone.utc).isoformat()
    with p.open("a") as f:
        for d in decisions:
            row=d.to_dict(); row["ts"]=ts; row["paper_only"]=True
            f.write(json.dumps(row)+"\n")
    return len(decisions)
