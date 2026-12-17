"""Tests for Morelia. xfail(strict=True) marks known bugs."""
import io
import sys
from pathlib import Path
from typing import Any, Union, Unpack

import pytest

_HERE = Path(__file__).resolve().parent
for _path in (_HERE / "src" / "morelia_cli_lib",
              _HERE.parent / "src" / "morelia_cli_lib", _HERE):
    if (_path / "app.py").exists():
        sys.path.insert(0, str(_path))
        break

import app as app_module
from app import App, Quit
from data import AppInterface, BaseState, CallbackArgs, HookType, NodeReturn, NodeType
from errors import (CallbackTypeMissmatchError, HookDefinedError,
                    HookNotDefinedError, NodeDoesNotExistError, NodeExistsError)

SINGLE, MULTI, NONE = NodeType.SINGLE_INPUT, NodeType.MULTI_INPUT, NodeType.NO_INPUT


def bug(reason):
    return pytest.mark.xfail(strict=True, reason=reason)


class State(BaseState):
    def __init__(self, data):
        self.data = data


def init(**kwargs: Unpack[dict[str, Any]]) -> State:
    return State(kwargs)


def on_update(args: CallbackArgs) -> bool:
    return True


def on_exit(args: CallbackArgs) -> None:
    pass


def enter(args: CallbackArgs) -> None:
    pass


class Script:
    """Input stream that fails, instead of hanging, if read repeatedly after EOF."""

    def __init__(self, *lines):
        self.lines = [line + "\n" for line in lines]
        self.eof_reads = 0

    def readline(self):
        if self.lines:
            return self.lines.pop(0)
        self.eof_reads += 1
        assert self.eof_reads < 5, "app kept reading after end of input"
        return ""


@pytest.fixture(autouse=True)
def output(monkeypatch):
    buffer = io.StringIO()
    monkeypatch.setattr(app_module, "stdout", buffer)
    return buffer


def make_app(*lines, entry="a", update=on_update, exit_=on_exit, **kwargs):
    return App(init, entry, update, exit_, Script(*lines), **kwargs)


def run(app):
    with pytest.raises(SystemExit) as info:
        app.start()
    assert info.value.code == 0


def add_exit(node, func):
    def hook(args: CallbackArgs, value: Any) -> Union[str, NodeReturn]:
        return func(args, value)
    node.add_callback(hook, HookType.EXIT)


def walk(names, moves):
    """Each exit takes the next move. Returns the names of the nodes visited."""
    app = make_app(*["x"] * (len(moves) + 1))
    visited, remaining = [], iter(moves)

    def move(args, value):
        try:
            return next(remaining)
        except StopIteration:
            raise Quit(0)

    for name in names:
        node = app.add_node(name, SINGLE, "")

        def make_enter(name):
            def hook(args: CallbackArgs) -> None:
                visited.append(name)
            return hook

        node.add_callback(make_enter(name), HookType.ENTER)
        add_exit(node, move)
    run(app)
    return visited


# --- setup ---------------------------------------------------------------

def test_init_receives_kwargs():
    assert make_app(user="sam")._state.data == {"user": "sam"}


def test_init_with_wrong_signature_is_rejected():
    def bad(value: int) -> State:
        return State({})
    with pytest.raises(CallbackTypeMissmatchError):
        App(bad, "a", on_update, on_exit)


def test_update_and_exit_are_optional():
    App(init, "a", input_stream=Script())


def test_missing_entry_node():
    with pytest.raises(NodeDoesNotExistError):
        make_app().start()


# --- nodes ---------------------------------------------------------------

def test_duplicate_node():
    app = make_app()
    app.add_node("a", SINGLE, "")
    with pytest.raises(NodeExistsError):
        app.add_node("a", SINGLE, "")


@pytest.mark.parametrize("call", [
    lambda app: app.remove_node("zz"),
    lambda app: app.modify_node("zz", SINGLE, ""),
])
def test_missing_node_operations(call):
    with pytest.raises(NodeDoesNotExistError):
        call(make_app())


