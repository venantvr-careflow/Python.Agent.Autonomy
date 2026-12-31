import pytest

from agent_autonomy import (
    AutonomyCircuitBreaker,
    AutonomyLevel,
    AutonomyPolicyRule,
    RandomSampleAuditor,
    RubberStampAlert,
    RubberStampDetector,
)

APPROVERS = {"Gabrielle": "care_coordinator", "Dr Louis": "physician", "Mathis": "it_admin"}


def make_breaker(**options) -> AutonomyCircuitBreaker:
    return AutonomyCircuitBreaker("model-a", approvers=APPROVERS, **options)


def make_degraded_breaker() -> AutonomyCircuitBreaker:
    breaker = make_breaker()
    breaker.on_model_version_change("model-b")
    return breaker


# --- Policy --------------------------------------------------------------------------

def test_coordinator_or_physician_reviews_by_default():
    rule = AutonomyPolicyRule("teleconsultation", AutonomyLevel.PROPOSE)
    assert rule.accepts_reviewer("care_coordinator")
    assert rule.accepts_reviewer("physician")
    assert not rule.accepts_reviewer("it_admin")


def test_rule_can_reserve_the_review_to_a_physician():
    rule = AutonomyPolicyRule("nurse_coordination", AutonomyLevel.PROPOSE, requires_physician=True)
    assert rule.accepts_reviewer("physician")
    assert not rule.accepts_reviewer("care_coordinator")


# --- Circuit breaker -----------------------------------------------------------------

def test_breaker_degrades_exactly_at_consecutive_rejection_threshold():
    breaker = make_breaker(failure_threshold=3)
    breaker.record_outcome(rejected=True)
    breaker.record_outcome(rejected=True)
    assert breaker.degraded is False
    breaker.record_outcome(rejected=True)
    assert breaker.degraded is True
    assert "3" in breaker.degradation_reason


def test_accepted_outcome_resets_consecutive_rejections():
    breaker = make_breaker(failure_threshold=2)
    breaker.record_outcome(rejected=True)
    breaker.record_outcome(rejected=False)
    breaker.record_outcome(rejected=True)
    assert breaker.degraded is False


def test_high_rejection_rate_degrades_even_without_a_long_streak():
    breaker = make_breaker(failure_threshold=5)
    for index in range(20):
        breaker.record_outcome(rejected=index % 5 != 4)  # 4 rejections out of 5
    assert breaker.degraded is True


def test_occasional_rejections_do_not_degrade():
    breaker = make_breaker(failure_threshold=5)
    for index in range(200):
        breaker.record_outcome(rejected=index % 4 == 0)
    assert breaker.degraded is False


def test_accepted_outcome_does_not_rearm_a_degraded_breaker():
    breaker = make_degraded_breaker()
    breaker.record_outcome(rejected=False)
    assert breaker.degraded is True


def test_new_model_version_never_inherits_autonomy():
    breaker = make_degraded_breaker()
    assert breaker.current_model_version == "model-b"
    assert breaker.effective_level(AutonomyLevel.AUTOMATIC) is AutonomyLevel.PROPOSE
    assert breaker.effective_level(AutonomyLevel.SUPERVISED) is AutonomyLevel.PROPOSE


def test_same_model_version_keeps_autonomy():
    breaker = make_breaker()
    breaker.on_model_version_change("model-a")
    assert breaker.effective_level(AutonomyLevel.AUTOMATIC) is AutonomyLevel.AUTOMATIC


@pytest.mark.parametrize("level", [AutonomyLevel.OUT_OF_AI, AutonomyLevel.PROPOSE])
def test_degradation_never_promotes_low_levels(level):
    assert make_degraded_breaker().effective_level(level) is level


# --- Reset ---------------------------------------------------------------------------

@pytest.mark.parametrize("approved_by", ["Mathis", "Unknown", "", "   "])
def test_reset_is_refused_without_a_registered_medical_approver(approved_by):
    breaker = make_degraded_breaker()
    with pytest.raises(PermissionError):
        breaker.reset(approved_by)
    assert breaker.degraded is True
    assert breaker.resets == []


def test_nobody_can_reset_when_no_approver_is_registered():
    breaker = AutonomyCircuitBreaker("model-a")
    with pytest.raises(PermissionError):
        breaker.reset("Gabrielle")


@pytest.mark.parametrize("approved_by", ["Gabrielle", "Dr Louis"])
def test_reset_by_registered_approver_restores_autonomy(approved_by):
    breaker = make_degraded_breaker()
    breaker.reset(approved_by)
    assert breaker.degraded is False
    assert breaker.degradation_reason is None
    assert breaker.effective_level(AutonomyLevel.AUTOMATIC) is AutonomyLevel.AUTOMATIC


