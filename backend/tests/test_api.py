import io
import json
import uuid
import zipfile

import cv2
import numpy as np
import pytest
from conftest import SAMPLES

from app.core.config import get_settings
from app.core.deps import get_repo
from app.db.repository import get_repository


def _email():
    return f"{uuid.uuid4().hex[:10]}@example.com"


def _upload(client, auth, category, path, modality=None, **extra):
    data = {"category": category, **({"modality": modality} if modality else {}), **extra}
    with open(path, "rb") as fh:
        return client.post("/api/analyses", headers=auth, data=data, files=[("files", (path.name, fh.read()))])


def test_auth_required(client):
    assert client.get("/api/analyses").status_code == 401
    assert client.post("/api/analyses", data={"category": "lft"}).status_code == 401


def test_register_login_me(client):
    body = {"name": "A", "email": _email(), "password": "password123"}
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
    page = cv2.imdecode(np.frombuffer(ev.content, np.uint8), cv2.IMREAD_COLOR)
    assert ev.status_code == 200 and page.shape[1] == int(ev.headers["X-Page-Width"])
    pdf = client.get(f"/api/analyses/{a['id']}/export.pdf", headers=auth)
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
    assert _upload(client, auth, "lft", SAMPLES / "lft_report_followup.pdf").status_code == 201
    trend = client.get("/api/trends/alt", headers=auth).json()
    assert len(trend["points"]) == 2 and trend["direction"] == "decreasing"

    other = client.post("/api/auth/register", json={"name": "B", "email": _email(),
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
    # a PNG named .jpg is still the same picture
    r = client.post("/api/analyses", headers=auth, data={"category": "imaging", "modality": "ultrasound"},
                    files=[("files", ("scan.jpg", png))])
    assert r.status_code == 201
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


def _upload_in_parts(client, auth, files, data, drop_last=False):
    stream, upload_id = b"".join(content for _, content in files), uuid.uuid4().hex
    part_bytes = len(stream) // 3 + 1
    parts = [stream[i:i + part_bytes] for i in range(0, len(stream), part_bytes)]
    for n, part in enumerate(parts[:-1] if drop_last else parts):
        r = client.put(f"/api/uploads/{upload_id}/{n}", content=part,
                       headers={**auth, "Content-Type": "application/octet-stream"})
        assert r.status_code == 204, r.text
    sent = json.dumps([{"name": name, "size": len(content)} for name, content in files])
    return client.post("/api/analyses", headers=auth, data={**data, "upload_id": upload_id, "sent_files": sent})


def test_large_uploads_arrive_in_parts(client, auth):
    """Vercel takes at most 4.5 MB per request, so large scans come in parts and must give the same answer."""
    ct = {"category": "imaging", "modality": "ct"}
    name, content = "ct_series.zip", (SAMPLES / "ct_series.zip").read_bytes()
    whole = _upload(client, auth, "imaging", SAMPLES / name, modality="ct").json()["imaging"]
    r = _upload_in_parts(client, auth, [(name, content)], ct)
    assert r.status_code == 201, r.text
    assert r.json()["imaging"] == whole
    with zipfile.ZipFile(io.BytesIO(content)) as z:   # the same series as separate .dcm files
        slices = [(n.rsplit("/", 1)[-1], z.read(n)) for n in z.namelist() if n.endswith(".dcm")]
    r = _upload_in_parts(client, auth, slices, ct)
    assert r.status_code == 201 and r.json()["imaging"]["probabilities"] == whole["probabilities"]
    assert r.json()["file"]["original_names"] == [n for n, _ in slices]
    # a part that never arrived
    r = _upload_in_parts(client, auth, [(name, content)], ct, drop_last=True)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "incomplete_upload"
    too_big = client.put(f"/api/uploads/{'a' * 32}/0", content=bytes(4 * 1024 * 1024 + 1),
                         headers={**auth, "Content-Type": "application/octet-stream"})
    assert too_big.status_code == 413
    assert client.put(f"/api/uploads/{'a' * 32}/0", content=b"x").status_code == 401


def test_deleting_an_analysis_deletes_its_files(client, auth):
    a = _upload(client, auth, "lft", SAMPLES / "lft_report.pdf").json()
    repo = client.app.dependency_overrides.get(get_repo, get_repository)()
    path = f"uploads/{a['user_id']}/{a['id']}/{a['file']['stored_names'][0]}"
    assert repo.read_file(path) == (SAMPLES / "lft_report.pdf").read_bytes()
    assert client.delete(f"/api/analyses/{a['id']}", headers=auth).status_code == 204
    assert repo.read_file(path) is None and client.get(f"/api/analyses/{a['id']}", headers=auth).status_code == 404


def test_photographed_report_is_read(client, auth):
    """The scanned sample, and the same page photographed slightly tilted, give the values of the PDF."""
    def values(name, content):
        r = client.post("/api/analyses", headers=auth, data={"category": "lft"}, files=[("files", (name, content))])
        assert r.status_code == 201, r.text
        return {x["key"]: (x["raw_value"], x["flag"]) for x in r.json()["lab"]["results"]}

    scan = (SAMPLES / "lft_report_scan.png").read_bytes()
    img = cv2.imdecode(np.frombuffer(scan, np.uint8), cv2.IMREAD_COLOR)
    h, w = img.shape[:2]
    tilted = cv2.warpAffine(img, cv2.getRotationMatrix2D((w / 2, h / 2), 2.5, 0.95), (w, h), borderValue=(90, 90, 90))
    expected = {"total_bilirubin": ("30.8", "HIGH"), "alt": ("78", "HIGH"), "albumin": ("38", "WITHIN"),
                "alp": ("132", "WITHIN"), "ggt": (None, "MISSING")}
    for found in (values("scan.png", scan), values("photo.jpg", cv2.imencode(".jpg", tilted)[1].tobytes())):
        assert {k: found[k] for k in expected} == expected


def test_vercel_without_a_database_says_what_to_do(monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app

    monkeypatch.setattr(get_settings(), "vercel", True)
    get_repository.cache_clear()
    r = TestClient(app).post("/api/auth/login", json={"email": "a@example.com", "password": "password123"})
    get_repository.cache_clear()
    assert r.status_code == 503 and "MONGODB_URI" in r.json()["detail"]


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
    body = {"name": "L", "email": _email(), "password": "password123"}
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
        pytest.skip("needs the trained ultrasound model")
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
    from app.services.explanation import service

    busy = set()

    def explain(edit=lambda reply: reply):
        def fake(prompt: str, model: str) -> str:
            if model in busy:
                raise TimeoutError
            facts = json.loads(prompt.split("\n", 1)[1])["lab_results"]
            words = {"HIGH": "is above the range", "LOW": "is below the range", "WITHIN": "is within the range",
                     "MISSING": "was not found"}
            return json.dumps(edit({"summary": "Some values are outside their range. Please talk to a doctor.",
                                    "items": [{"key": f["key"], "text": f"Your {f['name']} {words[f['flag']]}."}
                                              for f in facts], "imaging_note": None, "ml_note": None}))
        monkeypatch.setattr(service, "_call_gemini", fake)
        return _upload(client, auth, "lft", SAMPLES / "lft_report.pdf").json()["explanation"]

    monkeypatch.setattr(get_settings(), "gemini_api_key", "test-key")
    monkeypatch.setattr(service, "RETRY_PAUSE_SECONDS", 0)
    good = explain()
    assert good["source"] == "gemini" and not good["safety_filtered"]

    busy.add(get_settings().gemini_model)   # overloaded: the backup model answers, and is named
    stand_in = explain()
    assert stand_in["source"] == "gemini" and stand_in["model"] == get_settings().gemini_backup_model
    busy.clear()

    unsafe = explain(lambda r: {**r, "items": [{**i, "text": "This is normal."} for i in r["items"]]})
    assert unsafe["source"] == "fallback" and unsafe["safety_filtered"]
    assert explain(lambda r: {**r, "items": r["items"][:-1]})["source"] == "fallback"
    assert explain(lambda r: ["not", "an", "object"])["source"] == "fallback"

    calls = []

    def broken_twice(prompt, model):   # both models fail once: the main model is asked again
        calls.append(model)
        if len(calls) <= 2:
            raise TimeoutError
        return answer(prompt, model)
    explain()
    answer = service._call_gemini
    monkeypatch.setattr(service, "_call_gemini", broken_twice)
    again = _upload(client, auth, "lft", SAMPLES / "lft_report.pdf").json()["explanation"]
    s = get_settings()
    assert again["source"] == "gemini" and calls == [s.gemini_model, s.gemini_backup_model, s.gemini_model]

    def broken(_prompt, _model):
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
