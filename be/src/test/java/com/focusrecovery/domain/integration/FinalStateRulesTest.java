package com.focusrecovery.domain.integration;

import static org.assertj.core.api.Assertions.*;
import java.util.*;
import java.util.stream.*;
import org.junit.jupiter.api.*;
import com.focusrecovery.domain.window.service.FinalStateRules;
import com.focusrecovery.domain.window.dto.SaveWindowState.Behavior;
import com.focusrecovery.domain.analysis.dto.V2AnalysisCompletion;
import com.focusrecovery.domain.analysis.dto.V2AnalysisCompletion.Page;

class FinalStateRulesTest {
	@TestFactory Stream<DynamicTest> all216Combinations() {
		List<DynamicTest> tests = new ArrayList<>();
		for (String a : List.of("DIRECT", "JUSTIFIED_DETOUR", "UNRELATED"))
		for (String b : List.of("DIRECT", "JUSTIFIED_DETOUR", "UNRELATED"))
		for (String c : List.of("DIRECT", "JUSTIFIED_DETOUR", "UNRELATED"))
		for (int bits = 0; bits < 8; bits++) {
			List<String> labels = List.of(a, b, c); int mask = bits;
			List<Page> pages = IntStream.range(0, 3).mapToObj(i -> new Page(i + 1, new UUID(0, i + 1), labels.get(i), 0, "synthetic")).toList();
			List<Behavior> behaviors = IntStream.range(0, 3).mapToObj(i -> new Behavior(new UUID(0, i + 1), (mask & (1 << i)) == 0 ? 299999 : 300000, 0, 1)).toList();
			// Independent explicit conditions, not another copy of the suffix loop.
			String expected = !c.equals("UNRELATED") ? "NORMAL"
				: (b.equals("UNRELATED") && a.equals("UNRELATED")) || (mask & 4) != 0 || (b.equals("UNRELATED") && (mask & 2) != 0) ? "DRIFT"
				: b.equals("UNRELATED") ? "TRANSITION" : "NORMAL";
			tests.add(DynamicTest.dynamicTest(labels + " " + bits, () -> assertThat(new FinalStateRules().judge(pages, behaviors)).isEqualTo(expected)));
		}
		return tests.stream();
	}
	@Test void aiWindowJudgmentIsUsedAndOnlyLongUnrelatedSuffixVisitsForceDrift() {
		var rules = new FinalStateRules();
		var probabilities = new V2AnalysisCompletion.Probabilities(0.2, 0.7, 0.1);
		List<Page> pages = IntStream.range(0, 3).mapToObj(i -> new Page(i + 1, new UUID(0, i + 1), i == 0 ? "UNRELATED" : i == 1 ? "DIRECT" : "UNRELATED", 0, "synthetic")).toList();
		for (String state : List.of("NORMAL", "TRANSITION", "DRIFT")) {
			var judgment = new V2AnalysisCompletion.WindowJudgment(state, probabilities);
			List<Behavior> short3 = IntStream.range(0, 3).mapToObj(i -> new Behavior(new UUID(0, i + 1), 5000, 0, 1)).toList();
			assertThat(rules.judge(pages, short3, judgment)).isEqualTo(state);
			// 첫 페이지는 끝에서 이어진 UNRELATED가 아니므로 길어도 영향 없음, 마지막 페이지가 길면 DRIFT.
			List<Behavior> longFirst = IntStream.range(0, 3).mapToObj(i -> new Behavior(new UUID(0, i + 1), i == 0 ? 300000 : 5000, 0, 1)).toList();
			assertThat(rules.judge(pages, longFirst, judgment)).isEqualTo(state);
			List<Behavior> longLast = IntStream.range(0, 3).mapToObj(i -> new Behavior(new UUID(0, i + 1), i == 2 ? 300000 : 5000, 0, 1)).toList();
			assertThat(rules.judge(pages, longLast, judgment)).isEqualTo("DRIFT");
		}
		assertThat(rules.version(null)).isEqualTo(FinalStateRules.VERSION);
		assertThat(rules.version(new V2AnalysisCompletion.WindowJudgment("NORMAL", probabilities))).isEqualTo(FinalStateRules.MODEL_VERSION);
		var behaviors = IntStream.range(0, 3).mapToObj(i -> new Behavior(new UUID(0, i + 1), 5000, 0, 1)).toList();
		assertThatThrownBy(() -> rules.judge(pages, behaviors, new V2AnalysisCompletion.WindowJudgment("LOST", probabilities))).isInstanceOf(IllegalArgumentException.class);
		assertThat(rules.judge(pages, behaviors, null)).isEqualTo("NORMAL");
	}
	@Test void missingAndUnpairedInputsAreRejected() {
		var rules = new FinalStateRules();
		assertThatThrownBy(() -> rules.judge(null, null)).isInstanceOf(IllegalArgumentException.class);
		var pages = List.of(new Page(1, UUID.randomUUID(), "DIRECT", 0, "synthetic"));
		assertThatThrownBy(() -> rules.judge(pages, List.of())).isInstanceOf(IllegalArgumentException.class);
	}
}
