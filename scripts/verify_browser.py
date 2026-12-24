"""Run only against the isolated compose verification stack."""
from pathlib import Path
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8080"
image = next(Path("data/prepared/test").glob("*/*.jpg"))

with sync_playwright() as pw:
    browser = pw.chromium.launch()
    page = browser.new_page()
    page.set_default_timeout(60000)
    api = page.request
    health = api.get(BASE + "/api/health").json()
    if not health.get("test_mode"):
        raise SystemExit("Refusing to create test records outside the verification stack.")
    assert health["model_available"]
    assert not api.get(BASE + "/api/analyses").json(), "Requires fresh verification database"
    for path in ("/artifacts/model.pt", "/artifacts/neuroscan.db", "/artifacts/training_history.json"):
        assert api.get(BASE + path).status == 404
    page.goto(BASE)
    page.get_by_role("button", name="Start New Analysis").click()
    upload = page.locator("input[type=file]")
    upload.set_input_files({"name": "invalid.txt", "mimeType": "text/plain", "buffer": b"test"})
    page.get_by_role("alert").wait_for()
    upload.set_input_files(image)
    page.get_by_text("Remove", exact=True).click()
    assert page.get_by_text("Start Analysis", exact=True).is_disabled()
    upload.set_input_files(image)
    page.get_by_text("Start Analysis", exact=True).click()
    page.wait_for_function("document.querySelectorAll('figure img').length === 2 && [...document.querySelectorAll('figure img')].every(i => i.naturalWidth > 0)")
    page.get_by_role("button", name="Grad-CAM", exact=True).click()
    assert page.locator("figure").count() == 1
    page.get_by_title("Zoom in").click()
    assert page.locator("figure img").evaluate("el => el.style.width") == "125%"
    page.get_by_title("Reset zoom").click()
    page.get_by_role("button", name="Compare").click()
    with page.expect_download() as download:
        page.get_by_text("Download report", exact=True).click()
    assert "MRI AI Review Summary" in download.value.path().read_text(encoding="utf8")
    page.get_by_text("Flag for concern", exact=True).click()
    page.get_by_text("Review decision saved.", exact=True).wait_for()
    page.get_by_text("Analysis History", exact=True).first.click()
    page.get_by_label("Search records").fill("missing-case")
    page.get_by_text("No scans match these filters.").wait_for()
    page.get_by_label("Search records").fill(image.name)
    page.locator("tbody .link").click()
    page.wait_for_selector("figure")
    page.locator("nav").get_by_text("Evaluation Metrics", exact=True).click()
    page.get_by_text("89.14%", exact=True).first.wait_for()
    page.get_by_text("Binary abnormality accuracy", exact=False).filter(has_text="97.59%").wait_for()
    page.get_by_text("Run summary judge", exact=True).click()
    button = page.get_by_text("Save human scores")
    button.wait_for()
    assert button.is_disabled()
    for field in page.locator(".score-inputs input").all():
        assert field.input_value() == ""
        field.fill("2")
    page.locator(".comments-field textarea").fill("Automated smoke test")
    button.click()
    comparison = page.locator(".comparison-row")
    comparison.wait_for()
    assert "Fallback" in comparison.inner_text() and "test" in comparison.inner_text()
    report = api.get(BASE + "/api/evaluation/report").json()
    assert report["human_validation_records"][0]["origin"] == "test"
    assert report["human_validation_records"][0]["comments"] == "Automated smoke test"
    assert report["summary_evaluations"][0]["judge_type"] == "deterministic_fallback"
    assert api.get(BASE + "/api/evaluation/reviewer-report").json()["reviewer_submissions"] == 0
    assert api.get(BASE + "/api/evaluation/classification").json()["test_sample_count"] == 829
    assert api.get(BASE + "/api/evaluation/predictions.csv").ok
    browser.close()
    print("NeuroScan browser workflow passed")
