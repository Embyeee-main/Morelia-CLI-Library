"""Behaviour tests for Morelia."""
import io
from typing import Any, Optional, Union, Unpack

import pytest

import morelia_cli_lib.app as app_module
import morelia_cli_lib.app_data as app_data_module
from morelia_cli_lib.app import App, LastNode, NextNode
from morelia_cli_lib.app_data import CallbackArgs, GlobalEventHook
from morelia_cli_lib.errors import (CallbackTypeMissmatchError, HookNotDefinedError,
                    HookTypeError, InvalidInputException, MoreliaException,
                    NodeDoesNotExistError)
from morelia_cli_lib.hooks import HookType
from morelia_cli_lib.morelina_types import BaseState, InvalidInput, NodeReturn, NodeType
from morelia_cli_lib.node_data import Node



# --------------------------------------------------------------------------
# Harness
# --------------------------------------------------------------------------

class Hang(BaseException):
    """The app kept reading after EOF. BaseException so nothing swallows it."""


class Feed:
    """Scripted input. An Exception class or instance in the script is raised."""

    def __init__(self, *lines):
        self.lines = list(lines)
        self.eofs = 0

    def add(self, *lines):
        self.lines.extend(lines)
        self.eofs = 0

    def readline(self):
        if self.lines:
            item = self.lines.pop(0)
            if isinstance(item, BaseException) or (
                isinstance(item, type) and issubclass(item, BaseException)
            ):
                raise item
            return item + "\n"
        self.eofs += 1
        if self.eofs > 20:
            raise Hang("app did not stop at EOF")
        return ""


class State(BaseState):
    def __init__(self) -> None:
        self.items = []


def init(**kwargs: Unpack[dict[str, Any]]) -> State:
    return State()


@pytest.fixture(autouse=True)
def out(monkeypatch):
    buf = io.StringIO()
    # Both modules bind stdout at import time, so capsys cannot see the output.
    monkeypatch.setattr(app_module, "stdout", buf)
    monkeypatch.setattr(app_data_module, "stdout", buf)
    return buf


def run(app):
    """Run to completion and return the exit code.

    Catches SystemExit so that only the dedicated tests depend on start()
    returning. Hang is tolerated because scripts that just run out of input
    are testing something other than EOF handling.
    """
    try:
        return app.start()
    except SystemExit as e:
        return e.code
    except Hang:
        return None


def go(args: CallbackArgs[State], value: Any) -> Union[str, NodeReturn]:
    """Exit callback: the typed line says where to go next."""
    commands = {
        "back": NodeReturn.LAST_NODE,
        "fwd": NodeReturn.NEXT_NODE,
        "stop": NodeReturn.QUIT,
    }
    return commands.get(value, value)


def back_hook(args: CallbackArgs[State], value: Any) -> None:
    raise LastNode()


def fwd_hook(args: CallbackArgs[State], value: Any) -> None:
    raise NextNode()


def single(app, name, default=None, exit_cb=go):
    node = app.add_node(Node(name, NodeType.SINGLE_INPUT, f"{name}> ", default))
    if exit_cb is not None:
        node.add_exit_callback(exit_cb)
    return node


def make(feed, names=("a", "b", "c", "d"), entry="a", **kwargs):
    app = App(init, entry, input_stream=feed, **kwargs)
    nodes = {n: single(app, n) for n in names}
    return app, nodes


def prompts(out):
    """Names of the nodes prompted, in order (one per line read)."""
    return [part.split()[-1] for part in out.getvalue().split("> ")[:-1]]


def values(app, name):
    return app._app_state.prev_return_values[name].prev_values


def until_done(args: CallbackArgs[State], value: Any) -> bool:
    """Update callback: True keeps collecting."""
    return value[-1] != "done"


def multi(app, name, default=None, seen=None):
    node = app.add_node(Node(name, NodeType.MULTI_INPUT, f"{name}> ", default))
    node.add_update_callback(until_done)
    if seen is not None:
        def capture(args: CallbackArgs[State], value: Any) -> Union[str, NodeReturn]:
            seen.append(list(value))
            return NodeReturn.QUIT
        node.add_exit_callback(capture)
    return node


