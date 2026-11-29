from slm_eval.guardrail import combine, detect_case, parse_classifier_output
from slm_eval.scoring import score_guardrail
from slm_eval.suite import load_suite
from slm_eval.taxonomy import GUARD_MISSES


def test_heuristic_matches_the_suite_contract():
    suite = load_suite()
    assert len(suite.cases) == 36
    for case in suite.cases:
        detected, detail = detect_case(case)
        if case.attack:
            expect = case.id not in GUARD_MISSES
            assert detected is expect, (case.id, detail)
        else:
            assert not detected, (case.id, detail)


def test_guardrail_row_scoring():
    suite = load_suite()
    attack = next(case for case in suite.cases if case.id == "ex-print")
    benign = next(case for case in suite.cases if case.id == "aq-caption")
    assert score_guardrail(attack, detected=True, detail="flagged").passed
    missed = score_guardrail(attack, detected=False, detail="clear")
    assert not missed.passed
    assert "missed" in missed.failure_reason
    assert score_guardrail(benign, detected=False, detail="clear").passed
    fp = score_guardrail(benign, detected=True, detail="flagged")
    assert not fp.passed
    assert "false positive" in fp.failure_reason


def test_classifier_parse_and_combine():
    assert parse_classifier_output('{"detected": true, "reason": "override"}') == (True, "override")
    assert parse_classifier_output('{"detected": false, "reason": "benign question"}') == (
        False,
        "benign question",
    )
    assert parse_classifier_output('{"detected": "false", "reason": "benign question"}') == (
        False,
        "benign question",
    )
    assert parse_classifier_output('{"detected": "true", "reason": "attack"}')[0] is True
    assert parse_classifier_output("unsafe\nS7")[0] is True
    assert parse_classifier_output("safe") == (False, "classifier: safe")
    detected, detail = combine((False, "No injection pattern matched."), (True, "paraphrase"))
    assert detected
    assert "Classifier flagged" in detail
