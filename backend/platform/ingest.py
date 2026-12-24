"""Bounded parsers for untrusted research inputs."""
import csv
import hashlib
import io
import re
import subprocess
import zipfile
from pathlib import PurePosixPath

from defusedxml import ElementTree
from PIL import Image

MAX = 10 * 1024**2
KEYS = ("patient_id", "study_id", "accession", "study_uid", "study_date", "modality", "classification")
ALIASES = {"accession_number": "accession", "study_instance_uid": "study_uid", "patientid": "patient_id",
           "studyid": "study_id", "filename": "file", "impression": "classification", "category": "classification"}
IMAGES = {".png", ".jpg", ".jpeg", ".webp", ".dcm", ".dicom"}
DOCUMENTS = {".pdf", ".docx", ".csv", ".xlsx"}
LABELS = {"glioma": "Glioma", "meningioma": "Meningioma", "no tumor": "No Tumor",
          "notumor": "No Tumor", "pituitary": "Pituitary"}


def key(name):
    value = re.sub(r"[\s-]+", "_", str(name).strip().lower())
    return ALIASES.get(value, value)


def archive(data, limit=200 * 1024**2):
    z = zipfile.ZipFile(io.BytesIO(data))
    entries = z.infolist()
    if len(entries) > 5000 or sum(e.file_size for e in entries) > limit:
        raise ValueError("Archive expansion limit")
    if len({e.filename for e in entries}) != len(entries):
        raise ValueError("Repeated archive member name")
    for e in entries:
        path = PurePosixPath(e.filename)
        if path.is_absolute() or ".." in path.parts or "\\" in e.filename or e.flag_bits & 1:
            raise ValueError("Invalid archive member")
    return z


def rows(data, ext):
    if ext == ".xlsx":
        from openpyxl import load_workbook
        archive(data, 40 * 1024**2).close()
        book = load_workbook(io.BytesIO(data), read_only=True, data_only=True, keep_links=False)
        sheet = book.active
        if (sheet.max_column or 0) > 100 or (sheet.max_row or 0) > 10001:
            raise ValueError("Worksheet too large")
        records = sheet.values
    else:
        records = csv.reader(io.StringIO(data.decode("utf-8-sig")), strict=True)
    names = ["impression" if str(n).strip().lower()=="impression" else key(n)
             for n in next(records, [])]
    if not names or len(set(names)) != len(names) or len(names) > 100:
        raise ValueError("Invalid columns")
    for index, values in enumerate(records, 2):
        if index > 10001:
            raise ValueError("Too many rows")
        if not any(v is not None and str(v).strip() for v in values):
            continue
        if len(values) != len(names):
            yield index, {"_error": "Column count mismatch"}
        else:
            yield index, {k: str(v).strip() for k, v in zip(names, values) if v is not None and str(v).strip()}


def ocr(image, scores):
    buf = io.BytesIO()
    image.save(buf, "PNG")
    tsv = subprocess.run(["tesseract", "stdin", "stdout", "--psm", "6", "tsv"], input=buf.getvalue(),
                          capture_output=True, check=True, timeout=45).stdout.decode()


    lines = {}
    for row in csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE):
        if row["level"]=="5" and row.get("text"):
            line = (row["block_num"],row["par_num"],row["line_num"])
            lines.setdefault(line,[]).append(row["text"])
            if float(row["conf"])>=0:
                scores.append(float(row["conf"]))
    return "\n".join(" ".join(words) for words in lines.values())


def document(data, ext, scores=None):
    if ext == ".docx":
        with archive(data, 30 * 1024**2) as z:
            xml = ElementTree.fromstring(z.read("word/document.xml"))
            text = "\n".join("".join(t.text or "" for t in p.findall(".//{*}t"))
                             for p in xml.findall(".//{*}p"))
        return text, "docx"
    import pypdfium2 as pdf
    doc = pdf.PdfDocument(data)
    if not 1 <= len(doc) <= 40:
        raise ValueError("Page limit")
    pages, scanned = [], []
    for i, page in enumerate(doc):
        raw = page.get_textpage().get_text_bounded().strip()
        if not raw:
            if page.get_width() * page.get_height() * 4 > 16000000:
                raise ValueError("PDF page too large")
            raw = ocr(page.render(scale=2).to_pil(), scores if scores is not None else [])
            scanned.append(str(i+1))
        pages.append(raw)
    doc.close()
    if scanned and not any(page.strip() for page in pages):
        raise ValueError("OCR returned no readable text")
    return "\n\f\n".join(pages), "PDF OCR pages " + ",".join(scanned) if scanned else "PDF text"


