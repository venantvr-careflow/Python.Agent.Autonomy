"""Episode 3/7: new model Monday (ch. 14 and 18)."""
import sys
from pathlib import Path

SRC = str(Path(__file__).resolve().parent / "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

from agent_autonomy import (  # noqa: E402
    AutonomyCircuitBreaker,
    AutonomyLevel,
    AutonomyPolicyRule,
    RandomSampleAuditor,
    RubberStampDetector,
)

POLICY = (
    ("opening hours, logistics", AutonomyPolicyRule("logistics_info", AutonomyLevel.AUTOMATIC)),
    ("specialist search", AutonomyPolicyRule("specialist_search", AutonomyLevel.SUPERVISED)),
    ("teleconsultation (D1, Mila)", AutonomyPolicyRule("teleconsultation", AutonomyLevel.PROPOSE)),
    ("life-threatening emergency", AutonomyPolicyRule("emergency_15", AutonomyLevel.OUT_OF_AI)),
)
LEVELS = {
    AutonomyLevel.OUT_OF_AI: "1. no AI",
    AutonomyLevel.PROPOSE: "2. proposes, a human approves",
    AutonomyLevel.SUPERVISED: "3. acts, checked afterwards",
    AutonomyLevel.AUTOMATIC: "4. acts alone",
}
SEARCHES = 40


def show_levels(breaker: AutonomyCircuitBreaker) -> None:
    for label, rule in POLICY:
        level = breaker.effective_level(rule.level)
        lowered = "   <- lowered" if level != rule.level else ""
        print(f"  {label:<27} {LEVELS[level]}{lowered}")


def main() -> None:
    breaker = AutonomyCircuitBreaker(
        "model-2026-09",
        approvers={"Gabrielle": "care_coordinator", "Dr Louis": "physician", "Mathis": "it_admin"},
    )
    print("Episode 3/7 · New model Monday")
    print("Each pathway has its own level of autonomy:")
    show_levels(breaker)
    print(f"\nOn Monday, the LLM is replaced. {SEARCHES} specialist searches come in,")
    print("and the new model is wrong every other time.")

    wrong = [number % 2 == 0 for number in range(SEARCHES)]
    print("\nWITHOUT a circuit breaker, the new model inherits the trust earned by the old one")
    print(f"  DAMAGE   {sum(wrong)} wrong answers sent before Friday's check")

    print("\nWITH the circuit breaker, trust starts again from zero")
    breaker.on_model_version_change("model-2026-12")
    level = breaker.effective_level(AutonomyLevel.SUPERVISED)
    sent_alone = sum(wrong) if level > AutonomyLevel.PROPOSE else 0
    if sent_alone:
        raise SystemExit("FAILED: the new model still acts alone")
    print(f"  AVOIDED  {sent_alone} wrong answers sent: each one waits for a human")
    show_levels(breaker)

    print("\nWho can give the agent its autonomy back?")
    try:
        breaker.reset("Mathis")
    except PermissionError:
        print("  REFUSED  Mathis: the register says it_admin, and nobody can declare another role")
    else:
        raise SystemExit("FAILED: it_admin restored the autonomy")
    record = breaker.reset("Gabrielle")
    print(f"  ACCEPTED {record.approved_by} ({record.role}), and the decision is kept on record")

    print("\nTuesday, 2:02 p.m.: Chloé approves 10 requests in 45 seconds")
    detector = RubberStampDetector(burst_threshold=10, window_seconds=60)
    alert = None
    for index in range(10):
        alert = detector.record_approval("Chloé", index * 5)
    if alert is None:
        raise SystemExit("FAILED: the burst was not detected")
    print("  WITHOUT  all 10 requests say “Approved by Chloé”. Everything looks fine.")
    print(f"  WITH     ALERT: {alert.approvals_in_window} approvals in less than "
          f"{alert.window_seconds} s. The queue is too long, Chloé needs help.")

    commands = [f"D{number}" for number in range(1, 51)]
    auditor = RandomSampleAuditor(0.1, seed=2026)
    sample = [command for command in commands if auditor.should_audit(command)]
    print("\nOn Friday, requests picked at random are reviewed, not only the complaints")
    print(f"  {', '.join(sample)}")


if __name__ == "__main__":
    main()