def test_remove_node():
    app = make_app()
    app.add_node("a", SINGLE, "")
    app.remove_node("a")
    assert not app.node_exists("a")


def test_removed_name_can_be_reused():
    app = make_app()
    app.add_node("a", SINGLE, "")
    app._app_state.prev_return_values["a"].add_value("old")
    app.remove_node("a")
    app.add_node("a", SINGLE, "")
    assert app._app_state.prev_return_values["a"].prev_values == []


@bug("AppInterface passes reset_hooks as default_next_node")
def test_interface_modify_node_resets_hooks():
    app = make_app()
    node = app.add_node("a", SINGLE, "")
    node.add_callback(enter, HookType.ENTER)
    AppInterface(app).modify_node("a", SINGLE, "new", reset_hooks=True)
    assert app._hooks["a"]["enter"] is None


# --- hook management -----------------------------------------------------

def test_duplicate_hook():
    node = make_app().add_node("a", SINGLE, "")
    node.add_callback(enter, HookType.ENTER)
    with pytest.raises(HookDefinedError):
        node.add_callback(enter, HookType.ENTER)


def test_hook_defined():
    node = make_app().add_node("a", SINGLE, "")
    assert not node.hook_defined(HookType.ENTER)
    node.add_callback(enter, HookType.ENTER)
    assert node.hook_defined(HookType.ENTER)


def test_remove_callback():
    app = make_app("q")
    node = app.add_node("a", SINGLE, "")
    node.add_callback(enter, HookType.ENTER)
    node.remove_callback(HookType.ENTER)
    node.add_callback(enter, HookType.ENTER)
    node.remove_callback(HookType.ENTER)
    run(app)


def test_remove_missing_callback():
    node = make_app().add_node("a", SINGLE, "")
    with pytest.raises(HookNotDefinedError):
        node.remove_callback(HookType.ENTER)


def test_modify_callback():
    app = make_app()
    node = app.add_node("a", SINGLE, "")
    node.add_callback(enter, HookType.ENTER)

    def replacement(args: CallbackArgs) -> None:
        pass

    node.modify_callback(replacement, HookType.ENTER)
    assert app._hooks["a"]["enter"] is replacement


# --- navigation ----------------------------------------------------------

def test_named_nodes():
    assert walk("abc", ["b", "c"]) == ["a", "b", "c"]


def test_back_then_forward():
    moves = ["b", "c", NodeReturn.LAST_NODE, NodeReturn.NEXT_NODE]
    assert walk("abc", moves) == ["a", "b", "c", "b", "c"]


def test_back_to_entry():
    assert walk("ab", ["b", NodeReturn.LAST_NODE]) == ["a", "b", "a"]


def test_back_at_entry_stays():
    moves = ["b", NodeReturn.LAST_NODE, NodeReturn.LAST_NODE]
    assert walk("ab", moves) == ["a", "b", "a", "a"]


@bug("")
def test_jump_discards_forward_history():
    moves = ["b", "c", "d", NodeReturn.LAST_NODE, NodeReturn.LAST_NODE,
             "e", NodeReturn.LAST_NODE]
    assert walk("abcde", moves) == list("abcdcbeb")


def test_unknown_next_node():
    with pytest.raises(NodeDoesNotExistError):
        walk("a", ["zz"])


@pytest.mark.parametrize("node_type", [
    SINGLE,
    pytest.param(NONE, marks=bug("NO_INPUT ignores default_next_node")),
])
def test_default_next_node(node_type):
    app = make_app("x", "q")
    app.add_node("a", node_type, "", default_next_node="b")
    app.add_node("b", SINGLE, "")
    run(app)
    assert app.get_current_node() == "b"


@pytest.mark.parametrize("node_type", [
    SINGLE,
    pytest.param(NONE, marks=bug("NO_INPUT without exit hook raises")),
])
def test_no_next_node_quits(node_type):
    app = make_app("x")
    app.add_node("a", node_type, "")
    run(app)


