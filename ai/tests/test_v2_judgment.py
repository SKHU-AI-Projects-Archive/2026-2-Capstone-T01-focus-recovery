"""v2 두 단계 분석: 특징 계산이 학습 코드와 같고, 판정·근거·구간 상태가 계약대로 나오는지 확인한다.
실제 모델은 쓰지 않는다 (가짜 판정 모델 + 가짜 언어 모델)."""
import json
from copy import deepcopy
from types import SimpleNamespace

import numpy as np
import pytest

import main
from conftest import FakeEmbedding, analysis_request, signed
from v2.contracts import check
from v2.judgment import (DEFAULT_RATIONALE, JUDGMENT_VERSION, RATIONALE_PROMPT_VERSION, TwoStageAnalysisModel,
                         decide, flow_features, mlp_input, page_features, suffix_features, three_class)
from v2.service import V2Service

ANALYZE = "/api/ai/analyses"


# ---------------------------------------------------------------- 학습 코드와 같은 특징
def synthetic_session(n=7, seed=3):
    rng = np.random.default_rng(seed)
    visits = [{"visitId": f"v{i}", "sequence": i + 1, "domain": ["a.com", "b.org", "c.net"][i % 3 if i > 2 else 0],
               "searchQuery": "질문" if i % 4 == 1 else None, "activeDurationMs": None, "tabSwitchCount": None,
               "title": f"t{i}", "content": f"c{i}"} for i in range(n)]
    windows = [{"windowIndex": k + 1, "visitIds": [visits[k + j]["visitId"] for j in range(3)]} for k in range(n - 2)]
    record = {"goalId": "g", "goalText": "goal", "sessionId": "s", "scenarioType": "X", "visits": visits,
              "windows": windows}
    cos = {v["visitId"]: float(rng.uniform(0, 1)) for v in visits}
    rer = {v["visitId"]: float(rng.uniform(0, 1)) for v in visits}
    probs = {}
    for v in visits:
        p = rng.dirichlet([1, 1, 1])
        probs[v["visitId"]] = [float(x) for x in p]
    return record, cos, rer, probs


def test_window_features_match_training_code():
    # 구간 분류기 학습 스크립트는 실험 코드라 저장소에 없을 수 있다.
    train_suffix = pytest.importorskip("training.experiment_transition2").suffix_features
    from training.experiment_stacking import page_prob_features
    from training.train_additional import features, rows_without_behavior

    record, cos, rer, probs = synthetic_session()
    expected = np.hstack([features(rows_without_behavior([record], cos), False),
                          features(rows_without_behavior([record], rer), False),
                          page_prob_features([record], probs), train_suffix([record], probs)])
    visits = {v["visitId"]: {**v, "cos": cos[v["visitId"]], "rerank": rer[v["visitId"]], "probs": probs[v["visitId"]]}
              for v in record["visits"]}
    ordered = sorted(visits.values(), key=lambda v: v["sequence"])
    drifted, rows = 0.0, []
    for w in record["windows"]:
        window = [visits[i] for i in w["visitIds"]]
        end = max(v["sequence"] for v in window)
        history = [v for v in ordered if v["sequence"] <= end]
        p = [v["probs"] for v in window]
        rows.append(flow_features(w["windowIndex"], window, ordered[:3], history, "cos")
                    + flow_features(w["windowIndex"], window, ordered[:3], history, "rerank")
                    + page_features(p, [v["probs"] for v in history], drifted) + suffix_features(p))
        drifted = max(drifted, min(x[2] for x in p))
    np.testing.assert_allclose(np.array(rows), expected, rtol=1e-9, atol=1e-12)
    assert expected.shape[1] == 40


def test_page_mlp_input_matches_training_code_except_position():
    from training.experiment_page_mlp import page_table

    record, _, _, _ = synthetic_session(n=5)
    rng = np.random.default_rng(1)

    def unit(x):
        return (x / np.linalg.norm(x)).astype(np.float32)
    emb = {"goal:goal": unit(rng.normal(size=8))}
    emb.update({"visit:" + v["visitId"]: unit(rng.normal(size=8)) for v in record["visits"]})
    expected, _, _ = page_table([record], emb, {})
    history = []
    for i, v in enumerate(record["visits"]):
        x, mlp_cos = mlp_input(emb["goal:goal"], emb["visit:" + v["visitId"]], history, i)
        np.testing.assert_allclose(x[:-1], expected[i][:-1], rtol=1e-6)
        history.append({"mlpCos": mlp_cos, "vector": emb["visit:" + v["visitId"]]})


def test_decision_rule_and_three_class():
    assert decide([0.1, 0.1, 0.8], 0.75, 1.3) == "DRIFT"
    assert decide([0.5, 0.45, 0.05], 0.75, 1.3) == "TRANSITION"
    assert decide([0.7, 0.25, 0.05], 0.75, 1.3) == "NORMAL"
    assert three_class(0.2, [0.6, 0.2, 0.2]) == pytest.approx([0.6, 0.2, 0.2])
    assert three_class(1.0, [0.0, 0.0, 1.0]) == pytest.approx([0.0, 0.0, 1.0])


