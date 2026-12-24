"""Publish only aggregate comparison data for the standalone frontend build."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def export():
    report = json.loads((ROOT / "reports/linear_comparison.json").read_text())
    baseline = json.loads((ROOT / "reports/classification_metrics.json").read_text())
    if report["classes"] != baseline["classes"] or report["classes"] != ["glioma","meningioma","notumor","pituitary"]:
        raise ValueError("Unexpected class order")
    if report["test"]["original"]["confusion"] != baseline["confusion_matrix"]:
        raise ValueError("Original evaluation differs from saved baseline")
    snapshot = {"classes": report["classes"]}
    for key, filename, digest in (("original","model.pt","source_sha256"),
                                  ("candidate","linear_candidate.pt","candidate_sha256")):
        sha = hashlib.sha256((ROOT / "artifacts" / filename).read_bytes()).hexdigest()
        if sha != report[digest]:
            raise ValueError("Checkpoint differs from evaluation")
        matrix = report["test"][key]["confusion"]
        if len(matrix)!=4 or any(len(row)!=4 or any(type(n)!=int or n<0 for n in row) for row in matrix):
            raise ValueError("Invalid counts")
        snapshot[key] = {"sha256":sha, "matrix":matrix}
    old, new = (snapshot[k]["matrix"] for k in ("original","candidate"))
    if list(map(sum,old)) != list(map(sum,new)):
        raise ValueError("Different test supports")
    corrected, regressed = (report["paired"][k] for k in ("corrected","regressed"))
    if corrected-regressed != sum(new[i][i]-old[i][i] for i in range(4)):
        raise ValueError("Invalid paired counts")
    snapshot.update(corrected=corrected, regressed=regressed)
    (ROOT / "frontend/src/headComparison.json").write_text(json.dumps(snapshot,indent=2)+"\n", encoding="utf8")


if __name__=="__main__":
    export()