@bug("an exit hook returning None raises instead of using the default")
def test_exit_returning_none_uses_default():
    app = make_app("x", "q")
    add_exit(app.add_node("a", SINGLE, "", "b"), lambda args, value: None)
    app.add_node("b", SINGLE, "")
    run(app)
    assert app.get_current_node() == "b"


# --- input ---------------------------------------------------------------

def test_single_value_is_stored():
    app = make_app("hello", "q")
    app.add_node("a", SINGLE, "> ", "b")
    app.add_node("b", SINGLE, "")
    run(app)
    assert app._app_state.prev_return_values["a"].get_latest_value() == "hello"


@bug("INPUT signature check rejects ordinary return types, and calls use state=")
def test_input_hook_parses_and_reprompts():
    app = make_app("no", "42", "q")
    node = app.add_node("a", SINGLE, "> ", "b")
    app.add_node("b", SINGLE, "")
    invalid = []

    def parse(args: CallbackArgs, value: str) -> int:
        return int(value) if value.isdigit() else NodeReturn.INVALID_INPUT

    def on_invalid(args: CallbackArgs, value: str) -> None:
        invalid.append(value)

    node.add_callback(parse, HookType.INPUT)
    node.add_callback(on_invalid, HookType.ON_INVALID)
    run(app)
    assert invalid == ["no"]
    assert app._app_state.prev_return_values["a"].get_latest_value() == 42


@bug("UPDATE hooks cannot be registered, and only the last value is passed on")
def test_multi_input_passes_all_values():
    app = make_app("one", "two", "done", "q")
    node = app.add_node("a", MULTI, "> ", "b")
    app.add_node("b", SINGLE, "")
    seen = []

    def keep_reading(args: CallbackArgs, value: Any) -> bool:
        return value[-1] != "done"

    node.add_callback(keep_reading, HookType.UPDATE)
    add_exit(node, lambda args, value: seen.append(value))
    run(app)  # the hook returns None, so the default node is used
    assert seen == [["one", "two", "done"]]
    stored = app._app_state.prev_return_values["a"]
    assert stored.get_latest_value() == ["one", "two", "done"]


@bug("callable prompts receive state, not CallbackArgs")
def test_callable_prompt(output):
    app = make_app("q", name="sam")

    def prompt(args: CallbackArgs) -> str:
        return f"{args.state.data['name']}> "

    app.add_node("a", SINGLE, prompt)
    run(app)
    assert output.getvalue() == "sam> "


@pytest.mark.parametrize("command", ["q", "quit"])
def test_quit_commands_run_exit_hook(command):
    calls = []

    def leaving(args: CallbackArgs) -> None:
        calls.append("exit")

    app = make_app(command, exit_=leaving)
    app.add_node("a", SINGLE, "")
    run(app)
    assert calls == ["exit"]


def test_global_hook_receives_callback_args():
    app = make_app("help", "q")
    app.add_node("a", SINGLE, "")
    seen = []

    def help_(args: CallbackArgs) -> None:
        seen.append(args)

    app.add_global_input_hook("help", help_)
    run(app)
    assert isinstance(seen[0], CallbackArgs)


@bug("global hook text is still passed to the node")
def test_global_hook_reprompts(output):
    app = make_app("help", "name", "q")
    app.add_node("a", SINGLE, "> ", "b")
    app.add_node("b", SINGLE, "")
    app.add_global_input_hook("help", lambda *_, **__: None)
    run(app)
    assert app._app_state.prev_return_values["a"].prev_values == ["name"]
    assert output.getvalue() == "> > "  # node b has an empty prompt


@bug("end of input is treated as an empty string")
def test_eof_quits():
    calls = []

    def leaving(args: CallbackArgs) -> None:
        calls.append("exit")

    app = make_app(exit_=leaving)
    app.add_node("a", SINGLE, "", default_next_node="a")
    run(app)
    assert calls == ["exit"]
