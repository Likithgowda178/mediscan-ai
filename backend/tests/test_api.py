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