# --------------------------------------------------------------------------
# Input and validation
# --------------------------------------------------------------------------

def test_parsed_value_is_stored():
    app, nodes = make(Feed("3"), names=("a",))
    nodes["a"].remove_exit_callback()

    def parse(args: CallbackArgs[State], value: str) -> int:
        return int(value)

    nodes["a"].add_input_callback(parse)
    run(app)
    assert values(app, "a") == [3]


def test_raw_string_stored_without_parser():
    app, _ = make(Feed("stop"), names=("a",))
    run(app)
    assert values(app, "a") == ["stop"]


@pytest.mark.parametrize("style", ["raise", "sentinel"])
def test_invalid_input_retries_forever(out, style):
    app, nodes = make(Feed(*["bad"] * 100, "stop"), names=("a",))

    def parse(args: CallbackArgs[State], value: str) -> str:
        if value == "bad":
            if style == "raise":
                raise InvalidInputException(value)
            return InvalidInput
        return value

    nodes["a"].add_input_callback(parse)
    run(app)
    assert values(app, "a") == ["stop"]
    assert out.getvalue().count("Input is invalid.") == 100


@pytest.mark.parametrize("word", ["q", "quit"])
def test_quit_words_never_reach_the_parser(word):
    seen = []
    app, nodes = make(Feed(word), names=("a",))

    def parse(args: CallbackArgs[State], value: str) -> str:
        seen.append(value)
        return value

    nodes["a"].add_input_callback(parse)
    assert run(app) == 0
    assert seen == []


def test_enter_runs_once_across_hooks_and_bad_input():
    entered = []
    app, nodes = make(Feed("noop", "bad", "stop"), names=("a",))

    def enter(args: CallbackArgs[State]) -> None:
        entered.append("a")

    def parse(args: CallbackArgs[State], value: str) -> str:
        return InvalidInput if value == "bad" else value

    def noop(args: CallbackArgs[State], value: Any) -> None:
        pass

    nodes["a"].add_enter_callback(enter)
    nodes["a"].add_input_callback(parse)
    app.add_input_hook("noop", noop)
    run(app)
    assert entered == ["a"]


# --------------------------------------------------------------------------
# Default next node
# --------------------------------------------------------------------------

def test_default_next_node_without_exit_callback(out):
    app = App(init, "a", input_stream=Feed("x", "stop"))
    single(app, "a", default="b", exit_cb=None)
    single(app, "b")
    run(app)
    assert prompts(out) == ["a", "b"]


def test_exit_returning_none_uses_default(out):
    def nothing(args: CallbackArgs[State], value: Any) -> Union[str, NodeReturn]:
        return None

    app = App(init, "a", input_stream=Feed("x", "stop"))
    single(app, "a", default="b", exit_cb=nothing)
    single(app, "b")
    run(app)
    assert prompts(out) == ["a", "b"]


def test_no_input_node_uses_default(out):
    app = App(init, "n", input_stream=Feed("stop"))
    app.add_node(Node("n", NodeType.NO_INPUT, None, "a"))
    single(app, "a")
    run(app)
    assert prompts(out) == ["a"]


# --------------------------------------------------------------------------
# History
# --------------------------------------------------------------------------

def test_back_and_forward(out):
    app, _ = make(Feed("b", "c", "back", "back", "fwd", "stop"))
    run(app)
    assert prompts(out) == ["a", "b", "c", "b", "a", "b"]


def test_jump_drops_only_forward_history(out):
    app, _ = make(Feed("b", "c", "back", "d", "back", "stop"))
    run(app)
    assert prompts(out) == ["a", "b", "c", "b", "d", "b"]


def test_input_hooks_navigate_both_ways(out):
    app, _ = make(Feed("b", "<", ">", "stop"))
    app.add_input_hook("<", back_hook)
    app.add_input_hook(">", fwd_hook)
    run(app)
    assert prompts(out) == ["a", "b", "a", "b"]


