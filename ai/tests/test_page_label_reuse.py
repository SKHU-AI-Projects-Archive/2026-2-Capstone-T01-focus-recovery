"""Overlapping windows judge each page once: the first label/rationale of a page is reused and only
new pages are generated (AI_V2_REUSE_PAGE_LABELS=0 turns this off)."""
import sqlite3
from copy import deepcopy

import pytest

import main
from conftest import FAKE_PAGES, FakeContext, FakeEmbedding, analysis_request, signed
from v2.model import REUSE_NOTE, PageAnalysisModel
from v2.service import V2Service
from v2.store import AnalysisResultStore

ANALYZE = "/api/ai/analyses"
DIRECT, DETOUR, UNRELATED = (label for label, _ in FAKE_PAGES)


def visit(k, position):
    v = deepcopy(analysis_request()["visits"][0])
    v.update(position=position, visitId=f"00000000-0000-4000-8000-{k:012d}", sequence=k)
    return v


def window(pages, index, goal=None):
    """Window over visits `pages` (sequence numbers), e.g. (1, 2, 3) then (2, 3, 4)."""
    body = analysis_request()
    body["visits"] = [visit(k, position) for position, k in enumerate(pages, 1)]
    body["windowIndex"] = index
    body["windowId"] = f"00000000-0000-4000-8000-{100 + index:012d}"
    body["analysisId"] = f"00000000-0000-4000-8000-{200 + index:012d}"
    if goal is not None:
        body["goalText"] = goal
    return signed(body)


def labels(response):
    assert response.status_code == 200, response.text
    return [p["label"] for p in response.json()["pageResults"]]


@pytest.fixture
def stored(client, tmp_path):
    http, service = client
    service.result_store = AnalysisResultStore(tmp_path / "results.db")
    return http, service, service.result_store


def test_next_window_generates_only_the_new_page(client):
    http, service = client
    calls = service.model.context.calls
    # The fake model labels by position: DIRECT, DETOUR, UNRELATED.
    assert labels(http.post(ANALYZE, json=window((1, 2, 3), 1))) == [DIRECT, DETOUR, UNRELATED]
    assert len(calls) == 1
    second = http.post(ANALYZE, json=window((2, 3, 4), 2))
    # Visits 2 and 3 keep their first judgments although they moved to positions 1 and 2.
    assert labels(second) == [DETOUR, UNRELATED, UNRELATED]
    assert len(calls) == 2
    options = calls[1][1]
    assert REUSE_NOTE in options["system_prompt"]
    prefix = options["assistant_prefix"]  # stored pages written by code, only position 3 is generated
    assert prefix.endswith('{"position":3,"visitId":"00000000-0000-4000-8000-000000000004","label":"')
    assert f'"label":"{DETOUR}","rationale":"{FAKE_PAGES[1][1]}"' in prefix
    first_rationales = {p["visitId"]: p["rationale"] for p in
                        http.post(ANALYZE, json=window((1, 2, 3), 1)).json()["pageResults"]}
    for page in second.json()["pageResults"][:2]:
        assert page["rationale"] == first_rationales[page["visitId"]]


def test_same_pages_again_need_no_generation(client):
    http, service = client
    labels(http.post(ANALYZE, json=window((1, 2, 3), 1)))
    again = window((1, 2, 3), 1)
    again["analysisId"] = "00000000-0000-4000-8000-000000000999"
    assert labels(http.post(ANALYZE, json=signed(again))) == [DIRECT, DETOUR, UNRELATED]
    assert len(service.model.context.calls) == 1


def test_reuse_can_be_turned_off(client, monkeypatch):
    monkeypatch.setenv("AI_V2_REUSE_PAGE_LABELS", "0")
    http, service = client
    labels(http.post(ANALYZE, json=window((1, 2, 3), 1)))
    assert labels(http.post(ANALYZE, json=window((2, 3, 4), 2))) == [DIRECT, DETOUR, UNRELATED]
    assert "assistant_prefix" not in service.model.context.calls[1][1]
    assert not service.page_labels


def test_other_goal_is_judged_anew(client):
    http, service = client
    labels(http.post(ANALYZE, json=window((1, 2, 3), 1)))
    other = window((2, 3, 4), 2, goal="다른 합성 목표")
    assert labels(http.post(ANALYZE, json=other)) == [DIRECT, DETOUR, UNRELATED]
    assert "assistant_prefix" not in service.model.context.calls[1][1]


def test_failed_new_page_falls_back_to_whole_window_keeping_stored_pages(client):
    http, service = client
    labels(http.post(ANALYZE, json=window((1, 2, 3), 1)))
    # The new page is rejected twice in the reuse reply; the whole window is then judged as before.
    service.model.context.outputs = ["not json", "not json"]
    assert labels(http.post(ANALYZE, json=window((2, 3, 4), 2))) == [DETOUR, UNRELATED, UNRELATED]
    calls = service.model.context.calls
    assert len(calls) == 4 and "assistant_prefix" not in calls[3][1]


def test_stored_rationale_quoting_the_new_page_is_judged_again(client):
    http, service = client
    labels(http.post(ANALYZE, json=window((1, 2, 3), 1)))
    body = window((2, 3, 4), 2)
    body["visits"][2]["content"] = FAKE_PAGES[1][1]  # visit 2's stored rationale now appears in a page
    response = http.post(ANALYZE, json=signed(body))
    assert labels(response) == [DIRECT, UNRELATED, UNRELATED]  # position 1 generated, 2 reused
    assert len(service.model.context.calls) == 3


def test_quarantine_clears_remembered_pages(client):
    http, service = client
    labels(http.post(ANALYZE, json=window((1, 2, 3), 1)))
    assert service.page_labels
    service.invalidate_visits(["00000000-0000-4000-8000-000000000009"])
    assert not service.page_labels


def test_durable_reuse_after_restart_and_retraction(stored, monkeypatch):
    http, service, store = stored
    labels(http.post(ANALYZE, json=window((1, 2, 3), 1)))
    assert not service.page_labels  # with a result DB the labels live only in the DB
    restarted = V2Service(main.state.inference_lock, result_store=store)
    restarted.model = PageAnalysisModel(FakeEmbedding(), FakeContext())
    monkeypatch.setattr(main, "v2_service", restarted)
    assert labels(http.post(ANALYZE, json=window((2, 3, 4), 2))) == [DETOUR, UNRELATED, UNRELATED]
    assert len(restarted.model.context.calls) == 1
    with sqlite3.connect(store.path) as db:
        assert db.execute("SELECT COUNT(*) FROM page_label").fetchone()[0] == 4
    restarted.invalidate_visits(["00000000-0000-4000-8000-000000000002"])
    with sqlite3.connect(store.path) as db:
        rows = {r[0] for r in db.execute("SELECT visit_id FROM page_label")}
    assert "00000000-0000-4000-8000-000000000002" not in rows and len(rows) == 3
