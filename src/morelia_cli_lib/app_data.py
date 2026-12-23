from dataclasses import dataclass
from enum import Enum, auto
from sys import stdout
from typing import Any, Callable, Generic, TypeVar, Union

from .morelina_types import BaseState, NodeType

type HookCallback = None


T = TypeVar("T")


class GlobalEventHook(Enum):
    """
    Built-in history events.

    BACK_HISTORY and FOWARD_HISTORY fire after a successful move. The two
    edge events fire when there is nowhere further to go.
    """

    BACK_HISTORY = auto()
    FOWARD_HISTORY = auto()
    LEFT_EDGE_OF_HISTORY = auto()
    RIGHT_EDGE_OF_HISTORY = auto()


class App:
    """Placeholder used only for type hints, to avoid a circular import."""

    pass


class AppState:
    """Data the app tracks: previous values, keyed by node name."""

    def __init__(self) -> None:
        self.prev_return_values: dict[str, PrevReturnValues] = {}


class AppInterface:
    """
    The part of App that callbacks can use, as ``args.app_interface``.

    The methods behave like those of the same name on App.
    """

    def __init__(self, app: App) -> None:
        self._app = app

    def add_node(
        self, name: str, _type: NodeType, prompt: Union[str, Callable[[BaseState], str]]
    ):
        """
        Add a node while running and return its NodeInterface.

        A MULTI_INPUT node needs its update callback before it is entered.
        A prompt function must be ``(args: CallbackArgs[State]) -> str``.
        """
        from .node_data import Node  # local: node_data imports this module

        return self._app.add_node(Node(name, _type, prompt))

    def add_input_hook(self, value: str, callback: HookCallback) -> None:
        """
        Add an input hook ``callback(args, value)``. See App.add_input_hook.
        """
        self._app.add_input_hook(value, callback)

    def modify_input_hook(self, value: str, callback: HookCallback) -> None:
        """Replace an input hook. See App.add_input_hook."""
        self._app.modify_input_hook(value, callback)

    def remove_input_hook(self, value: str) -> None:
        """Remove an input hook."""
        self._app.remove_input_hook(value)

    def node_exists(self, name: str) -> bool:
        """Return True if a node with this name is registered."""
        return self._app.node_exists(name)

    def output_value(self, value: str = "", end="\n") -> None:
        """Write value followed by end to standard output."""
        stdout.write(value + end)
        stdout.flush()

    def subscribe_event_hook(
        self,
        event_name: Union[str, GlobalEventHook],
        subject_name: str,
        func: HookCallback,
    ) -> None:
        """
        Subscribe ``func(args: CallbackArgs[State],
        value: Union[str, GlobalEventHook]) -> None`` to an event.
        """
        self._app.subscribe_event_hook(event_name, subject_name, func)

    def add_event_hook(self, name: str) -> None:
        """Create a custom event."""
        self._app.add_event_hook(name)

    def remove_event_hook(self, name: str) -> None:
        """Delete a custom event."""
        self._app.remove_event_hook(name)

    def modify_event_hook(
        self,
        event_name: Union[str, GlobalEventHook],
        subject_name: str,
        func: HookCallback,
    ) -> None:
        """Replace a subscriber. Same signature as subscribe_event_hook."""
        self._app.modify_event_hook(event_name, subject_name, func)

    def unsubscribe_event_hook(
        self, event_name: Union[str, GlobalEventHook], subject_name: str
    ) -> None:
        """Remove a subscriber."""
        self._app.unsubscribe_event_hook(event_name, subject_name)


class PrevReturnValues:
    """The parsed values one node has produced, oldest first."""

    def __init__(self) -> None:
        self.prev_values: list[Any] = []

    def add_value(self, value: Any) -> None:
        """Record a value."""
        self.prev_values.append(value)

    def get_latest_value(self) -> Any:
        """
        Return the most recent value.

        Raises:
            IndexError: No value has been recorded.
        """
        return self.prev_values[-1]


@dataclass
class CallbackArgs(Generic[T]):
    """
    The ``args`` passed to every callback.

    Annotate it with your state class, as in ``CallbackArgs[State]``.

    Attributes:
        state: The object returned by init.
        app_state: Previous values of each node.
        app_interface: Output, and node and hook management.
    """

    state: BaseState
    app_state: AppState
    app_interface: AppInterface