@pytest.mark.parametrize("command", ["back", "fwd"])
def test_history_edge_reprompts(out, command):
    app, _ = make(Feed(command, "stop"))
    run(app)
    assert prompts(out) == ["a", "a"]
    assert "of history." in out.getvalue()


@pytest.mark.parametrize("command, event", [
    ("back", GlobalEventHook.LEFT_EDGE_OF_HISTORY),
    ("fwd", GlobalEventHook.RIGHT_EDGE_OF_HISTORY),
])
def test_edge_hook_gets_callback_args(command, event):
    got = []
    app, _ = make(Feed(command, "stop"))

    def hook(args: CallbackArgs[BaseState], value: Union[str, GlobalEventHook]):
        got.append((type(args), value))

    app.subscribe_event_hook(event, "spy", hook)
    run(app)
    assert got == [(CallbackArgs, event)]


def test_move_hooks_fire_after_each_successful_move():
    moves = []
    app, _ = make(Feed("b", "back", "fwd", "stop"))

    def hook(args: CallbackArgs[BaseState], value: Union[str, GlobalEventHook]):
        moves.append((value, app.get_current_node()))

    app.subscribe_event_hook(GlobalEventHook.BACK_HISTORY, "spy", hook)
    app.subscribe_event_hook(GlobalEventHook.FOWARD_HISTORY, "spy", hook)
    run(app)
    assert moves == [
        (GlobalEventHook.BACK_HISTORY, "a"),
        (GlobalEventHook.FOWARD_HISTORY, "b"),
    ]


def test_enter_reruns_when_returning_to_a_node():
    entered = []
    app, nodes = make(Feed("b", "back", "fwd", "stop"))

    def recorder(name):
        def enter(args: CallbackArgs[State]) -> None:
            entered.append(name)
        return enter

    for name in ("a", "b"):
        nodes[name].add_enter_callback(recorder(name))
    run(app)
    assert entered == ["a", "b", "a", "b"]


def test_enter_does_not_rerun_at_history_edge():
    entered = []
    app, nodes = make(Feed("back", "stop"))

    def enter(args: CallbackArgs[State]) -> None:
        entered.append("a")

    nodes["a"].add_enter_callback(enter)
    run(app)
    assert entered == ["a"]


# --------------------------------------------------------------------------
# Multi-input nodes
# --------------------------------------------------------------------------

def test_update_true_keeps_collecting(out):
    app = App(init, "m", input_stream=Feed("1", "2", "done"))
    multi(app, "m")
    run(app)
    assert prompts(out) == ["m", "m", "m"]
    assert values(app, "m") == ["1", "2", "done"]


def test_multi_exit_gets_all_values():
    seen = []
    app = App(init, "m", input_stream=Feed("1", "2", "done"))
    multi(app, "m", seen=seen)
    run(app)
    assert seen == [["1", "2", "done"]]


def test_multi_enter_runs_once():
    entered = []
    app = App(init, "m", input_stream=Feed("1", "2", "done"))

    def enter(args: CallbackArgs[State]) -> None:
        entered.append("m")

    multi(app, "m").add_enter_callback(enter)
    run(app)
    assert entered == ["m"]


def test_multi_values_restored_after_navigating_away():
    seen = []
    app = App(init, "a", input_stream=Feed("m", "1", "<", "fwd", "2", "done"))
    single(app, "a")
    multi(app, "m", seen=seen)
    app.add_input_hook("<", back_hook)
    run(app)
    assert seen == [["1", "2", "done"]]


def test_missing_update_callback_fails_at_start():
    feed = Feed("x", "stop")
    app = App(init, "a", input_stream=feed)
    single(app, "a")
    app.add_node(Node("m", NodeType.MULTI_INPUT, "m> "))  # not the entry node
    with pytest.raises(MoreliaException):
        run(app)
    assert feed.lines == ["x", "stop"], "must fail before reading input"


