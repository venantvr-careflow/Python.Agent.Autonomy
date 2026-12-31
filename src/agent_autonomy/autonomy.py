"""Graduated autonomy policy, circuit breaker and human-oversight checks (ch. 14 and 18)."""
import random
import secrets
from collections import defaultdict, deque
from collections.abc import Mapping
from dataclasses import dataclass
from enum import IntEnum
from types import MappingProxyType

REVIEWER_ROLES = frozenset({"care_coordinator", "physician"})

# Approvals remembered per reviewer; enough to count any realistic burst.
_APPROVAL_HISTORY = 1000


class AutonomyLevel(IntEnum):
    OUT_OF_AI = 1
    PROPOSE = 2
    SUPERVISED = 3
    AUTOMATIC = 4


@dataclass(frozen=True)
class AutonomyPolicyRule:
    """Autonomy is granted per care pathway, never per agent."""

    pathway: str
    level: AutonomyLevel
    requires_physician: bool = False

    def accepts_reviewer(self, role: str) -> bool:
        return role == "physician" if self.requires_physician else role in REVIEWER_ROLES


@dataclass(frozen=True)
class AutonomyReset:
    """Evidence of who restored autonomy, for which model and after which incident."""

    approved_by: str
    role: str
    model_version: str
    cleared_reason: str | None


class AutonomyCircuitBreaker:
    """Lowers autonomy at once on anomaly; only a registered medical role can restore it.

    Roles come from `approvers`, never from the caller: nobody can declare their own role.
    Without approvers, nobody can restore autonomy.
    """

    def __init__(
        self,
        initial_model_version: str,
        failure_threshold: int = 5,
        *,
        approvers: Mapping[str, str] = MappingProxyType({}),
        rate_window: int = 20,
        max_rejection_rate: float = 0.5,
    ) -> None:
        if failure_threshold < 1:
            raise ValueError("failure_threshold must be at least 1")
        if rate_window < 1:
            raise ValueError("rate_window must be at least 1")
        if not 0.0 < max_rejection_rate <= 1.0:
            raise ValueError("max_rejection_rate must be in ]0.0, 1.0]")
        self.current_model_version = initial_model_version
        self.degraded = False
        self.degradation_reason: str | None = None
        self.resets: list[AutonomyReset] = []
        self._approvers = approvers
        self._failure_threshold = failure_threshold
        self._max_rejection_rate = max_rejection_rate
        self._consecutive_rejections = 0
        self._recent_outcomes: deque[bool] = deque(maxlen=rate_window)

    def record_outcome(self, rejected: bool) -> None:
        """Watches both a streak of rejections and their rate over recent outcomes."""
        self._recent_outcomes.append(rejected)
        self._consecutive_rejections = self._consecutive_rejections + 1 if rejected else 0
        if self._consecutive_rejections == self._failure_threshold:
            self._degrade(f"{self._consecutive_rejections} consecutive rejections")
            return
        if self.degraded:
            return
        window = self._recent_outcomes
        if len(window) == window.maxlen and sum(window) / len(window) >= self._max_rejection_rate:
            self._degrade(f"{sum(window)} rejections in the last {len(window)} outcomes")

    def on_model_version_change(self, new_version: str) -> None:
        """A new model never inherits the trust earned by the previous one."""
        if new_version == self.current_model_version:
            return
        previous_version = self.current_model_version
        self.current_model_version = new_version
        self._degrade(f"model version changed: {previous_version} -> {new_version}")

    def effective_level(self, configured: AutonomyLevel) -> AutonomyLevel:
        if self.degraded and configured > AutonomyLevel.PROPOSE:
            return AutonomyLevel.PROPOSE
        return configured

    def reset(self, approved_by: str) -> AutonomyReset:
        role = self._approvers.get(approved_by)
        if role not in REVIEWER_ROLES:
            raise PermissionError(f"not a registered medical approver (role: {role})")
        record = AutonomyReset(
            approved_by, role, self.current_model_version, self.degradation_reason
        )
        self.resets.append(record)
        self.degraded = False
        self.degradation_reason = None
        self._consecutive_rejections = 0
        self._recent_outcomes.clear()
        return record

    def _degrade(self, reason: str) -> None:
        """Keeps every incident: whoever restores autonomy must see all they are clearing."""
        known = self.degradation_reason
        self.degraded = True
        self.degradation_reason = f"{known}; {reason}" if known else reason


@dataclass(frozen=True)
class RubberStampAlert:
    """A signal to examine the review workload, never an accusation."""

    reviewer: str
    approvals_in_window: int
    window_seconds: int


class RubberStampDetector:
    """Spots approval bursts too fast to be genuine reviews, per reviewer."""

    def __init__(self, burst_threshold: int = 10, window_seconds: int = 60) -> None:
        if burst_threshold < 1:
            raise ValueError("burst_threshold must be at least 1")
        if window_seconds < 1:
            raise ValueError("window_seconds must be at least 1")
        self._burst_threshold = burst_threshold
        self._window_seconds = window_seconds
        history = max(_APPROVAL_HISTORY, burst_threshold)
        self._approvals: defaultdict[str, deque[int]] = defaultdict(lambda: deque(maxlen=history))

    def record_approval(self, reviewer: str, timestamp: int) -> RubberStampAlert | None:
        approvals = self._approvals[reviewer.strip().casefold()]
        approvals.append(timestamp)
        # Counting instead of pruning: one aberrant clock value cannot erase a burst.
        in_window = sum(0 <= timestamp - past <= self._window_seconds for past in approvals)
        if in_window < self._burst_threshold:
            return None
        return RubberStampAlert(reviewer, in_window, self._window_seconds)


class RandomSampleAuditor:
    """Selects commands for after-the-fact review, independently of complaints.

    The draw depends only on the seed and the command id, so an auditor can replay it
    in any order. Without a seed, a random one is drawn for the lifetime of the object.
    """

    def __init__(self, sample_rate: float = 0.1, seed: int | None = None) -> None:
        if not 0.0 <= sample_rate <= 1.0:
            raise ValueError("sample_rate must be between 0.0 and 1.0")
        self._sample_rate = sample_rate
        self._seed = secrets.randbits(64) if seed is None else seed

    def should_audit(self, command_id: str) -> bool:
        draw = random.Random(f"{self._seed}:{command_id}").random()
        return draw < self._sample_rate
