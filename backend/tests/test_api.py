import io
import json
import zipfile

import cv2
import numpy as np
import pytest
from conftest import SAMPLES


def _upload(client, auth, category, path, modality=None, **extra):
    data = {"category": category, **({"modality": modality} if modality else {}), **extra}
    with open(path, "rb") as fh:
        return client.post("/api/analyses", headers=auth, data=data, files=[("files", (path.name, fh.read()))])


def test_auth_required(client):
    assert client.get("/api/analyses").status_code == 401
    assert client.post("/api/analyses", data={"category": "lft"}).status_code == 401


def test_register_login_me(client):
    body = {"name": "A", "email": "login@example.com", "password": "password123"}
    assert client.post("/api/auth/register", json=body).status_code == 201
    assert client.post("/api/auth/register", json=body).status_code == 409
    bad = client.post("/api/auth/login", json={"email": body["email"], "password": "wrong-pass"})
    assert bad.status_code == 401
    tok = client.post("/api/auth/login", json={"email": body["email"], "password": body["password"]}).json()
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok['access_token']}"})
    assert me.json()["email"] == body["email"]


def test_lft_end_to_end(client, auth):
    r = _upload(client, auth, "lft", SAMPLES / "lft_report.pdf", age="45", sex="male")
    assert r.status_code == 201, r.text
    a = r.json()
    flags = {x["key"]: x["flag"] for x in a["lab"]["results"]}
    assert flags["alt"] == "HIGH" and flags["albumin"] == "WITHIN" and flags["ggt"] == "MISSING"
    assert a["explanation"]["source"] == "fallback"
    assert a["rf_prediction"]["available"] is True
    assert 0 <= a["rf_prediction"]["probability"] <= 1
    assert "not" in a["disclaimer"].lower()

    # history, detail, evidence, pdf, trends — and user scoping
    assert any(h["id"] == a["id"] for h in client.get("/api/analyses", headers=auth).json())
    assert client.get(f"/api/analyses/{a['id']}", headers=auth).status_code == 200
    ev = client.get(f"/api/analyses/{a['id']}/evidence/1", headers=auth)
    assert ev.status_code == 200 and ev.content[:4] == b"\x89PNG"
    pdf = client.get(f"/api/analyses/{a['id']}/export.pdf", headers=auth)
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
    assert _upload(client, auth, "lft", SAMPLES / "lft_report_followup.pdf").status_code == 201
    trend = client.get("/api/trends/alt", headers=auth).json()
    assert len(trend["points"]) == 2 and trend["direction"] == "decreasing"

    other = client.post("/api/auth/register", json={"name": "B", "email": "other@example.com",
                                                    "password": "password123"}).json()
    other_auth = {"Authorization": f"Bearer {other['access_token']}"}
    assert client.get(f"/api/analyses/{a['id']}", headers=other_auth).status_code == 404


def test_blood_test_end_to_end(client, auth):
    r = _upload(client, auth, "blood_test", SAMPLES / "blood_test_report.pdf")
    assert r.status_code == 201, r.text
    flags = {x["key"]: x["flag"] for x in r.json()["lab"]["results"]}
    assert flags["haemoglobin"] == "LOW" and flags["platelets"] == "LOW" and flags["wbc"] == "WITHIN"
    assert r.json()["rf_prediction"] is None  # RF only runs for LFT


def test_selection_first_and_type_mismatch(client, auth):
    # imaging without modality
    r = _upload(client, auth, "imaging", SAMPLES / "ultrasound_sample.png")
    assert r.status_code == 422 and r.json()["detail"]["code"] == "modality_required"
    # DICOM into a lab category
    r = _upload(client, auth, "lft", SAMPLES / "wrong_type_example.dcm")
    assert r.status_code == 422 and r.json()["detail"]["code"] == "type_mismatch"
    # PDF into ultrasound
    r = _upload(client, auth, "imaging", SAMPLES / "lft_report.pdf", modality="ultrasound")
    assert r.status_code == 422 and r.json()["detail"]["code"] == "type_mismatch"
    # renamed file: PNG bytes with .pdf name
    png = (SAMPLES / "ultrasound_sample.png").read_bytes()
    r = client.post("/api/analyses", headers=auth, data={"category": "lft"},
                    files=[("files", ("fake.pdf", png))])
    assert r.status_code == 422 and r.json()["detail"]["code"] == "content_mismatch"
    # wrong lab category hint
    r = _upload(client, auth, "blood_test", SAMPLES / "lft_report.pdf")
    assert r.status_code == 422 and "LFT" in r.json()["detail"]["message"]


