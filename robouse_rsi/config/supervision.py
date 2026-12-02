from collections.abc import Mapping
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


# See the sections on reproducing paper results and configuration in Spotter README_zh.md at
# e90090cbbd625d27f140b771cf72dfe0110b4a9d. The six ablations were reported
# on RoboCasa; RoboTwin uses that release's separate family defaults.
SPOTTER_PRESETS = (
    "qwen-short",
    "qwen-full",
    "qwen-one-shot",
    "gpt-screen",
    "gpt-no-screen",
    "gpt-one-shot",
)


@dataclass(frozen=True)
class SpotterPreset:
    """Resolved original experiment condition for the existing supervisor."""

    name: str
    family: str
    engine: str
    model: str
    one_shot: bool
    supervision: SupervisionConfig
    telemetry_chunks: int
    keep_turns: int
    compact_at: int

    def environment(self) -> dict[str, str]:
        values = {
            **self.supervision.environment(self.engine),
            "ROBOUSE_RSI_SPOTTER_PRESET": self.name,
            "FAMILY_OVERRIDE": self.family,
            "ENGINE": self.engine,
            "MODEL": self.model,
            "TEL_CHUNKS": str(self.telemetry_chunks),
            "QWEN_KEEP_TURNS": str(self.keep_turns),
            "COMPACT_AT": str(self.compact_at),
            "STEP_BUDGET_SCALE": "1.8",
            "FEWSHOT": str(int(self.one_shot)),
        }
        if self.family == "robotwin":
            values["RT_TEL_CHUNKS"] = str(self.telemetry_chunks)
        if self.engine == "qwen":
            # The release enables repair thinking by default; its paper did not.
            values["QWEN_REPAIR_THINK"] = "0"
        if self.one_shot:
            values.update(FEWSHOT_STRICT="1", FEWSHOT_ALLOW_MISSING="0")
        return values

    def validate_environment(
        self, environment: Mapping[str, str], *, require_all: bool = False
    ) -> None:
        """Reject algorithm overrides that would silently change the named condition.

        Missing values are allowed before application. Model endpoints, credentials,
        simulator paths and example-bank locations remain machine configuration.
        """
        conflicts = [
            key
            for key, value in self.environment().items()
            if (require_all or key in environment) and environment.get(key) != value
        ]
        if conflicts:
            raise ValueError(
                f"Spotter preset {self.name!r} conflicts with environment variables: "
                + ", ".join(conflicts)
                + "; unset these variables or omit --preset for a custom experiment"
            )


def spotter_preset(name: str, family: str) -> SpotterPreset:
    """Resolve a condition without importing models or changing runtime structure."""
    if name not in SPOTTER_PRESETS:
        raise ValueError(
            f"unknown Spotter preset {name!r}; choose from {', '.join(SPOTTER_PRESETS)}"
        )
    if family not in ("pi05", "cosmos", "robotwin"):
        raise ValueError("Spotter paper presets require pi05, cosmos or robotwin")
    short = name == "qwen-short"
    robotwin = family == "robotwin"
    engine = "qwen" if name.startswith("qwen-") else "api"
    if short:
        max_interventions = 3
        telemetry_chunks = 3
        keep_turns = 3
        compact_at = 22000
    else:
        max_interventions = 5 if robotwin else 8
        telemetry_chunks = 40 if family == "cosmos" else 10
        keep_turns = 10 if robotwin else 20
        compact_at = 40000 if robotwin else 110000
    return SpotterPreset(
        name=name,
        family=family,
        engine=engine,
        model="qwen38" if engine == "qwen" else "gpt-6-astra",
        one_shot=name.endswith("one-shot"),
        supervision=SupervisionConfig(
            execution="sync",
            screen=name != "gpt-no-screen",
            confirm_windows=1 if short else 2,
            window_chunks=2 if short or family != "pi05" else 1,
            max_interventions=max_interventions,
            plan_rounds=3 if robotwin else 5,
        ),
        telemetry_chunks=telemetry_chunks,
        keep_turns=keep_turns,
        compact_at=compact_at,
    )
