"""Pipe an ephemeral, isolated synthetic organization session from the benchmark client."""
from pathlib import Path
import sys

from playwright.sync_api import sync_playwright

token=sys.stdin.readline().strip()
assert len(token)>32
base="http://127.0.0.1:8090"
with sync_playwright() as pw:
    browser=pw.chromium.launch()
    page=browser.new_page()
    page.set_default_timeout(30000)
    errors=[]
    page.on("pageerror",lambda err:errors.append(str(err)))
    page.goto(base)
    page.locator("input[name=login]").wait_for()
    page.evaluate("(value)=>sessionStorage.setItem('ns-session',value)",token)
    page.reload()
    page.locator("h1").get_by_text("Clinical Dashboard").wait_for()
    assert "synthetic-" in page.locator(".crumb").inner_text()
    def nav(name):
        page.locator("nav").get_by_text(name,exact=True).click()
    def upload():
        page.get_by_text("Submit for processing",exact=True).click()
    nav("Bulk Reports")
    page.locator("input[type=file]").set_input_files({"name":"report.csv","mimeType":"text/csv",
        "buffer":b"patient_id,study_id,modality,study_date,classification\nSYN-BROWSER,SYN-STUDY,MR,2025-01-02,No Tumor"})
    upload()
    page.get_by_text("1 completed",exact=False).first.wait_for()
    nav("Single MRI")
    image=next(Path("data/prepared/test/glioma").glob("*.jpg"))
    page.locator("input[type=file]").first.set_input_files(image)
    page.locator("input[type=file]").last.set_input_files({"name":"manifest.csv","mimeType":"text/csv",
        "buffer":("file,patient_id,study_id,modality,study_date\n"+image.name+",SYN-BROWSER,SYN-STUDY,MR,2025-01-01").encode()})
    upload()
    page.locator(".record-line").get_by_text("Inspect").first.click(timeout=120000)
    page.wait_for_function("document.querySelectorAll('figure img').length===2 && [...document.querySelectorAll('figure img')].every(i=>i.naturalWidth>0)")
    nav("NeuroSync")
    page.locator("details").filter(has_text="Study dates differ").first.locator("summary").click()
    page.locator("textarea:visible").fill("Synthetic record discrepancy")
    page.get_by_text("Save review").filter(visible=True).first.click()
    page.get_by_text("Review saved").first.wait_for()
    nav("Reports & Exports")
    page.get_by_text("Generate export").click()
    page.locator("details summary").first.click()
    with page.expect_download() as pending:
        page.get_by_text("Download JSON").click()
    import json
    result=json.loads(pending.value.path().read_bytes())
    assert len(result["records"])==2 and result["reviews"]
    for title in ["Clinical Dashboard","Single MRI","Bulk MRI","Bulk Reports","Processing Center",
                  "Patient Explorer","NeuroSync","Human Review","Dataset Intelligence","Model Performance","Reports & Exports"]:
        nav(title)
        page.set_viewport_size({"width":390,"height":844})
        page.wait_for_timeout(350)
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"),title
        page.set_viewport_size({"width":1440,"height":900})
    assert not errors,errors
    page.get_by_text("Sign out",exact=True).click()
    page.locator("input[name=login]").wait_for()
    browser.close()
    print("Browser passed: isolated report and real MRI import, comparison, review, export, navigation and mobile widths.")
