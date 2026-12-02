"""Public code-session primitive proxy; transport is injected by the cell kernel."""


class Robot:
    def __init__(self, invoke):
        self.invoke = invoke

    def get_instruction(self):
        return self.invoke("get_instruction", (), {})

    def get_observation(self):
        return self.invoke("get_observation", (), {})

    def step(self, action):
        return self.invoke("step", (action,), {})

    def reset(self):
        return self.invoke("reset", (), {})