# ---------------------------------------------------------------- 두 단계 모델
class FakeJudges:
    """제목에 'off'가 있으면 무관. 구간 확률은 무관 확률 요약(suffix 특징)으로 정한다."""
    gamma, tau = 0.75, 1.3

    def __init__(self):
        self.calls = 0

    def full_cosine(self, goal, title, content):
        return 0.2 if "off" in title else 0.8

    def rerank(self, goal, title, content):
        return 0.1 if "off" in title else 0.9

    def unrelated(self, goal, title, content):
        self.calls += 1
        return 0.95 if "off" in title else 0.05

    def vectors(self, goal, title, content):
        return np.ones(4, dtype=np.float32) / 2, np.ones(4, dtype=np.float32) / 2

    def page_probs(self, features):
        return [0.7, 0.2, 0.1]

    def window_probs(self, features):
        assert len(features) == 40
        n, t, d = features[-3:]
        return [n, t, d]


class KoreanContext:
    config = SimpleNamespace(version="synthetic-context-mock")

    def __init__(self, sentence="목표와 관련된 페이지입니다"):
        self.calls, self.sentence = [], sentence

    def _generate(self, prompt, **kwargs):
        self.calls.append((json.loads(prompt), kwargs))
        return kwargs.get("assistant_prefix", "") + self.sentence + '"'


def window(titles, index, start, domains=None):
    body = analysis_request()
    for k, v in enumerate(body["visits"]):
        v.update(visitId=f"00000000-0000-4000-8000-{start + k:012d}", sequence=start + k, title=titles[k])
        if domains:
            v["domain"] = domains[k]
    body["windowIndex"] = index
    body["windowId"] = f"00000000-0000-4000-8000-{100 + index:012d}"
    body["analysisId"] = f"00000000-0000-4000-8000-{200 + index:012d}"
    return signed(body)


def test_two_stage_judges_pages_and_window_and_writes_short_rationales():
    context, judges = KoreanContext(), FakeJudges()
    model = TwoStageAnalysisModel(FakeEmbedding(), context, judges)
    result = model.analyze(window(["page a", "page off b", "page off c"], 1, 1, ["x.com", "y.com", "z.com"]), 0)
    check("AnalysisResponse", result)
    assert [p["label"] for p in result["pageResults"]] == ["DIRECT", "UNRELATED", "UNRELATED"]
    assert result["windowJudgment"]["state"] == "TRANSITION"
    assert result["modelVersions"]["judgment"] == JUDGMENT_VERSION
    assert result["modelVersions"]["prompt"] == RATIONALE_PROMPT_VERSION
    assert all(p["rationale"] == "목표와 관련된 페이지입니다" for p in result["pageResults"])
    # 언어 모델에는 본문을 보내지 않고 제목과 판정 결과만 보낸다.
    sent, kwargs = context.calls[1]
    assert set(sent) == {"originalGoal", "page", "judgment"} and "content" not in sent["page"]
    assert sent["judgment"] == {"label": "UNRELATED", "unrelatedProbability": 0.95, "windowState": "TRANSITION"}
    assert kwargs["max_new_tokens"] == 40


def test_overlapping_window_judges_only_the_new_page():
    context, judges = KoreanContext(), FakeJudges()
    model = TwoStageAnalysisModel(FakeEmbedding(), context, judges)
    model.analyze(window(["page a", "page off b", "page off c"], 1, 1), 0)
    result = model.analyze(window(["page off b", "page off c", "page off d"], 2, 2), 0)
    assert result["windowJudgment"]["state"] == "DRIFT"
    assert judges.calls == 4 and len(context.calls) == 4  # 새 페이지 하나만 판정·근거 생성


def test_rejected_or_foreign_rationale_falls_back_to_default_sentence():
    model = TwoStageAnalysisModel(FakeEmbedding(), KoreanContext("unrelated to the goal"), FakeJudges())
    result = model.analyze(window(["page a", "page b", "page off c"], 1, 1), 0)
    assert [p["rationale"] for p in result["pageResults"]] == [
        DEFAULT_RATIONALE["DIRECT"], DEFAULT_RATIONALE["DIRECT"], DEFAULT_RATIONALE["UNRELATED"]]
    assert result["windowJudgment"]["state"] == "NORMAL"


def test_forget_clears_session_history():
    judges = FakeJudges()
    model = TwoStageAnalysisModel(FakeEmbedding(), KoreanContext(), judges)
    body = window(["page a", "page b", "page c"], 1, 1)
    model.analyze(body, 0)
    model.forget()
    model.analyze(body, 0)
    assert judges.calls == 6


def test_api_returns_window_judgment(client):
    http, service = client
    service.model = TwoStageAnalysisModel(FakeEmbedding(), KoreanContext(), FakeJudges())
    response = http.post(ANALYZE, json=window(["page off a", "page off b", "page off c"], 1, 1, ["a.kr"] * 3))
    assert response.status_code == 200, response.text
    assert response.json()["windowJudgment"]["state"] == "DRIFT"


def test_privacy_invalidation_clears_two_stage_history():
    service = V2Service()
    judges = FakeJudges()
    service.model = TwoStageAnalysisModel(FakeEmbedding(), KoreanContext(), judges)
    service.model.analyze(window(["page a", "page b", "page c"], 1, 1), 0)
    service.invalidate_visits({"00000000-0000-4000-8000-000000000001"})
    assert service.model.history.sessions == {}


def test_request_domain_is_optional_in_contract():
    body = deepcopy(analysis_request())
    body["visits"][0]["domain"] = "ko.wikipedia.org"
    check("AnalysisRequest", signed(body))
    check("AnalysisRequest", analysis_request())
