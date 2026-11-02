"""Algorithm settings for policy-led, screened VLM intervention."""

from dataclasses import dataclass


@dataclass(frozen=True)
class SupervisionConfig:
    execution: str = "bounded"
    screen: bool = True
    confirm_windows: int = 2
    max_ahead: int = 1
    window_chunks: int | None = None
    max_interventions: int | None = None
    action_budget: int = 8
    plan_rounds: int | None = None
    learn: bool = False

    def validate(self, engine: str) -> None:
        if self.execution not in ("sync", "bounded"):
            raise ValueError("execution must be sync or bounded")
        if self.execution == "bounded" and engine not in ("qwen", "api"):
            raise ValueError("bounded supervision requires qwen or api; use sync for CLI agents")
        if type(self.screen) is not bool or type(self.learn) is not bool:
            raise ValueError("screen and learn must be booleans")
        for name in (
            "confirm_windows",
            "max_ahead",
            "action_budget",
            "window_chunks",
            "plan_rounds",
        ):
            value = getattr(self, name)
            if value is not None and (type(value) is not int or value <= 0):
                raise ValueError(f"{name} must be a positive integer")
        if self.confirm_windows not in (1, 2):
            raise ValueError("confirm_windows must be 1 or 2")
        # The montage holds at most three windows, including the one under review.
        if self.max_ahead > 2:
            raise ValueError("max_ahead must be 1 or 2 so every pending window remains visible")
        if self.max_interventions is not None and (
            type(self.max_interventions) is not int or self.max_interventions < 0
        ):
            raise ValueError("max_interventions must be a nonnegative integer")

    def environment(self, engine: str) -> dict[str, str]:
        self.validate(engine)
        values = {
            "ASYNC_SCREEN": "2" if self.execution == "bounded" else "0",
            "ASYNC_K": str(self.max_ahead),
            "SCREEN": str(int(self.screen)),
            "SCREEN_CONFIRM2": str(int(self.confirm_windows == 2)),
            "INTERVENE_BUDGET": str(self.action_budget),
            "LEARN": str(int(self.learn)),
            # Repair the present scene without simulator rewind.
            "ALLOW_RESET": "0",
            "MAX_RESETS": "0",
        }
        for field, variable in (
            ("window_chunks", "WINDOW"),
            ("max_interventions", "MAX_INTERVENTIONS"),
            ("plan_rounds", "PLAN_ROUNDS"),
        ):
            value = getattr(self, field)
            if value is not None:
                values[variable] = str(value)
        return values