def test_missing_update_callback_on_runtime_node():
    app = App(init, "a", input_stream=Feed("m", "1", "2"))
    single(app, "a")

    def add(args: CallbackArgs[State]) -> None:
        app.add_node(Node("m", NodeType.MULTI_INPUT, "m> "))

    app._node_hooks["a"]["enter"] = add  # "m" appears only once running
    with pytest.raises(MoreliaException):
        run(app)


# --------------------------------------------------------------------------
# Removing nodes
# --------------------------------------------------------------------------

def test_running_node_finishes_after_removing_itself(out):
    app = App(init, "a", input_stream=Feed("b", "go", "c", "back", "stop"))
    single(app, "a")
    b = single(app, "b", exit_cb=None)
    single(app, "c")

    def parse(args: CallbackArgs[State], value: str) -> str:
        if value == "go":
            b.remove_node()
            return InvalidInput  # it must still be able to re-prompt
        return value

    b.add_input_callback(parse)
    b.add_exit_callback(go)
    run(app)
    assert prompts(out) == ["a", "b", "b", "c", "a"]
    assert not app.node_exists("b")


def test_removed_node_leaves_history_and_values(out):
    app, nodes = make(Feed("b", "c", "drop", "d", "back", "back", "stop"))

    def drop(args: CallbackArgs[State], value: Any) -> None:
        nodes["b"].remove_node()

    app.add_input_hook("drop", drop)
    run(app)
    assert prompts(out) == ["a", "b", "c", "c", "d", "c", "a"]
    assert not app.node_exists("b")
    assert "b" not in app._app_state.prev_return_values
    assert values(app, "a") == ["b", "stop"]


@pytest.mark.parametrize("how", ["exit_return", "default"])
def test_pointing_at_removed_node_raises(how):
    app = App(init, "a", input_stream=Feed("b"))
    single(app, "a", default="b", exit_cb=go if how == "exit_return" else None)
    single(app, "b").remove_node()
    with pytest.raises(NodeDoesNotExistError, match="Node b "):
        run(app)


# --------------------------------------------------------------------------
# Ending the app
# --------------------------------------------------------------------------

ENDINGS = {
    "q": ("q", 0),
    "quit": ("quit", 0),
    "node_return_quit": ("stop", 0),
    "keyboard_interrupt": (KeyboardInterrupt, 130),
}


def ending_app(line, calls):
    def on_exit(args: CallbackArgs[State]) -> None:
        calls.append("exit")

    app, _ = make(Feed(line), names=("a",), exit_=on_exit)
    return app


@pytest.mark.parametrize("line", [v[0] for v in ENDINGS.values()], ids=ENDINGS)
def test_exit_callback_runs_on_every_ending(line):
    calls = []
    run(ending_app(line, calls))
    assert calls == ["exit"]


@pytest.mark.parametrize("line, code", ENDINGS.values(), ids=ENDINGS)
def test_start_returns_code(line, code):
    assert ending_app(line, []).start() == code


def test_no_next_node_ends_and_runs_exit():
    calls = []

    def on_exit(args: CallbackArgs[State]) -> None:
        calls.append("exit")

    app = App(init, "a", exit_=on_exit, input_stream=Feed("x"))
    single(app, "a", exit_cb=None)
    assert run(app) == 0
    assert calls == ["exit"]


def test_eof_quits_and_runs_exit():
    calls = []

    def on_exit(args: CallbackArgs[State]) -> None:
        calls.append("exit")

    app = App(init, "a", exit_=on_exit, input_stream=Feed())
    single(app, "a", default="a", exit_cb=None)
    try:
        code = app.start()
    except SystemExit as e:
        code = e.code
    assert code == 0
    assert calls == ["exit"]


def test_callback_exception_runs_exit_then_propagates():
    calls = []

    def on_exit(args: CallbackArgs[State]) -> None:
        calls.append("exit")

    def boom(args: CallbackArgs[State], value: str) -> str:
        raise RuntimeError("boom")

    app, nodes = make(Feed("x"), names=("a",), exit_=on_exit)
    nodes["a"].add_input_callback(boom)
    with pytest.raises(RuntimeError, match="boom"):
        run(app)
    assert calls == ["exit"]


