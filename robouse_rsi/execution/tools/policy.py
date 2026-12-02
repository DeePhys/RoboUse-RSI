"""Policy continuation through the existing environment-service boundary."""

from robouse_rsi.execution.tools.api import ModelAPI


class PolicyTools:
    def __init__(self, api: ModelAPI) -> None:
        self._api = api

    def resume(self, num_chunks: int = 2) -> dict:
        """Run closed-loop chunks using the service's instruction, seeds and budget.

        The legacy RPC is named ``call_cosmos`` for every configured policy family. A pi0.5
        or RoboTwin result need not include imagined frames.
        """
        return self._api.resume_policy(num_chunks)
