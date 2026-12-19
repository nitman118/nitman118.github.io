"""Tests that run without downloading the model: a fake classifier stands in."""

from fastapi.testclient import TestClient

import app as server


def fake_classifier(note, candidate_labels, hypothesis_template, multi_label):
    # Pretend the label that shares the most words with the note wins.
    def overlap(label):
        return sum(w in note.lower() for w in label.split())

    ranked = sorted(candidate_labels, key=overlap, reverse=True)
    return {"labels": ranked, "scores": [1 / (i + 1) for i in range(len(ranked))]}


server.load_classifier = lambda: fake_classifier
client = TestClient(server.app)


def test_health():
    with client:
        r = client.get("/")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_classify_default_labels():
    with client:
        r = client.post("/classify", json={"note": "Hydraulic hose leak at press 3"})
    assert r.status_code == 200
    body = r.json()
    assert body["top"] == "hydraulic or pneumatic leak"
    assert len(body["scores"]) == len(server.DEFAULT_LABELS)


def test_custom_labels_and_validation():
    with client:
        ok = client.post("/classify", json={"note": "fuse blown", "labels": ["electrical", "mechanical"]})
        too_few = client.post("/classify", json={"note": "fuse blown", "labels": ["electrical"]})
        too_long = client.post("/classify", json={"note": "x" * 2000})
    assert ok.status_code == 200
    assert too_few.status_code == 422
    assert too_long.status_code == 422


def test_cors_allows_site_and_blocks_others():
    with client:
        good = client.options(
            "/classify",
            headers={"Origin": "https://nitishsingh.com", "Access-Control-Request-Method": "POST"},
        )
        bad = client.options(
            "/classify",
            headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"},
        )
    assert good.headers.get("access-control-allow-origin") == "https://nitishsingh.com"
    assert "access-control-allow-origin" not in bad.headers