def test_exception_from_exit_callback_propagates():
    def on_exit(args: CallbackArgs[State]) -> None:
        raise RuntimeError("exit failed")

    app, _ = make(Feed("q"), names=("a",), exit_=on_exit)
    with pytest.raises(RuntimeError, match="exit failed"):
        run(app)


def test_second_start_begins_fresh(out):
    feed = Feed("b", "stop")
    app, _ = make(feed)
    run(app)
    app._state.items.append("leftover")
    out.seek(0)
    out.truncate()
    feed.add("back", "stop")
    run(app)
    assert prompts(out)[0] == "a"
    assert values(app, "b") == []
    assert app._state.items == []


# --------------------------------------------------------------------------
# Public API
# --------------------------------------------------------------------------

def test_custom_event_hook_notifies_subscribers():
    got = []
    app, _ = make(Feed(), names=("a",))

    def hook(args: CallbackArgs[BaseState], value: Union[str, GlobalEventHook]):
        got.append(value)

    app.add_event_hook("saved")
    app.subscribe_event_hook("saved", "spy", hook)
    app.notify_event_hook("saved")
    assert got == ["saved"]


def test_event_hook_annotated_none_is_accepted():
    app, _ = make(Feed(), names=("a",))

    def hook(args: CallbackArgs[BaseState], value: Union[str, GlobalEventHook]) -> None:
        pass

    app.add_event_hook("saved")
    app.subscribe_event_hook("saved", "spy", hook)


def test_app_interface_event_hooks():
    app, _ = make(Feed(), names=("a",))
    app._app_interface.add_event_hook("saved")
    app._app_interface.remove_event_hook("saved")


def test_app_interface_add_node():
    app, _ = make(Feed(), names=("a",))
    app._app_interface.add_node("z", NodeType.SINGLE_INPUT, "z> ")
    assert app.node_exists("z")


def test_modify_node_keeps_custom_invalid_message():
    app = App(init, "a")
    node = Node("a", NodeType.SINGLE_INPUT, "a> ", default_on_invalid="Nope.")
    app.add_node(node).modify_node(default_next_node="a")
    assert node.default_on_invalid == "Nope."


def test_modify_node_accepts_string_prompt():
    app = App(init, "a")
    node = Node("a", NodeType.SINGLE_INPUT, "a> ")
    app.add_node(node).modify_node(prompt="new> ")
    assert node.prompt == "new> "


def test_reset_hooks_keeps_node_type_slots():
    app, nodes = make(Feed(), names=("a",))
    nodes["a"].modify_node(reset_hooks=True)

    def parse(args: CallbackArgs[State], value: str) -> str:
        return value

    nodes["a"].add_input_callback(parse)
    assert nodes["a"].hook_defined(HookType.INPUT)


def test_event_hook_accepts_state_subclass():
    app, _ = make(Feed(), names=("a",))

    def hook(args: CallbackArgs[State], value: Union[str, GlobalEventHook]):
        pass

    app.add_event_hook("saved")
    app.subscribe_event_hook("saved", "spy", hook)


# --------------------------------------------------------------------------
# Regressions found while fixing
# --------------------------------------------------------------------------

def test_parser_may_return_none():
    got = []
    app = App(init, "a", input_stream=Feed("x"))
    node = single(app, "a", exit_cb=None)

    def parse(args: CallbackArgs[State], value: str) -> None:
        return None

    def done(args: CallbackArgs[State], value: Any) -> Union[str, NodeReturn]:
        got.append(value)
        return NodeReturn.QUIT

    node.add_input_callback(parse)
    node.add_exit_callback(done)
    run(app)
    assert got == [None]


def _exit_str_or_return(args: CallbackArgs[State], value: Any) -> str | NodeReturn:
    return NodeReturn.QUIT


