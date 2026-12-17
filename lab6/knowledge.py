"""Append-only knowledge imports and links from citations to sealed research."""
import argparse
import json
from pathlib import Path
from .archive import immutable, ROOT,sha


def index(records):
    linked = {}
    fields = {"id","citation","url","review","method","sample","dates","finding","costs",
              "limitations","hypothesis","required_data","applicability","replication"}
    for item in records:
        if not fields.issubset(item) or not all(isinstance(item[k],str) and item[k].strip() for k in fields):
            raise ValueError("incomplete research record")
        if item["id"] in linked or not item["url"].startswith("https://"):
            raise ValueError("duplicate identifier or unsafe citation")
        linked[item["id"]] = dict(item,experiments=[])
    for suite in ("rules","models"):
        manifest = json.loads(Path(f"reports/{suite}-manifest.json").read_text())
        for t in manifest["trials"]:
            for ref,entry in linked.items():
                if (ref in manifest["hypotheses"][t["family"]][1] or
                        entry["applicability"]=="all" or t["family"] in entry["applicability"]):
                    entry["experiments"].append({"id":t["id"],"implementation":manifest["commit"],
                                                  "outcome":"reports/registry.csv"})
    return linked


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--import-file",type=Path)
    args = parser.parse_args()
    records = json.loads(Path("docs/literature.json").read_text())
    folder = ROOT/"knowledge"
    for file in sorted((folder/"imports").glob("*.json")):
        records.extend(json.loads(file.read_text()))
    if args.import_file:
        raw = args.import_file.read_bytes()
        records.extend(json.loads(raw))
        index(records)
        immutable(folder/"imports"/(sha(raw)+".json"),raw)
    data = json.dumps(index(records),sort_keys=True).encode()
    immutable(folder/(sha(data)+".json"),data)
    print(len(records),"references indexed")