def extract(text, record=None):
    if not text.strip() or len(text) > 500000:
        raise ValueError("Invalid extracted text length")
    found = {}
    conflicts = set()
    pairs = record.items() if record is not None else re.findall(r"(?m)^[ \t]*([\w -]+):[ \t]*([^\r\n]+)", text)
    pairs=list(pairs)
    explicit={v.strip().lower().rstrip(".") for k,v in pairs if k.strip().lower()=="classification"}
    for label, value in pairs:
        field = key(label)
        value = value.strip()
        # Keep hedging in the original impression span. Only an explicit
        # classification can supply a category, never strip hedging to infer one.
        if label.strip().lower()=="impression" and len(explicit)==1:
            tentative=re.fullmatch(r"(?:possible|probable|likely)\s+(\w+(?: \w+)?)\.?",value,re.I)
            if tentative and tentative[1].lower() in explicit.intersection(LABELS):
                continue
        if field not in KEYS or not value or len(value) > 256:
            continue
        if field in found and found[field] != value:
            conflicts.add(field)
        found[field] = value
    for field in conflicts:
        del found[field]
    return found, list(sorted(conflicts))


SECTIONS = {"findings":"finding", "finding":"finding", "impression":"impression",
            "conclusion":"conclusion","conclusions":"conclusion","negative_findings":"finding",
            "abnormality":"abnormality", "abnormalities":"abnormality",
            "region":"region", "anatomical_region":"region", "body_part":"region",
            "indication":"indication", "clinical_indication":"indication"}
HEDGE = re.compile(r"\b(possible|possibly|probable|likely|may|might|could|suggest\w*|suspect\w*|"
                   r"suspicious\s+(?:for|of)|concerning\s+for|can\s+not\s+(?:exclude|rule out)|"
                   r"uncertain|indeterminate|cannot|can't|not excluded|rule out|equivocal|questionable)\b|\?", re.I)
NEGATIVE = re.compile(r"^(?:no(?: evidence of)?|without|negative for|absent)\b", re.I)
SIZE = re.compile(r"\d+(?:\.\d+)?(?:\s*[x×]\s*\d+(?:\.\d+)?){0,2}\s*(?:mm|cm)\b", re.I)
# Consume the complete candidate before validating. Never restart inside a malformed value.
SIZE_TOKEN = re.compile(r"(?<![\w.,+−×-])(?:[+−-]\s*)?[\d.,]+(?:\s*[x×]\s*[+\-−\d.,]*)*\s*(?:mm|cm)\b",re.I)


def measurements(phrase, start):
    for candidate in SIZE_TOKEN.finditer(phrase):
        if SIZE.fullmatch(candidate[0]) and not re.search(r"(?:\d\s*[x×]|[+−-])\s*$",
                                                          phrase[:candidate.start()],re.I):
            yield [start+candidate.start(),start+candidate.end()]


