"""Compare isolated linear heads on frozen NeuroScan features. No deployment or data writes."""
import hashlib
import json
import os
from pathlib import Path
import sys
from time import monotonic

import numpy as np
import torch
from torch import nn
from torchvision.datasets import ImageFolder
from torch.utils.data import DataLoader
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import confusion_matrix, f1_score, log_loss
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.app.model import CHECKPOINT, CLASSES, build_model, preprocess

CANDIDATE = ROOT / "artifacts" / "linear_candidate.pt"
REPORT = ROOT / "reports" / "linear_comparison.json"


def metrics(labels, logits):
    scores = torch.softmax(logits, dim=1).numpy()
    preds = scores.argmax(1)
    matrix = confusion_matrix(labels, preds, labels=range(len(CLASSES)))
    n = CLASSES.index("notumor")
    return dict(count=len(labels), correct=int(matrix.trace()), accuracy=float((labels==preds).mean()),
                macro_f1=float(f1_score(labels,preds,average="macro")), confusion=matrix.tolist(),
                recall=dict(zip(CLASSES,(matrix.diagonal()/matrix.sum(1)).tolist())),
                log_loss=float(log_loss(labels,scores)), missed_tumors=int(matrix[:,n].sum()-matrix[n,n]),
                false_alarms=int(matrix[n].sum()-matrix[n,n]))


def fit(x, y, scale, c):
    # Absorb scaling into the final linear layer for unchanged inference and Grad-CAM.
    scaler = StandardScaler(with_std=scale).fit(x)
    fitted = LogisticRegression(C=c, max_iter=500, tol=1e-5).fit(scaler.transform(x),y)
    if fitted.n_iter_.max()>=500:
        raise RuntimeError("Head did not converge")
    w = fitted.coef_ / (scaler.scale_ if scale else 1.)
    bias = fitted.intercept_ - w @ scaler.mean_
    head = nn.Linear(w.shape[1],w.shape[0])
    with torch.no_grad():
        head.weight.copy_(torch.from_numpy(w))
        head.bias.copy_(torch.from_numpy(bias))
        np.testing.assert_allclose(head(torch.from_numpy(x[:64])).numpy(),
                                   fitted.decision_function(scaler.transform(x[:64])),atol=1e-3)
    return head.eval()


def main():
    if CANDIDATE.exists() or REPORT.exists():
        raise SystemExit("Existing experiment outputs preserved. Archive them separately before rerunning.")
    if os.name=="nt":
        import psutil
        psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
    torch.set_num_threads(min(4,os.cpu_count() or 1))
    torch.manual_seed(42)
    start=monotonic()
    sha=hashlib.sha256(CHECKPOINT.read_bytes()).hexdigest()
    payload=torch.load(CHECKPOINT,map_location="cpu",weights_only=True)
    if list(payload["classes"])!=CLASSES:
        raise RuntimeError("Unexpected checkpoint label order")
    model=build_model().eval()
    model.load_state_dict(payload["model_state"])
    del payload
    original=model.fc
    model.fc=nn.Identity()
    model.to(memory_format=torch.channels_last)
    def features(split):
        data=ImageFolder(ROOT/"data"/"prepared"/split,transform=preprocess)
        if data.classes!=CLASSES:
            raise RuntimeError("Unexpected dataset class order")
        out=[]
        with torch.no_grad():
            for i,(batch,_) in enumerate(DataLoader(data,batch_size=8,shuffle=False)):
                out.append(model(batch.contiguous(memory_format=torch.channels_last)))
                if i%50==0:
                    print(split, i*8+len(batch),len(data),round(monotonic()-start),"s",flush=True)
        return torch.cat(out),np.asarray(data.targets)

    train,y=features("train")
    val,vy=features("val")
    results=dict(source_sha256=sha,classes=CLASSES,validation={},test={})
    with torch.no_grad(),threadpool_limits(limits=2):
        base=metrics(vy,original(val))
        results["validation"]["original"]=base
        print("validation original",base,flush=True)
        trials=[]
        for scale in (False,True):
            for c in (0.001,0.01,0.1,1.0):
                name=f"standardize={scale},C={c}"
                head=fit(train.numpy(),y,scale,c)
                stats=metrics(vy,head(val))
                results["validation"][name]=stats
                print(name,stats["accuracy"],stats["macro_f1"],stats["missed_tumors"],flush=True)
                trials.append((name,head,stats))
        # Eligibility uses validation only. Retain the original if validation does not improve.
        eligible=[t for t in trials if t[2]["accuracy"]>base["accuracy"] and
                  t[2]["macro_f1"]>base["macro_f1"] and t[2]["missed_tumors"]<=base["missed_tumors"]]
        if eligible:
            name,chosen,stats=max(eligible,key=lambda t:(t[2]["macro_f1"],t[2]["accuracy"],-t[2]["log_loss"]))
            print("locked choice",name,flush=True)
            results["choice"]=name
            model.fc=chosen
            with CANDIDATE.open("xb") as out:
                torch.save(dict(model_state=model.state_dict(),classes=CLASSES,architecture="ResNet50",
                                source_sha256=sha,head=name,val_accuracy=stats["accuracy"]),out)
            model.fc=nn.Identity()
            test,ty=features("test")
            old=original(test)
            new=chosen(test)
            results["test"]["original"]=metrics(ty,old)
            results["test"]["candidate"]=metrics(ty,new)
            before=old.argmax(1).numpy()==ty
            after=new.argmax(1).numpy()==ty
            results["paired"]=dict(corrected=int((after&~before).sum()),regressed=int((before&~after).sum()))
            print(results["test"],results["paired"],flush=True)
        else:
            results["choice"]="original"
            print("No eligible alternative. Skipped test.")
    if eligible:
        from backend.app.gradcam import GradCAM
        from PIL import Image
        model.fc=chosen
        saved=torch.load(CANDIDATE,map_location="cpu",weights_only=True)
        model.load_state_dict(saved["model_state"])
        image=Image.linear_gradient("L").resize((256,256)).convert("RGB")
        x=preprocess(image)
        with torch.no_grad():
            logits=model(x.unsqueeze(0))
        if not torch.isfinite(logits).all() or logits.shape!=(1,4):
            raise RuntimeError("Candidate inference failed")
        overlay=GradCAM(model).generate(x,int(logits.argmax()),image)
        assert overlay.size==image.size
        results["synthetic_gradcam_size"]=overlay.size
        results["candidate_sha256"]=hashlib.sha256(CANDIDATE.read_bytes()).hexdigest()
    assert hashlib.sha256(CHECKPOINT.read_bytes()).hexdigest()==sha
    results["seconds"]=round(monotonic()-start,2)
    with REPORT.open("x",encoding="utf-8") as stream:
        json.dump(results,stream,indent=2)
    print("Saved",REPORT,results["seconds"],flush=True)


if __name__=="__main__":
    main()
