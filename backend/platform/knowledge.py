"""Small reviewed-source index. Passages are editorial paraphrases, never patient facts."""
import re
from typing import Literal
from pydantic import BaseModel, ConfigDict


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Source(Strict):
    id: str
    kind: Literal["reference","report","prediction","flag","review"]
    title: str
    text: str
    publisher: str | None = None
    url: str | None = None
    date: str | None = None
    section: str | None = None
    study: str | None = None
    item: str | None = None
    document: str | None = None
    page: int | None = None
    start: int | None = None
    end: int | None = None
    certainty: str | None = None
    polarity: str | None = None
    method: str | None = None
    related: list[str] = []


def ref(key,title,publisher,url,section,text,date=None):
    return Source(id=key,kind="reference",title=title,publisher=publisher,url=url,section=section,
                  text=text,date=date)


NCI="National Cancer Institute"
LIBRARY=[
    ref("K1","Meningioma: Diagnosis and Treatment",NCI,
        "https://www.cancer.gov/rare-brain-spine-tumor/tumors/meningioma","Origin",
        "Meningiomas arise in the membranes covering the brain and spinal cord. They often grow along the dura, the outer covering. A category label cannot determine tissue grade.","Updated 2024-08-20"),
    ref("K2","Imaging and diagnostic advances for intracranial meningiomas","Neuro-Oncology",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC6347083/","MRI and differential diagnosis",
        "A dural tail is enhancement of adjacent dura. It can reflect reactive change or tumor involvement. Other dural masses include metastasis, lymphoma and solitary fibrous tumor. This feature alone cannot settle the diagnosis.","Published 2019-01-14"),
    ref("K3","Definition of glioma",NCI,
        "https://www.cancer.gov/publications/dictionaries/cancer-terms/def/glioma","Dictionary of Cancer Terms",
        "Glioma is a family of tumors arising from glial cells in the brain or spinal cord. The general term covers tumors of different grades."),
    ref("K4","Glioblastoma in adults: A Society for Neuro-Oncology (SNO) and European Society of Neuro-Oncology (EANO) "
        "consensus review on current management and future directions","Society for Neuro-Oncology and European Society of Neuro-Oncology",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC12908567/","Imaging of adult glioblastoma",
        "In adult glioblastoma, T2/FLAIR sequences can show non-enhancing abnormalities between separate enhancing components. FLAIR means fluid-attenuated inversion recovery. This example is specific to glioblastoma and cannot establish a glioma subtype.","2025"),
    ref("K5","Radiology of the Pituitary","Endotext · NCBI Bookshelf",
        "https://www.ncbi.nlm.nih.gov/books/NBK279161/","MRI technique and pituitary microadenomas",
        "Pituitary MRI commonly uses thin coronal and sagittal T1 sections before and after contrast. Some microadenomas have lower T1 signal than the surrounding gland. Stalk displacement alone is unreliable.","2023"),
    ref("K6","Symptoms of Pituitary Tumors",NCI,
        "https://www.cancer.gov/types/pituitary/symptoms","Hormone effects",
        "Pituitary tumors may affect hormone production through secretion or pressure on the gland. Symptoms can have other causes. A classifier label cannot establish hormone function.","Updated 2025-03-28"),
    ref("K7","How to Read Your Brain MRI Radiology Report","RadiologyInfo · ACR and RSNA",
        "https://www.radiologyinfo.org/en/info/article-brain-mri-report","Findings and impression",
        "Findings describe observations. The impression summarizes the radiologist’s conclusions and may indicate where comparison with earlier imaging or clinical context matters.","Reviewed 2024-04-09"),
]
# Preserve concise model context independently of the full bibliographic citation.
SHORT_TITLES={"K4":"Glioblastoma in adults: SNO and EANO consensus review"}
TOPICS={"meningioma":("K1","K2"),"glioma":("K3","K4"),"pituitary":("K5","K6"),"report":("K7",)}
PATTERNS={"meningioma":r"\b(meningiomas?|dural tail)\b","glioma":r"\b(gliomas?|glioblastomas?|flair)\b",
          "pituitary":r"\b(pituitary|microadenomas?)\b","report":r"\b(impression|findings|radiology report)\b"}


def topics(text):
    return [k for k,p in PATTERNS.items() if re.search(p,text,re.I)]


def retrieve(question, previous="", case=""):
    # Never substitute a case topic for an explicit, unrelated disease query.
    q=question.lower()
    names=topics(q)
    specific=[n for n in names if n!="report"]
    followup=re.search(r"\b(it|its|this|these|that|those|condition|disease|characteristics|features|literature|more)\b",q)
    if not specific and followup and not re.search(r"\b(what is|define|explain) (?:an? )?(?!this\b|that\b|it\b|those\b|these\b)\w+",q):
        for text in [*reversed(previous.splitlines()),case]:
            specific=[n for n in topics(text) if n!="report"]
            if specific:
                break
    ids=[key for n in (specific or names) for key in TOPICS[n]]
    if not ids:
        return []
    imaging=bool(re.search(r"imag|characteristic|differential|flair|feature|tail",q))
    preferred={"K2","K4","K5"} if imaging else {"K1","K3","K6","K7"}
    return sorted([s for s in LIBRARY if s.id in ids],key=lambda s:s.id not in preferred)[:4]