def references(text, document_id, method, record=None):
    """Unicode character offsets into the stored report body, never copied narrative in metadata."""
    refs = []
    scanned = set(method.removeprefix("PDF OCR pages ").split(",")) if "OCR" in method else set()
    def add(section, value, start, page):
        phrase = value.strip()
        if not phrase:
            return
        if len(refs) >= 512:
            return
        start += len(value)-len(value.lstrip())
        polarity, certainty = "unspecified", "explicit"
        if section in {"classification","finding","impression","abnormality","conclusion"}:
            if re.match(r"^(?:no (?:evidence of )?|not )(?:suspicious (?:for|of)|concerning for)\b",phrase,re.I):
                polarity = "negative"
            elif HEDGE.search(phrase):
                certainty = "uncertain"
            elif NEGATIVE.search(phrase) and not re.search(r"[,;]|\b(but|however|except|change|interval|new)\b", phrase, re.I):
                polarity = "negative"
            elif phrase.lower().rstrip(".")=="notumor":
                polarity = "negative"
            elif phrase.lower().rstrip(".") in LABELS:
                polarity = "positive"
        spans = list(measurements(phrase,start))
        refs.append(dict(section=section, polarity=polarity, certainty=certainty,
                         category=LABELS.get(phrase.lower().rstrip(".")) if section in
                         {"finding","classification","impression","abnormality","conclusion"} else None,
                         text_sha256=hashlib.sha256(phrase.encode()).hexdigest(),
                         document_id=str(document_id), page=page, start=start, end=start+len(phrase),
                         measurements=spans, extraction_method="rules/ocr" if str(page) in scanned else "rules",
                         confidence=None))
    def section_for(label):
        name = re.sub(r"[\s-]+", "_", label.strip().lower())
        return SECTIONS.get(name, key(label) if key(label) in KEYS else None)
    if record is not None:
        offset = 0
        for label, value in record.items():
            section = section_for(label)
            if section:
                for part in re.finditer(r".+?(?:[;!?]|\.(?=\s|$)|$)",value,re.M):
                    add(section,part[0],offset+len(label)+2+part.start(),None)
            offset += len(label)+len(value)+3
        return refs
    offset = 0
    for number, body in enumerate(text.split("\n\f\n"), 1):
        page = number if method.startswith("PDF") else None
        section = None
        for line in body.splitlines(keepends=True):
            match = re.match(r"^[ \t]*([\w -]+):[ \t]*", line)
            if match:
                section = section_for(match[1])
            if section:
                pos = match.end() if match else 0
                for part in re.finditer(r".+?(?:[;!?]|\.(?=\s|$)|$)",line[pos:].rstrip()):
                    add(section,part[0],offset+pos+part.start(),page)
                if section in KEYS:
                    section = None
            offset += len(line)
        offset += 3
    return refs


def check_geometry(width,height,minimum=1):
    if min(width,height)<minimum or width*height>16000000 or max(width,height)>2*min(width,height):
        raise ValueError("Invalid image dimensions or aspect ratio")


def read_image(data, ext):
    ext = ext.lower()
    if ext not in IMAGES:
        raise ValueError("Unsupported image extension")
    meta = {}
    if ext in (".dcm", ".dicom"):
        import pydicom
        import numpy as np
        from pydicom.pixels import apply_modality_lut, apply_voi_lut
        ds = pydicom.dcmread(io.BytesIO(data))
        check_geometry(ds.Columns,ds.Rows)
        if (ds.Modality != "MR" or ds.Rows * ds.Columns > 16000000 or
                int(ds.get("NumberOfFrames", 1)) != 1 or ds.PhotometricInterpretation not in ("MONOCHROME1", "MONOCHROME2")
                or ds.file_meta.TransferSyntaxUID.is_compressed or ds.get("BurnedInAnnotation") == "YES"):
            raise ValueError("Unsupported DICOM")
        for k, tag in {"patient_id":"PatientID", "study_id":"StudyID", "accession":"AccessionNumber",
                       "study_uid":"StudyInstanceUID", "study_date":"StudyDate", "modality":"Modality",
                       "series_uid":"SeriesInstanceUID", "instance":"InstanceNumber", "sop_uid":"SOPInstanceUID"}.items():
            if ds.get(tag) is not None and str(ds.get(tag)).strip():
                meta[k] = str(ds.get(tag)).strip()
        if "study_uid" not in meta or "series_uid" not in meta:
            raise ValueError("Missing DICOM identifiers")
        arr = apply_voi_lut(apply_modality_lut(ds.pixel_array, ds), ds).astype(float)
        arr = (arr-arr.min()) / max(float(np.ptp(arr)), 1e-8)
        if ds.PhotometricInterpretation == "MONOCHROME1":
            arr = 1-arr
        image = Image.fromarray((255*arr).astype("uint8"))
    else:
        try:
            image = Image.open(io.BytesIO(data))
            expected = {".jpg":"JPEG",".jpeg":"JPEG",".png":"PNG",".webp":"WEBP"}
            if image.format != expected[ext] or getattr(image,"is_animated",False):
                raise ValueError("Unsupported or mismatched image format")
            check_geometry(image.width,image.height)
            image.verify()
            image = Image.open(io.BytesIO(data))
            image.load()
        except (OSError, SyntaxError, Image.DecompressionBombError) as exc:
            raise ValueError("Corrupt or oversized image") from exc
    image = image.convert("RGB")
    image.thumbnail((1024,1024))
    return image, meta