def test_reset_keeps_a_record_of_who_approved_what():
    breaker = make_degraded_breaker()
    breaker.reset("Gabrielle")
    record = breaker.resets[0]
    assert (record.approved_by, record.role) == ("Gabrielle", "care_coordinator")
    assert record.model_version == "model-b"
    assert "model-a -> model-b" in record.cleared_reason


def test_reset_clears_the_rejection_history():
    breaker = make_breaker(failure_threshold=2, rate_window=2)
    breaker.record_outcome(rejected=True)
    breaker.record_outcome(rejected=True)
    breaker.reset("Dr Louis")
    breaker.record_outcome(rejected=True)
    assert breaker.degraded is False


# --- Rubber stamp --------------------------------------------------------------------

def test_burst_of_approvals_raises_alert():
    detector = RubberStampDetector(burst_threshold=10, window_seconds=60)
    alerts = [detector.record_approval("Chloé", second * 5) for second in range(10)]
    assert alerts[:9] == [None] * 9
    assert alerts[9] == RubberStampAlert("Chloé", approvals_in_window=10, window_seconds=60)


def test_spaced_approvals_raise_no_alert():
    detector = RubberStampDetector(burst_threshold=3, window_seconds=60)
    assert [detector.record_approval("Chloé", n * 120) for n in range(10)] == [None] * 10


def test_window_boundary_is_inclusive():
    inside = RubberStampDetector(burst_threshold=2, window_seconds=60)
    inside.record_approval("Chloé", 0)
    assert inside.record_approval("Chloé", 60) is not None
    outside = RubberStampDetector(burst_threshold=2, window_seconds=60)
    outside.record_approval("Chloé", 0)
    assert outside.record_approval("Chloé", 61) is None


def test_reviewers_have_independent_windows():
    detector = RubberStampDetector(burst_threshold=2, window_seconds=60)
    assert detector.record_approval("Chloé", 0) is None
    assert detector.record_approval("Gabrielle", 1) is None
    assert detector.record_approval("Chloé", 2).reviewer == "Chloé"


def test_spelling_variants_are_the_same_reviewer():
    detector = RubberStampDetector(burst_threshold=2, window_seconds=60)
    detector.record_approval("Chloé", 0)
    assert detector.record_approval(" chloé ", 1) is not None


def test_aberrant_timestamp_does_not_erase_a_burst():
    detector = RubberStampDetector(burst_threshold=3, window_seconds=60)
    detector.record_approval("Chloé", 0)
    detector.record_approval("Chloé", 1)
    detector.record_approval("Chloé", 10**9)
    assert detector.record_approval("Chloé", 2) == RubberStampAlert("Chloé", 3, 60)


# --- Random sample -------------------------------------------------------------------

def test_sample_rate_extremes():
    commands = [f"D{n}" for n in range(200)]
    assert not any(RandomSampleAuditor(0.0).should_audit(c) for c in commands)
    assert all(RandomSampleAuditor(1.0).should_audit(c) for c in commands)


def test_seeded_sample_is_reproducible_whatever_the_call_order():
    commands = [f"D{n}" for n in range(500)]
    first, second = RandomSampleAuditor(0.1, seed=42), RandomSampleAuditor(0.1, seed=42)
    selected = {c for c in commands if first.should_audit(c)}
    assert selected == {c for c in reversed(commands) if second.should_audit(c)}
    assert 25 <= len(selected) <= 75


def test_different_seeds_select_different_samples():
    commands = [f"D{n}" for n in range(500)]
    samples = [
        {c for c in commands if auditor.should_audit(c)}
        for auditor in (RandomSampleAuditor(0.1, seed=1), RandomSampleAuditor(0.1, seed=2))
    ]
    assert samples[0] != samples[1]


@pytest.mark.parametrize(
    "build",
    [
        lambda: make_breaker(failure_threshold=0),
        lambda: make_breaker(rate_window=0),
        lambda: make_breaker(max_rejection_rate=0.0),
        lambda: make_breaker(max_rejection_rate=1.1),
        lambda: RubberStampDetector(burst_threshold=0),
        lambda: RubberStampDetector(window_seconds=0),
        lambda: RandomSampleAuditor(-0.1),
        lambda: RandomSampleAuditor(1.1),
    ],
)
def test_invalid_configuration_is_rejected(build):
    with pytest.raises(ValueError):
        build()


def test_second_incident_does_not_erase_the_first_from_the_evidence():
    breaker = AutonomyCircuitBreaker("model-a", 2, approvers={"louis": "physician"})
    breaker.on_model_version_change("model-b")
    for _ in range(4):
        breaker.record_outcome(rejected=True)
    cleared = breaker.reset("louis").cleared_reason
    assert "model-a -> model-b" in cleared
    assert cleared.count("consecutive rejections") == 1
