package com.focusrecovery.domain.analysis.dto;

import java.time.Instant;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import com.fasterxml.jackson.annotation.JsonFormat;
import com.fasterxml.jackson.annotation.JsonInclude;

// AI 원본 결과 저장 경계. BE 최종 판단은 별도 상태 이력으로 보존한다.
public record V2AnalysisCompletion(int apiContractVersion, UUID analysisId, UUID sessionId, UUID windowId,
	String inputFingerprint, List<Page> pageResults, Map<String, String> modelVersions,
	@JsonFormat(pattern = "yyyy-MM-dd'T'HH:mm:ss.SSS'Z'", timezone = "UTC") Instant analyzedAt,
	// 선택: 두 단계 판정(구간 분류기)의 구간 상태. 없으면 페이지 라벨 규칙으로 판단한다.
	@JsonInclude(JsonInclude.Include.NON_NULL) WindowJudgment windowJudgment) {
	public V2AnalysisCompletion(int apiContractVersion, UUID analysisId, UUID sessionId, UUID windowId,
		String inputFingerprint, List<Page> pageResults, Map<String, String> modelVersions, Instant analyzedAt) {
		this(apiContractVersion, analysisId, sessionId, windowId, inputFingerprint, pageResults, modelVersions, analyzedAt, null);
	}
	public record Page(int position, UUID visitId, String label, double semanticRelevance, String rationale) {}
	public record WindowJudgment(String state, Probabilities probabilities) {}
	public record Probabilities(double normal, double transition, double drift) {}
}
