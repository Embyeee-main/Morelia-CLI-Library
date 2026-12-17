"""from dataclasses import dataclass
from typing import Any, Union, Unpack

from app import App
from data import (AppInterface, AppState, BaseState, CallbackArgs,
                  HookCallback, HookType, NodeReturn, NodeType)


@dataclass
class State(BaseState):
    test: int


def init(**kwargs: Unpack[dict[str, Any]]) -> State:
    return State(1)


def update(args: CallbackArgs) -> bool:
    print(args.state.test)
    return True


def exit_(args: CallbackArgs) -> None:
    print("exit")


app = App(init, "test_node", update, exit_)

test_node = app.add_node(
    "test_node", NodeType.SINGLE_INPUT, "type anything...", "test_node2")

test_node2 = app.add_node(
    "test_node2", NodeType.SINGLE_INPUT, "type anything...")

app.start()"""
