"""In-process service adapters for owned runtime resources."""

import threading
from copy import deepcopy

from robouse_rsi.core.ports import EnvironmentCodec
from robouse_rsi.core.services import BaseAdapter


class ObjectAdapter(BaseAdapter):
    """Register explicit in-process operations, without dynamic method exposure."""

    def __init__(
        self, handlers, *, exclusive=False, read_operations=(), close=None, thread_bound=False
    ):
        self.handlers = dict(handlers)
        self.operations = frozenset(handlers)
        self.exclusive = exclusive
        self.read_operations = frozenset(read_operations)
        if self.read_operations - self.operations:
            raise ValueError("read_operations must be declared operations")
        self._close = close
        self.thread_id = threading.get_ident() if thread_bound else None

    def call(self, operation, payload, options, context):
        if self.thread_id is not None and threading.get_ident() != self.thread_id:
            raise RuntimeError("simulator calls must stay on the thread that created the adapter")
        return self.handlers[operation](payload, **options)

    def close(self):
        if self._close:
            self._close()


class EnvironmentAdapter(ObjectAdapter):
    """Normalize an already-created official environment using its existing codec.

    Creation/reset task settings stay with the benchmark owner. This service
    prevents model roles from accessing privileged lifecycle operations by default.
    """

    def __init__(self, environment, codec: EnvironmentCodec, *, owns_environment=False):
        super().__init__(
            {
                "reset": lambda payload: codec.reset(environment, **(payload or {})),
                "observe": lambda _: deepcopy(codec.observe(environment)),
                "execute": lambda action: codec.execute(environment, action),
                "episode_done": lambda _: codec.episode_done(environment),
                "result": lambda _: codec.result(environment),
                "action_schema": lambda _: codec.action_schema(environment),
            },
            exclusive=True,
            read_operations={"observe", "episode_done", "result", "action_schema"},
            close=environment.close if owns_environment else None,
            thread_bound=True,
        )