def test_imaging_modalities(client, auth):
    us = _upload(client, auth, "imaging", SAMPLES / "ultrasound_sample.png", modality="ultrasound").json()
    assert us["imaging"]["predicted_class"] in ("normal", "fatty_liver")
    assert 0.5 <= us["imaging"]["confidence"] <= 1
    assert us["lab"] is None

    ct = _upload(client, auth, "imaging", SAMPLES / "ct_series.zip", modality="ct").json()
    assert ct["imaging"]["experimental"] is True
    assert ct["imaging"]["input_summary"]["slices_total"] == 12
    assert any("HU window" in s for s in ct["imaging"]["preprocessing"])

    mri = _upload(client, auth, "imaging", SAMPLES / "mri_series.zip", modality="mri", mri_sequence="T2").json()
    assert mri["imaging"]["input_summary"]["sequence"] == "T2"
    assert mri["imaging"]["input_summary"]["series_found"] == 2

    # FR12: every imaging pipeline produces a visual highlight, served as PNG and embedded in the PDF
    for a, n in ((us, 3), (ct, 4), (mri, 5)):
        assert a["imaging"]["pipeline"].startswith(f"Pipeline {n}")
        hl = a["imaging"]["highlight"]
        assert hl and hl["target_class"] == a["imaging"]["class_labels"][1]
        png = client.get(f"/api/analyses/{a['id']}/highlight.png", headers=auth)
        assert png.status_code == 200 and png.content[:4] == b"\x89PNG"
    pdf = client.get(f"/api/analyses/{ct['id']}/export.pdf", headers=auth)
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"


def test_highlight_only_for_imaging(client, auth):
    lab = _upload(client, auth, "blood_test", SAMPLES / "blood_test_report.pdf").json()
    assert client.get(f"/api/analyses/{lab['id']}/highlight.png", headers=auth).status_code == 404


def test_dicom_modality_mismatch_is_rejected(client, auth):
    # FR4: an MRI series uploaded under "CT Scan" (and vice versa) is rejected, never re-routed
    r = _upload(client, auth, "imaging", SAMPLES / "mri_series.zip", modality="ct")
    assert r.status_code == 422 and r.json()["detail"]["code"] == "modality_mismatch"
    assert "MRI Scan" in r.json()["detail"]["message"]
    r = _upload(client, auth, "imaging", SAMPLES / "ct_series.zip", modality="mri")
    assert r.status_code == 422 and r.json()["detail"]["code"] == "modality_mismatch"


def test_five_analysis_options(client):
    opts = client.get("/api/meta/categories").json()["options"]
    assert [o["id"] for o in opts] == ["blood_test", "lft", "ultrasound", "ct", "mri"]
    assert [o["pipeline"] for o in opts] == [f"Pipeline {n}" for n in range(1, 6)]
    assert {(o["category"], o["modality"]) for o in opts} == {
        ("blood_test", None), ("lft", None), ("imaging", "ultrasound"), ("imaging", "ct"), ("imaging", "mri")}


def test_login_is_locked_after_five_wrong_passwords(client):
    body = {"name": "L", "email": "lock@example.com", "password": "password123"}
    client.post("/api/auth/register", json=body)
    login = {"email": body["email"], "password": "wrong-pass"}
    assert [client.post("/api/auth/login", json=login).status_code for _ in range(6)] == [401] * 5 + [429]
    assert client.post("/api/auth/login", json={**login, "password": body["password"]}).status_code == 429


