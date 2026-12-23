from dataclasses import dataclass
from enum import Enum, auto
from sys import stdout
from typing import Any, Callable, Generic, TypeVar, Union

from .morelina_types import BaseState, NodeType

type HookCallback = None


T = TypeVar("T")


class GlobalEventHook(Enum):
    BACK_HISTORY = auto()
    FOWARD_HISTORY = auto()
    LEFT_EDGE_OF_HISTORY = auto()
    RIGHT_EDGE_OF_HISTORY = auto()


class App:
    pass


class AppState:
    def __init__(self) -> None:
        self.prev_return_values: dict[str, PrevReturnValues] = {}


class AppInterface:
    def __init__(self, app: App) -> None:
        self._app = app

    def add_node(
        self, name: str, _type: NodeType, prompt: Union[str, Callable[[BaseState], str]]
    ):
        from .node_data import Node  # local: node_data imports this module

        return self._app.add_node(Node(name, _type, prompt))

    def add_input_hook(self, value: str, callback: HookCallback) -> None:
        self._app.add_input_hook(value, callback)

    def modify_input_hook(self, value: str, callback: HookCallback) -> None:
        self._app.modify_input_hook(value, callback)

    def remove_input_hook(self, value: str) -> None:
        self._app.remove_input_hook(value)

    def node_exists(self, name: str) -> bool:
        return self._app.node_exists(name)

    def output_value(self, value: str, end="\n") -> None:
        stdout.write(value + end)
        stdout.flush()

    def subscribe_event_hook(
        self,
        event_name: Union[str, GlobalEventHook],
        subject_name: str,
        func: HookCallback,
    ) -> None:
        self._app.subscribe_event_hook(event_name, subject_name, func)

    def add_event_hook(self, name: str) -> None:
        self._app.add_event_hook(name)

    def remove_event_hook(self, name: str) -> None:
        self._app.remove_event_hook(name)

    def modify_event_hook(
        self,
        event_name: Union[str, GlobalEventHook],
        subject_name: str,
        func: HookCallback,
    ) -> None:
        self._app.modify_event_hook(event_name, subject_name, func)

    def unsubscribe_event_hook(
        self, event_name: Union[str, GlobalEventHook], subject_name: str
    ) -> None:
        self._app.unsubscribe_event_hook(event_name, subject_name)


class PrevReturnValues:
    def __init__(self) -> None:
        self.prev_values: list[Any] = []

    def add_value(self, value: Any) -> None:
        self.prev_values.append(value)

    def get_latest_value(self) -> Any:
        return self.prev_values[-1]


@dataclass
class CallbackArgs(Generic[T]):
    state: BaseState
    app_state: AppState
    app_interface: AppInterface
