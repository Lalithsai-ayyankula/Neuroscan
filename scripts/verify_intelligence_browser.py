"""Offline production bundle and simulated HTTP contracts. No application server or credentials."""
import json
import os
from pathlib import Path
import subprocess
from urllib.parse import parse_qs, urlsplit
from playwright.sync_api import sync_playwright

BUILD = """
import {build} from 'vite'
import react from '@vitejs/plugin-react'
const result = await build({configFile:false,envFile:false,plugins:[react()],logLevel:'silent',
  define:{'import.meta.env.VITE_PLATFORM':JSON.stringify('1')},build:{write:false,copyPublicDir:false}})
const assets={}
for (const chunk of result.output)
  assets['/'+chunk.fileName] = Buffer.from(chunk.code??chunk.source).toString('base64')
process.stdout.write(JSON.stringify(assets))
"""
ORIGIN="https://neuroscan.invalid"
STUDY="11111111-2222-3333-4444-555555555555"
STUDY2="aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"


def run():
    import base64
    import hashlib
    import io
    from PIL import Image, ImageDraw, ImageFilter

    root=Path(__file__).resolve().parents[1]
    files=json.loads(subprocess.check_output(["node","--input-type=module","-e",BUILD],cwd=root/"frontend"))
    capture_phase4f=os.environ.get("NEUROSCAN_CAPTURE_PHASE4F")=="1"
    capture_phase4g=os.environ.get("NEUROSCAN_CAPTURE_PHASE4G")=="1"
    capture_phase4d=os.environ.get("NEUROSCAN_CAPTURE_PHASE4D")=="1"
    capture_phase4e=os.environ.get("NEUROSCAN_CAPTURE_PHASE4E")=="1"
    capture_screenshots=(
        os.environ.get("NEUROSCAN_CAPTURE_SCREENSHOTS")=="1"
        or os.environ.get("NEUROSCAN_CAPTURE_PHASE4C")=="1"
        or capture_phase4f
        or capture_phase4g
        or capture_phase4d
        or capture_phase4e
    )
    capture_phase4c=os.environ.get("NEUROSCAN_CAPTURE_PHASE4C")=="1"
    screenshot_dir=root/"engineering"/"ai"/(
        "phase4g-screenshots" if capture_phase4g
        else "phase4f-screenshots" if capture_phase4f
        else "phase4e-screenshots" if capture_phase4e
        else "phase4d-screenshots" if capture_phase4d
        else "phase4c-screenshots" if capture_phase4c
        else "phase4b-screenshots"
    )
    if capture_screenshots:
        screenshot_dir.mkdir(parents=True,exist_ok=True)
    def capture(page,name):
        if capture_screenshots and (not (capture_phase4f or capture_phase4g) or name.startswith("dashboard-")):
            scroll_y=page.evaluate("window.scrollY")
            page.evaluate("window.scrollTo(0,0)")
            page.wait_for_timeout(50)
            page.screenshot(path=str(screenshot_dir/name),full_page=True,animations="disabled")
            page.evaluate("(y)=>window.scrollTo(0,y)",scroll_y)
    def assert_no_overflow(page,width):
        page.set_viewport_size(dict(width=width,height=850))
        page.wait_for_timeout(250)
        document_width=page.evaluate("document.documentElement.scrollWidth")
        assert document_width<=width,("horizontal overflow",width,document_width)
    history=dict(id="thread",study=STUDY,flag=None,updated="2026-01-01T00:00:00Z",messages=[])
    state=dict(
        available=False,
        error=True,
        records_fail=False,
        hold_images=False,
        fail_overlay=False,
        hold_report_text=False,
        fail_report_text=False,
        report_text_requests=0,
        reviews_fail_once=False,
        hold_reviews=False,
        overview_fail_once=False,
        empty_dashboard=False,
        overview_requests=0,
        review_requests=0,
    )
    pending_image_routes=[]
    pending_report_text_routes=[]
    pending_review_routes=[]
    batch_id="bbbbbbbb-1111-2222-3333-444444444444"
    report_id="cccccccc-1111-2222-3333-444444444444"
    report_text=(
        "Study ID: STUDY-42\n"
        "Modality: MR\n"
        "Clinical indication: Headache 🧠 follow-up.\n"
        "Findings: No acute hemorrhage.\n"
        "\f\n"
        "Classification: Meningioma\n"
        "Classification: No Tumor\n"
        "Impression: Possible meningioma measuring 12 x 8 mm.\n"
    )
    finding_text="No acute hemorrhage."
    impression_text="Possible meningioma measuring 12 x 8 mm."
    proposal_quote="Possible meningioma"
    measurement_start=report_text.index("12 x 8 mm")
    def report_span(section, phrase, page, polarity, certainty, measurements=None):
        start=report_text.index(phrase)
        category={"meningioma":"Meningioma","no tumor":"No Tumor"}.get(phrase.lower())
        return dict(section=section,polarity=polarity,certainty=certainty,category=category,
                    text_sha256=hashlib.sha256(phrase.encode()).hexdigest(),document_id=report_id,
                    page=page,start=start,end=start+len(phrase),
                    measurements=measurements or [],extraction_method="rules",confidence=None)
    report_fields=dict(
        study_id="STUDY-42",
        modality="MR",
        conflicts=["classification"],
        extraction_method="rules",
        unreadable_pages=[],
        source_spans=[
            report_span("indication","Headache 🧠 follow-up.",1,"unspecified","explicit"),
            report_span("finding",finding_text,1,"negative","explicit"),
            report_span("classification","Meningioma",2,"positive","explicit"),
            report_span("classification","No Tumor",2,"negative","explicit"),
            report_span("impression",impression_text,2,"unspecified","uncertain",
                        [[measurement_start,measurement_start+len("12 x 8 mm")]]),
        ],
        unverified_proposal=dict(
            category="meningioma",quote=proposal_quote,method="ollama",model="synthetic-model",
            document_id=report_id,start=report_text.index(proposal_quote),
            end=report_text.index(proposal_quote)+len(proposal_quote),confidence=None),
    )
    mismatched_span=report_span("finding",finding_text,1,"negative","explicit")
    mismatched_span["document_id"]="dddddddd-1111-2222-3333-444444444444"
    report_fields["source_spans"].append(mismatched_span)
    def synthetic_mri(overlay=False):
        size=(640,512)
        image=Image.new("RGB",size,(9,15,23))
        draw=ImageDraw.Draw(image)
        draw.ellipse((54,22,586,490),fill=(113,126,133))
        draw.ellipse((76,44,564,468),fill=(17,25,32))
        draw.ellipse((106,83,318,438),fill=(78,91,99))
        draw.ellipse((322,83,534,438),fill=(83,96,103))
        draw.ellipse((124,103,300,416),fill=(105,116,122))
        draw.ellipse((340,103,516,416),fill=(107,118,123))
        for offset in range(0,7):
            y=145+offset*35
            draw.arc((137,y-24,286,y+24),180,360,fill=(48,61,68),width=5)
            draw.arc((354,y-24,503,y+24),180,360,fill=(48,61,68),width=5)
        draw.line((320,94,320,432),fill=(37,49,56),width=7)
        if overlay:
            heat=Image.new("RGBA",size,(0,0,0,0))
            heat_draw=ImageDraw.Draw(heat)
            heat_draw.ellipse((275,205,444,350),fill=(229,103,61,150))
            heat_draw.ellipse((312,231,402,320),fill=(245,191,85,125))
            heat=heat.filter(ImageFilter.GaussianBlur(24))
            image=Image.alpha_composite(image.convert("RGBA"),heat).convert("RGB")
        output=io.BytesIO()
        image.save(output,format="JPEG",quality=90)
        return output.getvalue()

    image_fixtures={"preview":synthetic_mri(),"overlay":synthetic_mri(overlay=True)}
    record_data=[
        dict(id="record-report",job=batch_id,study=STUDY,locator="0:synthetic-report.pdf",
             state="done",stage="ocr",metadata={"study_id":"STUDY-42"},error=None,
             created="2026-01-03T10:30:00+00:00",kind="reports",name="synthetic-report.pdf",
             study_id="STUDY-42",accession=None,study_uid=None,external_id="SYNTH-001",
             report_id=report_id,fields=report_fields,missing=["patient_id","study_date","classification"],
             confidence=None,status="review",method="PDF text"),
        dict(id="record-report-pending",job=batch_id,study=STUDY,locator="3:pending-report.pdf",
             state="running",stage="extract",metadata={"study_id":"STUDY-42"},error=None,
             created="2026-01-03T11:00:00+00:00",kind="reports",name="pending-report.pdf",
             study_id="STUDY-42",accession=None,study_uid=None,external_id=None,
             report_id=None,fields=None,missing=None,confidence=None,status=None,method=None),
        dict(id="record-mri",job=batch_id,study=STUDY,locator="1:synthetic-mri.png",
             state="done",stage="done",metadata={"ext":".png","modality":"MR","study_date":"2026-01-02"},
             error=None,created="2026-01-02T09:15:00+00:00",kind="mri",name="synthetic-mri.png",
             study_id="STUDY-42",accession="SYN-ACC-1",study_uid=None,external_id=None,
             quality={"width":640,"height":512,"mean_brightness":92.4,"contrast_sd":31.2,"uniform":False},
             model_version="a"*64,
             result=dict(
                 predicted_class="Meningioma",
                 confidence=0.83,
                 probabilities=dict(glioma=0.08,meningioma=0.83,notumor=0.03,pituitary=0.06),
                 probability_type="uncalibrated softmax",
                 model_version="a"*64,
                 inference_ms=83.7,
                 explanation="Grad-CAM attribution only; no verified localization.",
                 summary="Synthetic research summary for UI verification only.",
                 summary_source="Template / local LLM disabled",
                 review_flag="unflagged",
                 review_flag_reason="maximum_probability_at_or_above_threshold",
                 review_flag_threshold=0.6,
                 review_flag_probability=0.83,
                 review_flag_rule_version="low-confidence-review-v1",
             )),
        dict(id="record-mri-flagged",job=batch_id,study=STUDY,locator="4:synthetic-flagged.png",
             state="done",stage="done",metadata={"ext":".png"},error=None,
             created="2026-01-04T09:15:00+00:00",kind="mri",name="synthetic-flagged.png",
             study_id="STUDY-42",accession=None,study_uid=None,external_id=None,
             result=dict(
                 predicted_class="Glioma",confidence=0.55,
                 probabilities={"Glioma":0.55,"Meningioma":0.15,"No Tumor":0.15,"Pituitary":0.15},
                 probability_type="uncalibrated softmax",
                 review_flag="flagged",
                 review_flag_reason="maximum_probability_below_threshold",
                 review_flag_threshold=0.6,
                 review_flag_probability=0.55,
                 review_flag_rule_version="low-confidence-review-v1",
             )),
        dict(id="record-mri-historical",job=batch_id,study=STUDY,locator="5:historical.png",
             state="done",stage="done",metadata={"ext":".png"},error=None,
             created="2025-12-31T09:15:00+00:00",kind="mri",name="historical.png",
             study_id="STUDY-42",accession=None,study_uid=None,external_id=None,
             result=dict(
                 predicted_class="No Tumor",confidence=0.9,
                 probabilities={"Glioma":0.02,"Meningioma":0.03,"No Tumor":0.9,"Pituitary":0.05},
                 probability_type="uncalibrated softmax",
             )),
        dict(id="record-mri-pending",job=batch_id,study=STUDY,locator="2:pending-mri.png",
             state="running",stage="mri",metadata={"ext":".png"},error=None,
             created="2026-01-01T08:00:00+00:00",kind="mri",name="pending-mri.png",
             study_id="STUDY-42",accession=None,study_uid=None,external_id=None),
    ]
    review_data=[
        dict(id="review-open",item="record-mri",status="open",study=STUDY,
             locator="1:synthetic-mri.png",comparison="classification",
             explanation="The report and MRI model classifications differ.",
             reason="classification / Classification differs / record-report"),
        dict(id="review-deferred",item="record-report",status="deferred",study=STUDY,
             locator="0:synthetic-report.pdf",comparison="study_date",
             explanation="The source records contain different study dates.",
             reason="study_date / Date mismatch / record-mri"),
        dict(id="review-resolved",item="record-mri",status="resolved",study=STUDY,
             locator="1:synthetic-mri.png",comparison="modality",
             explanation="Previously reviewed synthetic task.",
             reason="modality / Resolved / record-report"),
    ]
    errors=[]
    def handle(route):
        req=route.request
        if not req.url.startswith(ORIGIN+"/"):
            errors.append("External request")
            return route.abort()
        path=urlsplit(req.url).path
        if path=="/" or (not path.startswith("/api/") and path not in files):
            path="/index.html"
        if path in files:
            mime={".html":"text/html",".css":"text/css",".js":"application/javascript"}.get(Path(path).suffix,"application/octet-stream")
            return route.fulfill(body=base64.b64decode(files[path]),content_type=mime)
        tail=path.split("/")[-1]
        if tail=="overview":
            state["overview_requests"]+=1
            if state["overview_fail_once"]:
                state["overview_fail_once"]=False
                return route.fulfill(status=503,json={"detail":"Synthetic overview unavailable"})
            if state["empty_dashboard"]:
                data=dict(
                    user=dict(role="reviewer",login="synthetic",organization="Offline"),
                    totals=dict(images=0,reports=0,studies=0,patients=0,duplicates=0,failed=0,pending=0,reviews=0),
                    distribution=[],missing=[],batches=[],local_llm=False,
                    review_flagging=dict(rule_version="low-confidence-review-v1",threshold=0.6,
                        description="Low-confidence review flag: an operational research heuristic based on the highest uncalibrated model softmax probability. It is not a diagnosis, clinical risk score, or validated measure of model uncertainty.",
                        total_images=0,flagged=0,unflagged=0,total_valid=0,unavailable=0),
                )
            else:
                data=dict(
                    user=dict(role="reviewer",login="synthetic",organization="Offline"),
                    totals=dict(images=3,reports=1,studies=1,patients=1,duplicates=0,failed=1,pending=1,reviews=2),
                    distribution=[dict(label="Meningioma",n=1),dict(label="Glioma",n=1),dict(label="No Tumor",n=1)],missing=[],
                    review_flagging=dict(rule_version="low-confidence-review-v1",threshold=0.6,
                        description="Low-confidence review flag: an operational research heuristic based on the highest uncalibrated model softmax probability. It is not a diagnosis, clinical risk score, or validated measure of model uncertainty.",
                        total_images=3,flagged=1,unflagged=1,total_valid=2,unavailable=1),
                    batches=[dict(id=batch_id,kind="mri",created="2026-01-03T10:00:00+00:00",
                                  cancelled=False,total=3,completed=1,failed=1,duplicates=0,pending=1)],
                    local_llm=False,
                )
        elif tail=="login":
            data=dict(token="synthetic-browser-only")
        elif tail=="records":
            if state["records_fail"]:
                state["records_fail"]=False
                return route.fulfill(status=503,json={"detail":"Synthetic records unavailable"})
            query=parse_qs(urlsplit(req.url).query)
            q=query.get("query",[""])[0].lower()
            study=query.get("study",[None])[0]
            offset=int(query.get("offset",["0"])[0])
            matching=[] if state["empty_dashboard"] else [
                record for record in record_data
                if (not q or q in " ".join(str(value or "") for value in record.values()).lower())
                and (not study or record["study"]==study)
            ]
            data=matching[offset:offset+50]
        elif tail=="reviews":
            state["review_requests"]+=1
            if state["reviews_fail_once"]:
                state["reviews_fail_once"]=False
                return route.fulfill(status=503,json={"detail":"Synthetic review queue unavailable"})
            if state["hold_reviews"]:
                pending_review_routes.append(route)
                return
            offset=int(parse_qs(urlsplit(req.url).query).get("offset",["0"])[0])
            data=[] if state["empty_dashboard"] else review_data[offset:offset+50]
        elif path.startswith("/api/platform/items/"):
            part=tail
            item_id=path.split("/")[-2]
            if part=="text":
                if item_id!="record-report":
                    return route.fulfill(status=404,json={"detail":"Synthetic report text not found"})
                state["report_text_requests"]+=1
                if state["hold_report_text"]:
                    pending_report_text_routes.append(route)
                    return
                if state["fail_report_text"]:
                    state["fail_report_text"]=False
                    return route.fulfill(status=503,json={"detail":"Synthetic report text unavailable"})
                return route.fulfill(body=report_text,content_type="text/plain")
            if part not in image_fixtures:
                return route.fulfill(status=404,json={"detail":"Synthetic item resource not found"})
            if item_id=="record-mri-pending":
                return route.fulfill(status=404,json={"detail":"Preview is not available before processing"})
            if item_id!="record-mri":
                return route.fulfill(status=404,json={"detail":"Synthetic image not found"})
            if state["hold_images"]:
                pending_image_routes.append(route)
                return
            if part=="overlay" and state["fail_overlay"]:
                state["fail_overlay"]=False
                return route.fulfill(status=503,json={"detail":"Synthetic Grad-CAM response unavailable"})
            return route.fulfill(body=image_fixtures[part],content_type="image/jpeg")
        elif tail=="availability":
            data=dict(available=state["available"],reason="Synthetic model offline")
        elif tail=="studies":
            data=[dict(id=STUDY,label="Synthetic study"),dict(id=STUDY2,label="Second synthetic study")]
        elif tail=="suggestions":
            data=["Explain the impression."]
        elif tail=="sources":
            data=[]
        elif tail=="conversations":
            data=history if req.method=="POST" else ([history] if history["messages"] else [])
        elif tail=="thread":
            data=history
        elif path.startswith("/api/platform/jobs/"):
            data=[dict(id=record_data[0]["id"],locator=record_data[0]["locator"],
                       stage="ocr",state="done",error=None,attempts=[],kind="reports")]
        elif tail=="messages":
            body=req.post_data_json
            assert body["study"]==STUDY and body["turn"]==0
            if state["error"]:
                state["error"]=False
                return route.fulfill(status=503,json={"detail":"Synthetic request interrupted"})
            history["messages"]=[dict(role="user",content=body["question"],at=history["updated"]),
                dict(role="assistant",status="grounded",content="Synthetic response [1]",at=history["updated"],model="fixture",
                sources=[dict(id="R1",title="Impression",text="Synthetic source only",page=1)])]
            data=history
        else:
            return route.fulfill(status=404,body="")
        route.fulfill(json=data)

    with sync_playwright() as pw:
        browser=pw.chromium.launch()
        page=browser.new_page(viewport=dict(width=1440,height=900),service_workers="block")
        page.set_default_timeout(7000)
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.route("**/*",handle)
        page.add_init_script("sessionStorage.setItem('ns-session','synthetic-browser-only')")
        unauth=browser.new_page(viewport=dict(width=1280,height=900),service_workers="block")
        unauth.set_default_timeout(7000)
        unauth.on("pageerror",lambda e:errors.append(str(e)))
        unauth.route("**/*",handle)
        unauth.goto(ORIGIN+"/studies/"+STUDY+"/reports")
        unauth.wait_for_url("**/login")
        assert urlsplit(unauth.url).path=="/login",unauth.url
        unauth.get_by_label("Username").fill("synthetic")
        unauth.get_by_label("Password").fill("synthetic-password")
        unauth.get_by_role("button",name="Sign in").click()
        unauth.get_by_role("heading",name="Study reports").wait_for()
        assert urlsplit(unauth.url).path=="/studies/"+STUDY+"/reports",unauth.url
        unauth.get_by_label("Current study context").get_by_text("Study "+STUDY[:8]).wait_for()
        capture(unauth,"study-reports-1280.png")
        unauth.reload()
        unauth.get_by_role("heading",name="Study reports").wait_for()
        assert urlsplit(unauth.url).path=="/studies/"+STUDY+"/reports",unauth.url
        unauth.goto(ORIGIN+"/missing-route")
        unauth.get_by_role("heading",name="Page not found").wait_for()
        unauth.get_by_role("link",name="Return to worklist").click()
        unauth.get_by_role("heading",name="Dashboard").wait_for()
        unauth.close()
        page.goto(ORIGIN)
        page.get_by_role("heading",name="Dashboard").wait_for()
        page.get_by_role("heading",name="Recent study activity").wait_for()
        page.get_by_role("heading",name="Prediction distribution").wait_for()
        page.get_by_role("heading",name="Pending reviews").wait_for()
        page.get_by_role("heading",name="Review summary").wait_for()
        assert page.locator(".dashboard-metric").count()==4
        assert page.locator(".dashboard-prediction-row").count()==4
        assert page.locator(".dashboard-prediction-row").filter(has_text="Meningioma").get_by_text("1",exact=True).count()==1
        assert page.get_by_text("Low-confidence review flags",exact=True).count()==1
        page.get_by_text("Configured threshold for new analyses:",exact=False).wait_for()
        page.get_by_text("It is not a diagnosis, clinical risk score, or validated measure of model uncertainty.",exact=False).wait_for()
        page.locator(".dashboard-flagging-donut").get_by_text("2",exact=True).wait_for()
        assert page.locator(".dashboard-flagging-legend dd").all_text_contents()==["1","1","1"]
        flag_legend=page.locator(".dashboard-flagging-legend")
        flag_legend.get_by_text("Low-confidence review flag",exact=True).wait_for()
        flag_legend.get_by_text("No low-confidence flag",exact=True).wait_for()
        flag_legend.get_by_text("Flag unavailable",exact=True).wait_for()
        page.locator(".worklist-recent-row").filter(has_text="synthetic-flagged.png").get_by_text(
            "Low-confidence review flag",exact=True).wait_for()
        page.locator(".worklist-recent-row").filter(has_text="historical.png").get_by_text(
            "Flag unavailable",exact=True).wait_for()
        page.locator(".dashboard-review-summary").get_by_text("Completed reviews",exact=True).wait_for()
        page.get_by_text("The API does not return an organization-wide completed-review count",exact=False).wait_for()
        assert page.locator(".dashboard-review-row").count()==2
        assert page.locator(".worklist-action-links a").count()==6
        assert page.get_by_role("link",name="Analyze MRI").get_attribute("href")=="/intake/mri"
        page.get_by_role("link",name="Batch bbbbbbbb").wait_for()
        capture(page,"dashboard-1440.png" if capture_phase4f or capture_phase4g else "worklist-1440.png")
        page.set_viewport_size(dict(width=390,height=850))
        page.wait_for_timeout(250)
        capture(page,"dashboard-390.png")
        for width in (1440,1280,1024,768,390,320):
            assert_no_overflow(page,width)

        before_refresh=state["review_requests"]
        state["hold_reviews"]=True
        page.get_by_role("button",name="Refresh").click()
        page.get_by_text("Loading review tasks…",exact=True).wait_for()
        assert len(pending_review_routes)==1
        state["hold_reviews"]=False
        pending_review_routes[0].fulfill(json=review_data)
        pending_review_routes.clear()
        page.get_by_text("1:synthetic-mri.png",exact=True).wait_for()
        assert state["review_requests"]>before_refresh

        state["reviews_fail_once"]=True
        page.get_by_role("button",name="Refresh").click()
        page.get_by_text("Synthetic review queue unavailable",exact=False).wait_for()
        page.locator(".dashboard-review-panel").first.get_by_role("button",name="Retry").click()
        page.get_by_text("1:synthetic-mri.png",exact=True).wait_for()

        state["empty_dashboard"]=True
        page.get_by_role("button",name="Refresh").click()
        page.get_by_text("No MRI analyses have completed yet.",exact=True).wait_for()
        page.get_by_text("No records are available yet. New MRI and report activity will appear here.",exact=True).wait_for()
        page.get_by_text("No processing batches have been submitted.",exact=True).wait_for()
        page.get_by_text("No unresolved human reviews.",exact=True).wait_for()
        state["empty_dashboard"]=False
        page.get_by_role("button",name="Refresh").click()
        page.get_by_text("1:synthetic-mri.png",exact=True).wait_for()

        state["overview_fail_once"]=True
        page.get_by_role("button",name="Refresh").click()
        page.get_by_text("Workspace summary unavailable",exact=False).wait_for()
        page.locator(".worklist-loading").get_by_role("button",name="Retry").click()
        page.get_by_role("heading",name="Prediction distribution").wait_for()

        page.get_by_role("link",name="Analyze MRI").click()
        page.wait_for_url("**/intake/mri")
        page.get_by_role("heading",name="Import MRI images").wait_for()
        page.go_back()
        page.get_by_role("heading",name="Dashboard").wait_for()
        page.set_viewport_size(dict(width=1440,height=900))
        page.get_by_role("link",name="Batch bbbbbbbb").click()
        page.wait_for_url("**/processing/"+batch_id)
        page.get_by_role("heading",name="Batch BBBBBBBB").wait_for()
        page.get_by_role("link",name="Worklist").click()
        page.get_by_role("heading",name="Dashboard").wait_for()
        page.get_by_role("link",name="New MRI analysis").click()
        page.wait_for_url("**/intake/mri")
        page.locator("nav[aria-label='Workspace navigation']").get_by_text("Worklist",exact=True).click()
        page.get_by_role("heading",name="Dashboard").wait_for()
        page.locator("nav").get_by_text("Clinical Intelligence",exact=True).click()
        page.get_by_text("Explore medical references").wait_for()
        page.get_by_text("Synthetic model offline",exact=False).wait_for()
        send=page.get_by_role("button",name="Send question")
        assert send.is_disabled()
        state["available"]=True
        page.get_by_text("Retry",exact=True).click()
        study_select=page.locator(".ci-history select")
        study_select.select_option(STUDY)
        page.get_by_label("Current study context").get_by_text("Study "+STUDY[:8]).wait_for()
        assert urlsplit(page.url).path=="/studies/"+STUDY+"/intelligence",page.url
        page.locator(".ci-heading").get_by_text("Synthetic study",exact=False).wait_for()
        study_select.select_option(STUDY2)
        page.get_by_label("Current study context").get_by_text("Study "+STUDY2[:8]).wait_for()
        assert urlsplit(page.url).path=="/studies/"+STUDY2+"/intelligence",page.url
        assert page.locator(".study-context code").inner_text()==STUDY2
        study_select=page.locator(".ci-history select")
        study_select.select_option(STUDY)
        page.get_by_label("Current study context").get_by_text("Study "+STUDY[:8]).wait_for()
        page.get_by_text("Explain the impression.",exact=True).click()
        page.evaluate("""window.observed=[];new MutationObserver(()=>observed.push(document.body.innerText))
          .observe(document.body,{childList:true,subtree:true})""")
        send.click()
        page.get_by_text("Synthetic request interrupted",exact=False).wait_for()
        assert page.evaluate("observed.some(t=>t.includes('Checking sources'))")
        page.get_by_text("Retry",exact=True).click()
        send.click()
        page.wait_for_url("**conversation=thread")
        assert "conversation=thread" in page.url,page.url
        page.get_by_label("Current study context").wait_for()
        page.reload()
        page.get_by_text("Synthetic response",exact=False).wait_for()
        page.locator(".ci-ref summary").click()
        page.get_by_text("Synthetic source only",exact=True).wait_for()
        page.set_viewport_size(dict(width=1280,height=900))
        capture(page,"clinical-intelligence-study-1280.png")
        page.locator(".ci-history select").select_option("")
        page.wait_for_url("**/intelligence/general")
        page.locator(".study-context").wait_for(state="detached")
        assert urlsplit(page.url).path=="/intelligence/general",page.url
        assert page.locator(".study-context").count()==0
        page.get_by_text("Explore medical references").wait_for()
        assert page.get_by_text("Synthetic response",exact=False).count()==0
        page.go_back()
        page.wait_for_url("**/studies/"+STUDY+"/intelligence**")
        assert urlsplit(page.url).path=="/studies/"+STUDY+"/intelligence",page.url
        page.get_by_text("Synthetic response",exact=False).wait_for()
        page.go_forward()
        page.wait_for_url("**/intelligence/general")
        page.locator(".study-context").wait_for(state="detached")
        assert urlsplit(page.url).path=="/intelligence/general",page.url
        assert page.locator(".study-context").count()==0
        page.locator(".ci-recent").first.click()
        page.get_by_text("Synthetic response",exact=False).wait_for()
        page.locator("nav[aria-label='Workspace navigation']").get_by_text("Studies",exact=True).click()
        assert page.evaluate("sessionStorage.getItem('ns-session')")=="synthetic-browser-only"
        assert urlsplit(page.url).path=="/studies",page.url
        page.get_by_role("heading",name="Studies").wait_for()
        page.locator(".study-worklist-table tbody tr").first.wait_for()
        page.go_back()
        page.wait_for_url("**/studies/"+STUDY+"/intelligence**")
        assert urlsplit(page.url).path=="/studies/"+STUDY+"/intelligence",page.url
        page.get_by_text("Synthetic response",exact=False).wait_for()
        page.go_forward()
        page.wait_for_url("**/studies")
        assert urlsplit(page.url).path=="/studies",page.url
        page.set_viewport_size(dict(width=1280,height=900))
        page.wait_for_timeout(250)
        capture(page,"study-worklist-1280.png")
        search=page.get_by_role("searchbox",name="Search studies and records")
        search.fill("not-a-real-record")
        page.get_by_role("heading",name="No matching records").wait_for()
        search.fill("STUDY-42")
        page.get_by_text("synthetic-report.pdf",exact=True).wait_for()
        state["records_fail"]=True
        page.get_by_role("button",name="Open study").first.click()
        page.wait_for_url("**/studies/"+STUDY)
        page.get_by_text("Records could not be loaded",exact=True).wait_for()
        page.locator(".study-worklist").get_by_role("button",name="Retry").click()
        page.get_by_text("synthetic-report.pdf",exact=True).wait_for()
        page.get_by_role("button",name="Clear study filter").click()
        page.wait_for_url("**/studies")
        page.get_by_text("synthetic-report.pdf",exact=True).wait_for()
        page.set_viewport_size(dict(width=390,height=850))
        page.wait_for_timeout(250)
        capture(page,"study-worklist-390.png")
        for width in (1440,1280,1024,768,390,320):
            assert_no_overflow(page,width)
        page.set_viewport_size(dict(width=1440,height=900))
        page.locator("nav[aria-label='Workspace navigation']").get_by_text("Clinical Intelligence",exact=True).click()
        for width in (1440,1280,1024,768,390,320):
            assert_no_overflow(page,width)
            if width==390:
                capture(page,"clinical-intelligence-general-390.png")
        menu_button=page.locator(".workspace-menu-toggle")
        page.set_viewport_size(dict(width=390,height=850))
        page.wait_for_timeout(250)
        menu_button.click()
        assert menu_button.get_attribute("aria-expanded")=="true"
        capture(page,"navigation-drawer-390.png")
        sidebar_links=page.locator("#workspace-sidebar a[href], #workspace-sidebar button:not([disabled])")
        first_focusable=sidebar_links.first
        last_focusable=sidebar_links.last
        assert page.evaluate("document.querySelector('#workspace-sidebar').contains(document.activeElement)")
        page.keyboard.press("Shift+Tab")
        assert page.evaluate("(el)=>document.activeElement===el",last_focusable.element_handle())
        page.keyboard.press("Tab")
        assert page.evaluate("(el)=>document.activeElement===el",first_focusable.element_handle())
        page.keyboard.press("Escape")
        assert menu_button.get_attribute("aria-expanded")=="false"
        assert page.evaluate("(el)=>document.activeElement===el",menu_button.element_handle())
        page.set_viewport_size(dict(width=1400,height=900))
        page.locator("nav[aria-label='Workspace navigation']").get_by_text("Studies",exact=True).click()
        report_row=page.locator(".study-worklist-table tbody tr").filter(has_text="synthetic-report.pdf")
        report_row.get_by_role("button",name="Inspect").click()
        page.get_by_role("heading",name="Clinical report review").wait_for()
        assert page.locator(".report-review-workflow-links").get_by_role(
            "link",name="Clinical Intelligence"
        ).get_attribute("href")=="/studies/"+STUDY+"/intelligence"
        page.get_by_role("button",name="Back to studies").click()
        page.locator("nav[aria-label='Workspace navigation']").get_by_text("Studies",exact=True).click()
        page.wait_for_url("**/studies")
        mri_row=page.locator(".study-worklist-table tbody tr").filter(has_text="synthetic-mri.png")
        state["hold_images"]=True
        mri_row.get_by_role("button",name="Inspect").click()
        page.get_by_role("heading",name="MRI review workspace").wait_for()
        page.wait_for_timeout(200)
        assert len(pending_image_routes)==2,("expected two separately requested images",len(pending_image_routes))
        assert page.locator(".mri-asset-message").count()==2
        workflow_links=page.locator(".mri-workflow-links")
        assert workflow_links.get_by_role("link",name="Study overview").get_attribute("href")=="/studies/"+STUDY
        assert workflow_links.get_by_role("link",name="Study reports").get_attribute("href")=="/studies/"+STUDY+"/reports"
        assert workflow_links.get_by_role("link",name="Clinical Intelligence").get_attribute("href")=="/studies/"+STUDY+"/intelligence"
        assert workflow_links.get_by_role("link",name="NeuroSync review").get_attribute("href")=="/reviews/neurosync"
        assert workflow_links.get_by_role("link",name="Human review").get_attribute("href")=="/reviews/human"
        page.set_viewport_size(dict(width=1440,height=900))
        capture(page,"mri-review-loading-1440.png")
        state["hold_images"]=False
        for image_route in pending_image_routes:
            part=urlsplit(image_route.request.url).path.split("/")[-1]
            image_route.fulfill(body=image_fixtures[part],content_type="image/jpeg")
        pending_image_routes.clear()
        page.wait_for_function("Array.from(document.querySelectorAll('.mri-asset img')).length===2 && Array.from(document.querySelectorAll('.mri-asset img')).every(img=>img.complete && img.naturalWidth>0)")
        assert page.locator(".mri-probability-list li").count()==4
        page.get_by_text("Meningioma",exact=True).wait_for()
        page.get_by_text("Model checkpoint SHA-256",exact=True).wait_for()
        page.get_by_text("uncalibrated",exact=False).first.wait_for()
        page.get_by_text("Research and educational use only",exact=True).wait_for()
        report_download=page.get_by_role("link",name="Download report")
        assert report_download.get_attribute("download").endswith(".txt")
        page.get_by_role("button",name="Copy",exact=True).wait_for()
        page.get_by_role("button",name="New Analysis",exact=True).click()
        page.wait_for_url("**/intake/mri")
        page.get_by_role("heading",name="Import MRI images").wait_for()
        page.go_back()
        page.wait_for_url("**/studies")
        page.get_by_role("heading",name="MRI review workspace").wait_for()
        page.wait_for_function("Array.from(document.querySelectorAll('.mri-asset img')).length===2 && Array.from(document.querySelectorAll('.mri-asset img')).every(img=>img.complete && img.naturalWidth>0)")
        assert page.get_by_role("button",name="Download original file").count()==0
        page.set_viewport_size(dict(width=1440,height=900))
        capture(page,"mri-review-compare-1440.png")
        page.get_by_role("button",name="Zoom in").click()
        page.get_by_text("125%",exact=True).wait_for()
        page.get_by_role("button",name="Reset view").click()
        page.get_by_text("100%",exact=True).wait_for()
        preview_mode=page.get_by_role("button",name="MRI preview",exact=True)
        preview_mode.focus()
        page.keyboard.press("Enter")
        assert preview_mode.get_attribute("aria-pressed")=="true"
        assert page.locator(".mri-asset img").count()==1
        capture(page,"mri-review-preview-1440.png")
        overlay_mode=page.get_by_role("button",name="Grad-CAM overlay",exact=True)
        overlay_mode.focus()
        page.keyboard.press("Enter")
        assert overlay_mode.get_attribute("aria-pressed")=="true"
        assert page.locator(".mri-asset img").count()==1
        capture(page,"mri-review-gradcam-1440.png")
        page.get_by_role("button",name="Compare",exact=True).click()
        for width in (1440,1280,1024,768,390,320):
            assert_no_overflow(page,width)
            if width==390:
                capture(page,"mri-review-compare-390.png")
        page.set_viewport_size(dict(width=1440,height=900))
        state["fail_overlay"]=True
        page.get_by_role("button",name="Back to studies").click()
        mri_row=page.locator(".study-worklist-table tbody tr").filter(has_text="synthetic-mri.png")
        mri_row.get_by_role("button",name="Inspect").click()
        page.get_by_text("Grad-CAM overlay unavailable",exact=True).wait_for()
        assert page.locator(".mri-asset img").count()==1
        capture(page,"mri-review-error-1440.png")
        page.get_by_role("button",name="Retry Grad-CAM").click()
        page.wait_for_function("Array.from(document.querySelectorAll('.mri-asset img')).length===2 && Array.from(document.querySelectorAll('.mri-asset img')).every(img=>img.complete && img.naturalWidth>0)")
        page.get_by_role("button",name="Back to studies").click()
        pending_row=page.locator(".study-worklist-table tbody tr").filter(has_text="pending-mri.png")
        pending_row.get_by_role("button",name="Inspect").click()
        page.get_by_text("No model prediction is available in this record response.",exact=False).wait_for()
        page.locator(".mri-context").get_by_text("running",exact=True).wait_for()
        capture(page,"mri-review-no-result-1440.png")
        for width in (1440,1280,1024,768,390,320):
            assert_no_overflow(page,width)
            if width==390:
                capture(page,"mri-review-no-result-390.png")
                button_bounds=page.evaluate("""() => Array.from(
                  document.querySelectorAll('.mri-asset-error .mri-control')
                ).map(button => {
                  const container=button.closest('.mri-asset-viewport')
                  const viewport=container.getBoundingClientRect()
                  const rect=button.getBoundingClientRect()
                  const message=button.closest('.mri-asset-message').getBoundingClientRect()
                  return {top:rect.top,bottom:rect.bottom,height:rect.height,viewportTop:viewport.top,viewportBottom:viewport.bottom,messageHeight:message.height,scrollHeight:container.scrollHeight,clientHeight:container.clientHeight}
                })""")
                assert all(item["bottom"]<=item["viewportBottom"]+1 for item in button_bounds),button_bounds
        page.set_viewport_size(dict(width=1440,height=900))
        page.get_by_role("button",name="Back to studies").click()
        report_row=page.locator(".study-worklist-table tbody tr").filter(has_text="synthetic-report.pdf")
        state["hold_report_text"]=True
        report_row.get_by_role("button",name="Inspect").click()
        page.get_by_role("heading",name="Clinical report review").wait_for()
        page.get_by_text("Loading extracted report text…",exact=True).wait_for()
        assert len(pending_report_text_routes)==1
        capture(page,"report-review-loading-1440.png")
        state["hold_report_text"]=False
        pending_report_text_routes[0].fulfill(body=report_text,content_type="text/plain")
        pending_report_text_routes.clear()
        page.wait_for_function(
            "() => document.querySelector('.report-review-text')?.innerText.includes('Clinical indication: Headache 🧠 follow-up.')"
        )
        page.get_by_text("This readable text view is the platform extraction.",exact=False).wait_for()
        assert page.get_by_role("button",name="Download original report").count()==0
        assert page.get_by_text("Original-file downloads are available to administrators.",exact=False).count()==1
        assert page.get_by_text("No generated report summary is returned by the current report API.",exact=False).count()==1
        assert page.get_by_text("Unverified local-model proposal",exact=True).count()==1
        assert page.get_by_text("Polarity: negative",exact=True).count()==3
        assert page.get_by_text("Uncertain wording",exact=True).count()==1
        assert page.get_by_text("Measurement text: 12 x 8 mm",exact=True).count()==1
        provenance_rows=page.locator(".report-review-evidence-list .report-review-provenance")
        assert provenance_rows.count()==6
        assert report_id in provenance_rows.first.inner_text()
        assert page.get_by_text("Conflicting structured values reported",exact=True).count()==1
        assert page.get_by_text("Classification",exact=False).count()>=3
        mismatched_card=page.locator(".report-review-evidence-list li").filter(
            has_text="dddddddd-1111-2222-3333-444444444444"
        )
        assert mismatched_card.get_by_text("The source reference belongs to a different report",exact=False).count()==1
        assert mismatched_card.get_by_role("button",name="View excerpt in extracted text").count()==0
        report_links=page.locator(".report-review-workflow-links")
        assert report_links.get_by_role("link",name="Study overview").get_attribute("href")=="/studies/"+STUDY
        assert report_links.get_by_role("link",name="MRI review").get_attribute("href")=="/studies/"+STUDY+"/imaging"
        assert report_links.get_by_role("link",name="Clinical Intelligence").get_attribute("href")=="/studies/"+STUDY+"/intelligence"
        assert report_links.get_by_role("link",name="NeuroSync").get_attribute("href")=="/reviews/neurosync"
        assert report_links.get_by_role("link",name="Human review").get_attribute("href")=="/reviews/human"
        page.get_by_role("button",name="Next extracted page").focus()
        page.keyboard.press("Enter")
        page.get_by_text("Page 2 of 2",exact=True).wait_for()
        assert page.locator(".report-review-text").inner_text().startswith("Classification:")
        impression_span=page.locator(".report-review-evidence-list li").filter(has_text="Possible meningioma")
        impression_span.get_by_role("button",name="View excerpt in extracted text").click()
        assert page.locator(".report-review-text mark").inner_text()=="Possible meningioma measuring 12 x 8 mm."
        proposal_button=page.get_by_role("button",name="View quoted text in extracted report")
        proposal_button.click()
        page.get_by_text("Page 2 of 2",exact=True).wait_for()
        page.locator(".report-review-evidence-list").evaluate("(element)=>{element.scrollTop=0}")
        capture(page,"report-review-source-evidence-1440.png")
        capture(page,"report-review-provenance-1440.png")
        for width in (1440,1280,1024,768,390,320):
            assert_no_overflow(page,width)
            if width==390:
                capture(page,"report-review-mobile-390.png")
        page.set_viewport_size(dict(width=1440,height=900))
        page.get_by_role("button",name="Back to studies").click()
        state["fail_report_text"]=True
        report_row=page.locator(".study-worklist-table tbody tr").filter(has_text="synthetic-report.pdf")
        report_row.get_by_role("button",name="Inspect").click()
        page.get_by_text("Extracted report text could not be loaded.",exact=True).wait_for()
        capture(page,"report-review-error-1440.png")
        page.get_by_role("button",name="Retry").click()
        page.wait_for_function(
            "() => document.querySelector('.report-review-text')?.innerText.includes('Clinical indication: Headache 🧠 follow-up.')"
        )
        page.get_by_role("button",name="Back to studies").click()
        requests_before_empty=state["report_text_requests"]
        pending_report=page.locator(".study-worklist-table tbody tr").filter(has_text="pending-report.pdf")
        pending_report.get_by_role("button",name="Inspect").click()
        page.get_by_text("Report text is not available for this record.",exact=False).wait_for()
        assert state["report_text_requests"]==requests_before_empty
        capture(page,"report-review-empty-1440.png")
        for width in (1440,1280,1024,768,390,320):
            assert_no_overflow(page,width)
        assert not errors,errors
        browser.close()
    print("Offline dashboard, worklist, MRI/report review, and Clinical Intelligence browser workflows passed")


if __name__=="__main__":
    run()