def _exit_optional(args: CallbackArgs[State], value: Any) -> Optional[str]:
    return None


def _exit_none(args: CallbackArgs[State], value: Any) -> None:
    return None


@pytest.mark.parametrize("callback", [_exit_str_or_return, _exit_optional, _exit_none])
def test_exit_return_annotations(callback):
    app = App(init, "a", input_stream=Feed("x"))
    single(app, "a", exit_cb=callback)
    assert run(app) == 0


def test_string_annotations_are_resolved():
    def enter(args: "CallbackArgs[State]") -> "None":
        pass

    app, nodes = make(Feed(), names=("a",))
    nodes["a"].add_enter_callback(enter)


def test_init_may_return_indirect_subclass():
    class Child(State):
        pass

    def child_init(**kwargs: Unpack[dict[str, Any]]) -> Child:
        return Child()

    App(child_init, "a")


def test_modify_missing_callback_raises_not_defined():
    def enter(args: CallbackArgs[State]) -> None:
        pass

    _, nodes = make(Feed(), names=("a",))
    with pytest.raises(HookNotDefinedError):
        nodes["a"].modify_enter_callback(enter)


def test_rejected_replacement_keeps_old_callback():
    _, nodes = make(Feed(), names=("a",))

    def wrong(args: CallbackArgs[State]) -> None:
        pass

    with pytest.raises(CallbackTypeMissmatchError):
        nodes["a"].modify_exit_callback(wrong)
    assert nodes["a"].hook_defined(HookType.EXIT)


def test_wrong_hook_type_for_node():
    _, nodes = make(Feed(), names=("a",))
    with pytest.raises(HookTypeError):
        nodes["a"].remove_update_callback()

    def prompt(args: CallbackArgs[State]) -> str:
        return ""

    app = App(init, "m")
    node = app.add_node(Node("m", NodeType.MULTI_INPUT, "m> "))
    with pytest.raises(HookTypeError):
        node.add_callback(prompt, HookType.PROMPT)


def test_changing_node_type_adds_hook_slots():
    app = App(init, "a")
    node = app.add_node(Node("a", NodeType.NO_INPUT, None))
    node.modify_node(_type=NodeType.SINGLE_INPUT)

    def parse(args: CallbackArgs[State], value: str) -> str:
        return value

    node.add_input_callback(parse)


def test_removed_node_interface_raises():
    _, nodes = make(Feed(), names=("a", "b"))
    nodes["b"].remove_node()
    with pytest.raises(NodeDoesNotExistError):
        nodes["b"].hook_defined(HookType.EXIT)


def test_subscribing_during_notify():
    app, _ = make(Feed(), names=("a",))

    def late(args: CallbackArgs[BaseState], value: Union[str, GlobalEventHook]):
        pass

    def first(args: CallbackArgs[BaseState], value: Union[str, GlobalEventHook]):
        args.app_interface.subscribe_event_hook(value, "late", late)

    app.add_event_hook("saved")
    app.subscribe_event_hook("saved", "first", first)
    app.notify_event_hook("saved")


def test_removed_running_node_is_gone_after_navigating_away(out):
    app, nodes = make(Feed("b", "drop", "<", "fwd", "stop"))

    def drop(args: CallbackArgs[State], value: Any) -> None:
        nodes["b"].remove_node()

    app.add_input_hook("drop", drop)
    app.add_input_hook("<", back_hook)
    run(app)
    assert not app.node_exists("b")
    assert prompts(out) == ["a", "b", "b", "a", "a"]


def test_app_interface_add_node_returns_interface():
    app, _ = make(Feed(), names=("a",))
    node = app._app_interface.add_node("z", NodeType.SINGLE_INPUT, "z> ")
    assert node is not None


def test_input_node_without_prompt(out):
    app = App(init, "a", input_stream=Feed("x"))
    app.add_node(Node("a", NodeType.SINGLE_INPUT, None))
    assert run(app) == 0
    assert out.getvalue() == ""