def test_pictures_that_are_not_scans_are_rejected(client, auth):
    for modality in ("ultrasound", "ct", "mri"):
        r = _upload(client, auth, "imaging", SAMPLES / "lft_report_scan.png", modality=modality)
        assert r.status_code == 422 and r.json()["detail"]["code"] == "not_a_scan"


def test_ultrasound_model_rejects_unfamiliar_images(client, auth):
    from app.schemas.models import Modality
    from app.services.imaging.models import get_model

    if get_model(Modality.ULTRASOUND).status != "trained":
        pytest.skip("needs PyTorch and the trained ultrasound model")
    noise = cv2.imencode(".png", np.random.default_rng(0).integers(0, 180, (300, 300), np.uint8))[1].tobytes()
    r = client.post("/api/analyses", headers=auth, data={"category": "imaging", "modality": "ultrasound"},
                    files=[("files", ("noise.png", noise))])
    assert r.status_code == 422 and r.json()["detail"]["code"] == "not_this_scan_type"
    # the synthetic sample is ultrasound-like, but not like the real training scans
    img = _upload(client, auth, "imaging", SAMPLES / "ultrasound_sample.png", modality="ultrasound").json()["imaging"]
    assert img["unfamiliar"] and img["low_confidence"] and img["experimental"]


def test_zip_bomb_is_not_unpacked(client, auth):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("slice.dcm", bytes(64 * 1024 * 1024))
    r = client.post("/api/analyses", headers=auth, data={"category": "imaging", "modality": "ct"},
                    files=[("files", ("bomb.zip", buf.getvalue()))])
    assert r.status_code == 422 and r.json()["detail"]["code"] == "bad_dicom"


def test_gemini_reply_is_checked(client, auth, monkeypatch):
    """The Gemini path with a stand-in for the API call: good, unsafe, incomplete and failed replies."""
    from app.core.config import get_settings
    from app.services.explanation import service

    def explain(edit=lambda reply: reply):
        def fake(prompt: str) -> str:
            facts = json.loads(prompt.split("\n", 1)[1])["lab_results"]
            words = {"HIGH": "is above the range", "LOW": "is below the range", "WITHIN": "is within the range",
                     "MISSING": "was not found"}
            return json.dumps(edit({"summary": "Some values are outside their range. Please talk to a doctor.",
                                    "items": [{"key": f["key"], "text": f"Your {f['name']} {words[f['flag']]}."}
                                              for f in facts], "imaging_note": None, "ml_note": None}))
        monkeypatch.setattr(service, "_call_gemini", fake)
        return _upload(client, auth, "lft", SAMPLES / "lft_report.pdf").json()["explanation"]

    monkeypatch.setattr(get_settings(), "gemini_api_key", "test-key")
    good = explain()
    assert good["source"] == "gemini" and not good["safety_filtered"]

    unsafe = explain(lambda r: {**r, "items": [{**i, "text": "This is normal."} for i in r["items"]]})
    assert unsafe["source"] == "fallback" and unsafe["safety_filtered"]
    assert explain(lambda r: {**r, "items": r["items"][:-1]})["source"] == "fallback"
    assert explain(lambda r: ["not", "an", "object"])["source"] == "fallback"

    def broken(_prompt):
        raise TimeoutError
    monkeypatch.setattr(service, "_call_gemini", broken)
    failed = _upload(client, auth, "lft", SAMPLES / "lft_report.pdf")
    assert failed.status_code == 201 and failed.json()["explanation"]["source"] == "fallback"


def test_template_texts_pass_the_safety_filter(client, auth):
    from app.services.explanation.safety import contradicts_flag, find_violations

    for category, name in (("lft", "lft_report.pdf"), ("blood_test", "blood_test_report.pdf")):
        exp = _upload(client, auth, category, SAMPLES / name).json()["explanation"]
        assert not find_violations(exp["summary"])
        for item in exp["items"]:
            assert not find_violations(item["text"]) and not contradicts_flag(item["text"], item["flag"]), item
