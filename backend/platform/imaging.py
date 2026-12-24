from functools import lru_cache
import io
import math
from time import perf_counter

from .store import digest
from .ingest import read_image, check_geometry
from .review_flagging import calculate_review_flag


@lru_cache(maxsize=1)
def load():
    from backend.app.model import CHECKPOINT, load_model
    from backend.app.gradcam import GradCAM
    model, device = load_model()
    if model is None:
        raise RuntimeError("Checkpoint unavailable")
    return model, device, GradCAM(model), digest(CHECKPOINT.read_bytes())


def jpeg(image):
    out = io.BytesIO()
    image.save(out, "JPEG", quality=92)
    return out.getvalue()


def infer(data, ext):
    import torch
    from PIL import ImageStat
    from backend.app.model import preprocess, CLASSES, DISPLAY_CLASSES
    image, meta = read_image(data, ext)
    # Shortest training edge 150 px. Keep decoding independent of model suitability.
    check_geometry(image.width,image.height,minimum=128)
    model, device, cam, version = load()
    started = perf_counter()
    tensor = preprocess(image).to(device).requires_grad_(True)
    logits = model(tensor.unsqueeze(0))
    if tuple(logits.shape) != (1,len(CLASSES)) or not torch.isfinite(logits).all():
        raise ValueError("Invalid classifier output")
    scores = torch.softmax(logits, dim=1)[0].detach().cpu()
    elapsed = (perf_counter()-started)*1000
    index = int(scores.argmax())
    probs = {DISPLAY_CLASSES[k]: float(scores[i]) for i,k in enumerate(CLASSES)}
    top = sorted(probs.values(), reverse=True)
    result = dict(predicted_class=DISPLAY_CLASSES[CLASSES[index]], confidence=top[0],
                  model_version=version, class_order=list(CLASSES), logits=logits[0].detach().cpu().tolist(),
                  inference_ms=elapsed, probability_type="uncalibrated softmax",
                  explanation="Grad-CAM attribution only; no verified localization.",
                  probabilities=probs, margin=top[0]-top[1],
                  entropy_bits=-sum(p*math.log2(p) for p in top if p))
    result.update(calculate_review_flag(probs))
    stats = ImageStat.Stat(image.convert("L"))
    quality = dict(width=image.width, height=image.height, mean_brightness=stats.mean[0],
                   contrast_sd=stats.stddev[0], uniform=stats.stddev[0]==0)
    return result, quality, meta, version, jpeg(image), jpeg(cam.generate(tensor,index,image))
