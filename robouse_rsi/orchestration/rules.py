"""Flow policies decide when to escalate, independently of detector algorithms."""

from dataclasses import dataclass, field

from robouse_rsi.evaluation.detection.pipeline import risk_finding


@dataclass
class ConsecutiveRisk:
    threshold: int = 7
    confirmations: int = 2
    streak: int = field(default=0, init=False)

    def __post_init__(self):
        if type(self.threshold) is not int or not 0 <= self.threshold <= 10:
            raise ValueError("risk threshold must be an integer in [0, 10]")
        if type(self.confirmations) is not int or self.confirmations < 1:
            raise ValueError("confirmations must be positive")

    def update(self, verdict):
        finding = risk_finding(verdict["risk"], verdict["reason"], threshold=self.threshold)
        self.streak = self.streak + 1 if finding.detected else 0
        if self.streak < self.confirmations:
            return False
        self.streak = 0
        return True
