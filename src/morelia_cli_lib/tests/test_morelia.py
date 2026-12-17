"""Behaviour spec for the library.

Put this file in tests/ and point pytest's `pythonpath` at the folder that
holds app.py. Requires Python 3.12+ and pytest.

The API these tests assume:
  * App(init, entry_point, ...) starts at the node named `entry_point`.
  * Every hook and global input hook takes (state, app_state, app_interface).
    Node hooks other than enter may also take `value` as a fourth parameter.
  * The update hook returns True to keep collecting and False to stop.
  * The app-wide update and exit functions are called with the keywords
    `state`, `app_state` and `app_interface`.
  * Quitting ("q", "quit" or end of input) is a successful exit (code 0).
"""

from contextlib import suppress
from typing import Any, Union

import pytest

from app import App, AppInterface
from data import AppState, BaseState, HookType, NodeReturn, NodeType, PrevReturnValues
from errors import (CallbackExistsError, CallbackTypeMissmatchError,
                    MoreliaException, NodeDoesNotExistError)


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

class Hung(BaseException):
    """The app looped without finishing. BaseException, so the app can't catch it."""


class Script:
    """Fake input stream that fails the test instead of letting it hang."""

    def __init__(self, *lines: str) -> None:
        self.lines = [line + "\n" for line in lines]
        self.reads_after_eof = 0

    def readline(self, *_) -> str:
        if self.lines:
            return self.lines.pop(0)
        self.reads_after_eof += 1
        if self.reads_after_eof > 3:
            raise Hung("kept reading after end of input")
        return ""


class State(BaseState):
    def __init__(self, **options: Any) -> None:
        self.options = options
        self.log: list[Any] = []


class ChildState(State):
    pass


class Unrelated:
    pass


class UnrelatedChild(Unrelated):
    pass


def make_app(*lines, entry="n", stream=None, update=None, exit_=None, **kwargs):
    steps = 0

    def guarded_update(state, app_state, app_interface):
        nonlocal steps
        steps += 1
        if steps > 50:
            raise Hung("main loop ran more than 50 steps")
        if update:
            update(state, app_state, app_interface)

    return App(
        State,
        entry,
        update=guarded_update,
        exit_=exit_,
        input_stream=stream or Script(*lines),
        **kwargs,
    )


def run(app):
    with pytest.raises(SystemExit) as info:
        app.start()
    return info.value.code


def allow_refusal():
    """For operations that may either raise or do nothing."""
    return suppress(MoreliaException, KeyError)


def goto(target):
    def hook(state: State, app_state: AppState,
             app_interface: AppInterface, value: Any) -> Union[str, NodeReturn]:
        return target

    return hook


def add_input_node(app, name, next_node=None, prompt=""):
    app.add_node(name, NodeType.SINGLE_INPUT, prompt)
    app.add_callback(name, goto(next_node or name), HookType.EXIT)


def add_auto_node(app, name, next_node):
    app.add_node(name, NodeType.NO_INPUT, "")
    app.add_callback(name, goto(next_node), HookType.EXIT)


def navigate(state: State, app_state: AppState,
             app_interface: AppInterface, value: str) -> str | NodeReturn:
    """Exit hook: the user types a node name, "back" or "next"."""
    moves = {"back": NodeReturn.LAST_NODE, "next": NodeReturn.NEXT_NODE}
    return moves.get(value, value)


def make_menu(*lines):
    """Nodes a, b and c, each prompting with its own name. Starts at a."""
    app = make_app(*lines, entry="a")
    for name in ("a", "b", "c"):
        app.add_node(name, NodeType.SINGLE_INPUT, f"{name}>")
        app.add_callback(name, navigate, HookType.EXIT)
    return app


def visited(capsys):
    return capsys.readouterr().out.split(">")[:-1]


# --------------------------------------------------------------------------
# errors, utils, data, common
# --------------------------------------------------------------------------

def test_errors_share_a_base_class():
    for error in (NodeDoesNotExistError, CallbackTypeMissmatchError,
                  CallbackExistsError):
        assert issubclass(error, MoreliaException)


def test_error_messages_are_informative():
    assert "menu" in str(NodeDoesNotExistError("menu"))
    assert "menu_exit" in str(CallbackExistsError("menu_exit"))
    message = str(CallbackTypeMissmatchError("(a)", "(state)"))
    assert "(a)" in message and "(state)" in message


def test_call_func_if_not_none_without_a_function():
    from utils import NoFunction, call_func_if_not_none

    assert call_func_if_not_none(None, a=1) is NoFunction.NO_FUNC


def test_call_func_if_not_none_passes_keywords():
    from utils import call_func_if_not_none

    def func(first, second):
        return first, second

    assert call_func_if_not_none(func, second=2, first=1) == (1, 2)


def test_prev_return_values_keeps_order():
    values = PrevReturnValues()
    values.add_value("a")
    values.add_value("b")
    assert values.prev_values == ["a", "b"]
    assert values.get_latest_value() == "b"


def test_app_states_do_not_share_data():
    first, second = AppState(), AppState()
    first.prev_return_values["x"] = PrevReturnValues()
    assert second.prev_return_values == {}


def test_hook_types_are_distinct():
    assert len(list(HookType)) == 5


# --------------------------------------------------------------------------
# Callback signatures
#
# (state, app_state, app_interface) are required, in that order. `value` may
# follow them on every hook except enter.
# --------------------------------------------------------------------------

def make_callback(params: str, returns: str):
    """Build a function with exactly the signature written in the test."""
    namespace: dict[str, Any] = {}
    exec(f"def callback({params}) -> {returns}: ...", globals(), namespace)
    return namespace["callback"]


REQUIRED = "state: State, app_state: AppState, app_interface: AppInterface"

RETURNS = {
    HookType.ENTER: "None",
    HookType.EXIT: "Union[str, NodeReturn]",
    HookType.INPUT: "Any",
    HookType.ON_INVALID: "None",
    HookType.UPDATE: "bool",
}

HOOKS_WITH_VALUE = [hook for hook in RETURNS if hook is not HookType.ENTER]


def register(params, hook, returns=None, method="add_callback"):
    app = make_app()
    app.add_node("n", NodeType.MULTI_INPUT, "")
    callback = make_callback(params, returns or RETURNS[hook])
    getattr(app, method)("n", callback, hook)


@pytest.mark.parametrize("hook, value", [
    (HookType.EXIT, "value: int"),
    (HookType.EXIT, "value: int | str"),
    (HookType.EXIT, "value: list[str]"),
    (HookType.UPDATE, "value: list[str]"),
])
def test_value_annotation_can_match_the_parsed_type(hook, value):
    register(f"{REQUIRED}, {value}", hook)


BAD_PARAMETERS = {
    "nothing": "",
    "only state": "state: State",
    "no state": "app_state: AppState, app_interface: AppInterface",
    "no app_state": "state: State, app_interface: AppInterface",
    "no app_interface": "state: State, app_state: AppState",
    "value in place of app_interface":
        "state: State, app_state: AppState, value: Any",
    "state not first":
        "app_state: AppState, state: State, app_interface: AppInterface",
    "swapped app arguments":
        "state: State, app_interface: AppInterface, app_state: AppState",
    "value first":
        "value: Any, state: State, app_state: AppState, "
        "app_interface: AppInterface",
    "renamed": "state: State, app_state: AppState, app: AppInterface",
    "extra parameter": REQUIRED + ", other: Any",
    "extra after value": REQUIRED + ", value: Any, other: Any",
    "unannotated state":
        "state, app_state: AppState, app_interface: AppInterface",
    "unannotated app_state":
        "state: State, app_state, app_interface: AppInterface",
    "unannotated app_interface":
        "state: State, app_state: AppState, app_interface",
    "unrelated state":
        "state: UnrelatedChild, app_state: AppState, "
        "app_interface: AppInterface",
    "wrong app_state":
        "state: State, app_state: int, app_interface: AppInterface",
    "wrong app_interface":
        "state: State, app_state: AppState, app_interface: App",
}


@pytest.mark.parametrize("method", ["add_callback", "modify_callback"])
@pytest.mark.parametrize("hook", list(RETURNS))
@pytest.mark.parametrize("params", BAD_PARAMETERS.values(),
                         ids=BAD_PARAMETERS.keys())
def test_bad_parameters_are_rejected(params, hook, method):
    print(params, hook, method)
    with pytest.raises(CallbackTypeMissmatchError):
        register(params, hook, method=method)


def test_enter_does_not_take_a_value():
    with pytest.raises(CallbackTypeMissmatchError):
        register(REQUIRED + ", value: Any", HookType.ENTER)


@pytest.mark.parametrize("hook, returns", [
    (HookType.ENTER, "str"),
    (HookType.EXIT, "int"),
    (HookType.ON_INVALID, "str"),
    (HookType.UPDATE, "str"),
])
def test_bad_return_annotations_are_rejected(hook, returns):
    with pytest.raises(CallbackTypeMissmatchError):
        register(REQUIRED, hook, returns=returns)


def test_registering_a_callback_prints_nothing(capsys):
    app = make_app()
    app.add_node("n", NodeType.NO_INPUT, "")
    app.add_callback("n", make_callback(REQUIRED, "None"), HookType.ENTER)
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize("method", ["add_callback", "modify_callback"])
def test_callback_for_unknown_node(method):
    with pytest.raises(NodeDoesNotExistError):
        getattr(make_app(), method)(
            "missing", make_callback(REQUIRED, "None"), HookType.ENTER)


@pytest.mark.parametrize("method", ["add_callback", "modify_callback"])
@pytest.mark.parametrize("node_type, hook", [
    (NodeType.NO_INPUT, HookType.INPUT),
    (NodeType.NO_INPUT, HookType.ON_INVALID),
    (NodeType.NO_INPUT, HookType.UPDATE),
    (NodeType.SINGLE_INPUT, HookType.UPDATE),
])
def test_hook_not_supported_by_node_type(method, node_type, hook):
    app = make_app()
    app.add_node("n", node_type, "")
    callback = make_callback(REQUIRED, RETURNS[hook])
    with pytest.raises(MoreliaException):
        getattr(app, method)("n", callback, hook)


# --------------------------------------------------------------------------
# Editing callbacks
# --------------------------------------------------------------------------

def recorder(events, label):
    def hook(state: State, app_state: AppState,
             app_interface: AppInterface) -> None:
        events.append(label)

    return hook


def app_with_enter_node():
    app = make_app("q")
    add_input_node(app, "n")
    return app


def test_add_callback_does_not_overwrite():
    events = []
    print("here")
    app = app_with_enter_node()
    app.add_callback("n", recorder(events, "old"), HookType.ENTER)
    with pytest.raises(CallbackExistsError):
        app.add_callback("n", recorder(events, "new"), HookType.ENTER)
    run(app)
    assert events == ["old"]


def test_modify_callback_replaces():
    events = []
    app = app_with_enter_node()
    app.add_callback("n", recorder(events, "old"), HookType.ENTER)
    app.modify_callback("n", recorder(events, "new"), HookType.ENTER)
    run(app)
    assert events == ["new"]


def test_removed_callback_no_longer_runs():
    events = []
    app = app_with_enter_node()
    app.add_callback("n", recorder(events, "old"), HookType.ENTER)
    app.remove_callback("n", HookType.ENTER)
    assert run(app) == 0
    assert events == []


def test_callback_can_be_added_again_after_removal():
    events = []
    app = app_with_enter_node()
    app.add_callback("n", recorder(events, "old"), HookType.ENTER)
    app.remove_callback("n", HookType.ENTER)
    app.add_callback("n", recorder(events, "new"), HookType.ENTER)
    run(app)
    assert events == ["new"]


def test_removing_an_absent_callback_is_safe():
    app = app_with_enter_node()
    for _ in range(2):
        with allow_refusal():
            app.remove_callback("n", HookType.ENTER)
    assert run(app) == 0


def test_remove_callback_for_unknown_node():
    with pytest.raises(NodeDoesNotExistError):
        make_app().remove_callback("missing", HookType.ENTER)


# --------------------------------------------------------------------------
# Editing nodes
# --------------------------------------------------------------------------

def test_adding_a_duplicate_node_changes_nothing(capsys):
    events = []
    app = make_app("q")
    add_input_node(app, "n", prompt="old>")
    app.add_callback("n", recorder(events, "enter"), HookType.ENTER)
    with allow_refusal():
        app.add_node("n", NodeType.NO_INPUT, "new>")
    run(app)
    assert capsys.readouterr().out == "old>"
    assert events == ["enter"]


def test_modify_node_changes_prompt_and_keeps_hooks(capsys):
    events = []
    app = make_app("q")
    add_input_node(app, "n", prompt="old>")
    app.add_callback("n", recorder(events, "enter"), HookType.ENTER)
    app.modify_node("n", NodeType.SINGLE_INPUT, "new>")
    run(app)
    assert capsys.readouterr().out == "new>"
    assert events == ["enter"]


def test_modify_node_can_reset_hooks():
    events = []
    app = make_app("q")
    add_input_node(app, "n")
    app.add_callback("n", recorder(events, "old"), HookType.ENTER)
    app.modify_node("n", NodeType.SINGLE_INPUT, "", reset_hooks=True)
    app.add_callback("n", goto("n"), HookType.EXIT)
    app.add_callback("n", recorder(events, "new"), HookType.ENTER)
    run(app)
    assert events == ["new"]


def test_modify_node_to_a_type_with_more_hooks():
    collected = []

    def update(state: State, app_state: AppState,
               app_interface: AppInterface, value: list[str]) -> bool:
        collected.append(list(value))
        return True

    app = make_app("a", "b", "q")
    add_input_node(app, "n")
    app.modify_node("n", NodeType.MULTI_INPUT, "")
    app.add_callback("n", update, HookType.UPDATE)
    assert run(app) == 0
    assert collected == [["a"], ["a", "b"]]


@pytest.mark.parametrize("reset, expected", [(False, ["1", "2"]), (True, ["2"])])
def test_modify_node_previous_values(reset, expected):
    final = []

    def on_quit(state, app_state, app_interface):
        final.extend(app_state.prev_return_values["n"].prev_values)

    def change(state: State, app_state: AppState,
               app_interface: AppInterface) -> None:
        state.log.append("visit")
        if len(state.log) == 2:
            app_interface.modify_node(
                "n", NodeType.SINGLE_INPUT, "", reset_prev_values=reset)

    app = make_app("1", "2", "q", exit_=on_quit)
    add_input_node(app, "n")
    app.add_callback("n", change, HookType.ENTER)
    run(app)
    assert final == expected


@pytest.mark.parametrize("reset", [False, True])
def test_modify_node_does_not_create_nodes(reset):
    app = make_app()
    with allow_refusal():
        app.modify_node("missing", NodeType.NO_INPUT, "",
                        reset_hooks=reset, reset_prev_values=reset)
    with pytest.raises(NodeDoesNotExistError):
        app.add_callback(
            "missing", make_callback(REQUIRED, "None"), HookType.ENTER)


def test_removed_node_is_gone():
    app = make_app()
    add_input_node(app, "n")
    app.remove_node("n")
    with pytest.raises(NodeDoesNotExistError):
        app.add_callback("n", make_callback(REQUIRED, "None"), HookType.ENTER)
    with pytest.raises(NodeDoesNotExistError):
        app.start()


def test_removing_an_unknown_node_is_safe():
    app = make_app("q")
    add_input_node(app, "n")
    with allow_refusal():
        app.remove_node("missing")
    assert run(app) == 0


def test_recreated_node_starts_clean():
    events, final = [], []

    def on_quit(state, app_state, app_interface):
        final.extend(app_state.prev_return_values["b"].prev_values)

    def recreate(state: State, app_state: AppState,
                 app_interface: AppInterface) -> str:
        app_interface.remove_node("b")
        app_interface.add_node("b", NodeType.SINGLE_INPUT, "")
        app_interface.add_callback("b", goto("end"), HookType.EXIT)
        return "b"

    app = make_app("old", "new", "q", entry="b", exit_=on_quit)
    add_input_node(app, "b", "a")
    app.add_callback("b", recorder(events, "old hook"), HookType.ENTER)
    add_auto_node(app, "a", "b")
    app.modify_callback("a", recreate, HookType.EXIT)
    add_input_node(app, "end")
    run(app)
    assert events == ["old hook"]
    assert final == ["new"]


# --------------------------------------------------------------------------
# Navigation and history
# --------------------------------------------------------------------------

@pytest.mark.parametrize("commands, expected", [
    (["b", "c"], "abc"),
    (["b", "c", "back"], "abcb"),
    (["b", "c", "back", "back"], "abcba"),
    (["back", "back"], "aaa"),
    (["b", "back", "back"], "abaa"),
    (["b", "back", "next"], "abab"),
    (["b", "next"], "abb"),
    (["b", "back", "c", "next", "back"], "abacca"),
])
def test_navigation(capsys, commands, expected):
    assert run(make_menu(*commands, "q")) == 0
    assert visited(capsys) == list(expected)


def test_get_current_node():
    seen = []
    app = make_app("b", "q", entry="a")
    add_input_node(app, "a", "b")

    def enter(state: State, app_state: AppState,
              app_interface: AppInterface) -> None:
        seen.append(app.get_current_node())

    add_input_node(app, "b")
    app.add_callback("b", enter, HookType.ENTER)
    run(app)
    assert seen == ["b"]


def test_back_skips_a_removed_node(capsys):
    def drop(state: State, app_state: AppState,
             app_interface: AppInterface, value: str) -> Any:
        if value == "drop":
            app_interface.remove_node("b")
            return NodeReturn.INVALID_INPUT
        return value

    app = make_menu("b", "c", "drop", "back", "q")
    app.add_callback("c", drop, HookType.INPUT)
    assert run(app) == 0
    assert visited(capsys) == ["a", "b", "c", "c", "a"]


def test_removing_an_earlier_node_keeps_your_place(capsys):
    def drop(state: State, app_state: AppState,
             app_interface: AppInterface, value: str) -> Any:
        if value == "drop":
            app_interface.remove_node("a")
            return NodeReturn.INVALID_INPUT
        return value

    app = make_menu("b", "c", "back", "drop", "next", "q")
    app.add_callback("b", drop, HookType.INPUT)
    assert run(app) == 0
    assert visited(capsys) == ["a", "b", "c", "b", "b", "c"]


def test_node_can_remove_itself_on_exit(capsys):
    def leave(state: State, app_state: AppState,
              app_interface: AppInterface) -> str:
        app_interface.remove_node("intro")
        return "menu"

    app = make_app("x", "back", "q", entry="intro")
    app.add_node("intro", NodeType.SINGLE_INPUT, "intro>")
    app.add_callback("intro", leave, HookType.EXIT)
    app.add_node("menu", NodeType.SINGLE_INPUT, "menu>")
    app.add_callback("menu", navigate, HookType.EXIT)
    assert run(app) == 0
    assert visited(capsys) == ["intro", "menu", "menu"]


@pytest.mark.parametrize("destination", ["missing", None, 42, NodeReturn.INVALID_INPUT])
def test_bad_destination_fails(destination):
    def leave(state: State, app_state: AppState,
              app_interface: AppInterface) -> str:
        return destination

    app = make_app("x")
    app.add_node("n", NodeType.SINGLE_INPUT, "")
    app.add_callback("n", leave, HookType.EXIT)
    assert run(app) not in (0, None)


# --------------------------------------------------------------------------
# Global input hooks
# --------------------------------------------------------------------------

def test_global_input_hook_gets_all_three_objects():
    calls = []

    def helper(state: State, app_state: AppState,
               app_interface: AppInterface) -> None:
        calls.append((state, app_state, app_interface))

    app = make_app("help", "q")
    add_input_node(app, "n")
    app.add_global_input_hook("help", helper)
    run(app)
    assert len(calls) == 1
    state, app_state, app_interface = calls[0]
    assert isinstance(state, State)
    assert isinstance(app_state, AppState)
    assert isinstance(app_interface, AppInterface)


def counting_hook(calls, label):
    def hook(state: State, app_state: AppState,
             app_interface: AppInterface) -> None:
        calls.append(label)

    return hook


def test_add_global_input_hook_does_not_overwrite():
    calls = []
    app = make_app("help", "q")
    add_input_node(app, "n")
    app.add_global_input_hook("help", counting_hook(calls, "old"))
    with allow_refusal():
        app.add_global_input_hook("help", counting_hook(calls, "new"))
    run(app)
    assert calls == ["old"]


def test_modify_global_input_hook():
    calls = []
    app = make_app("help", "q")
    add_input_node(app, "n")
    app.add_global_input_hook("help", counting_hook(calls, "old"))
    app.modify_global_input_hook("help", counting_hook(calls, "new"))
    run(app)
    assert calls == ["new"]


def test_modify_does_not_create_a_global_input_hook():
    calls = []
    app = make_app("help", "q")
    add_input_node(app, "n")
    with allow_refusal():
        app.modify_global_input_hook("help", counting_hook(calls, "new"))
    run(app)
    assert calls == []


def test_removed_quit_command_is_ordinary_input():
    seen = []

    def parse(state: State, app_state: AppState,
              app_interface: AppInterface, value: str) -> str:
        seen.append(value)
        return value

    app = make_app("q", "quit", "after")
    add_input_node(app, "n")
    app.add_callback("n", parse, HookType.INPUT)
    app.remove_global_input_hook("q")
    assert run(app) == 0
    assert seen == ["q"]


def test_removing_an_unknown_global_input_hook_is_safe():
    app = make_app("q")
    add_input_node(app, "n")
    with allow_refusal():
        app.remove_global_input_hook("missing")
    assert run(app) == 0


def test_global_input_hooks_are_per_app():
    first, second = make_app(), make_app("q")
    first.remove_global_input_hook("q")
    add_input_node(second, "n")
    assert run(second) == 0


# --------------------------------------------------------------------------
# AppInterface
# --------------------------------------------------------------------------

def test_every_hook_receives_the_same_objects():
    received = {}

    def remember(name, state, app_state, app_interface):
        received[name] = (state, app_state, app_interface)

    def enter(state: State, app_state: AppState,
              app_interface: AppInterface) -> None:
        remember("enter", state, app_state, app_interface)

    def parse(state: State, app_state: AppState,
              app_interface: AppInterface, value: Any) -> Any:
        remember("input", state, app_state, app_interface)
        return NodeReturn.INVALID_INPUT if value == "bad" else value

    def invalid(state: State, app_state: AppState,
                app_interface: AppInterface, value: Any) -> None:
        remember("invalid", state, app_state, app_interface)

    def update(state: State, app_state: AppState,
               app_interface: AppInterface, value: Any) -> bool:
        remember("update", state, app_state, app_interface)
        return False

    def leave(state: State, app_state: AppState,
              app_interface: AppInterface, value: Any) -> str:
        remember("exit", state, app_state, app_interface)
        return "end"

    app = make_app("bad", "good", "q")
    app.add_node("n", NodeType.MULTI_INPUT, "")
    for callback, hook in [(enter, HookType.ENTER), (parse, HookType.INPUT),
                           (invalid, HookType.ON_INVALID),
                           (update, HookType.UPDATE), (leave, HookType.EXIT)]:
        app.add_callback("n", callback, hook)
    add_input_node(app, "end")
    run(app)
    assert set(received) == {"enter", "input", "invalid", "update", "exit"}
    assert len({tuple(map(id, item)) for item in received.values()}) == 1
    state, app_state, app_interface = received["enter"]
    assert isinstance(state, State)
    assert isinstance(app_state, AppState)
    assert isinstance(app_interface, AppInterface)


def test_hook_can_build_a_node_at_runtime(capsys):
    events = []

    def build(state: State, app_state: AppState,
              app_interface: AppInterface) -> str:
        app_interface.add_node("new", NodeType.SINGLE_INPUT, "new>")
        app_interface.add_callback("new", goto("new"), HookType.EXIT)
        app_interface.add_callback(
            "new", recorder(events, "entered"), HookType.ENTER)
        return "new"

    app = make_app("q")
    app.add_node("n", NodeType.NO_INPUT, "")
    app.add_callback("n", build, HookType.EXIT)
    assert run(app) == 0
    assert capsys.readouterr().out == "new>"
    assert events == ["entered"]


def test_hook_can_edit_other_nodes_at_runtime(capsys):
    events = []

    def edit(state: State, app_state: AppState,
             app_interface: AppInterface) -> str:
        app_interface.modify_node("end", NodeType.SINGLE_INPUT, "changed>")
        app_interface.modify_callback(
            "end", recorder(events, "new"), HookType.ENTER)
        app_interface.remove_callback("end", HookType.INPUT)
        app_interface.remove_node("unused")
        return "end"

    def reject(state: State, app_state: AppState,
               app_interface: AppInterface, value: str) -> Any:
        return NodeReturn.INVALID_INPUT

    app = make_app("q")
    add_auto_node(app, "unused", "n")
    add_input_node(app, "end", prompt="original>")
    app.add_callback("end", recorder(events, "old"), HookType.ENTER)
    app.add_callback("end", reject, HookType.INPUT)
    app.add_node("n", NodeType.NO_INPUT, "")
    app.add_callback("n", edit, HookType.EXIT)
    assert run(app) == 0
    assert capsys.readouterr().out == "changed>"
    assert events == ["new"]
    with pytest.raises(NodeDoesNotExistError):
        app.add_callback("unused", make_callback(REQUIRED, "None"),
                         HookType.ENTER)


def test_hook_can_edit_global_input_hooks_at_runtime():
    calls = []

    def setup(state: State, app_state: AppState,
              app_interface: AppInterface) -> str:
        app_interface.add_global_input_hook("one", counting_hook(calls, "old"))
        app_interface.modify_global_input_hook("one", counting_hook(calls, "new"))
        app_interface.add_global_input_hook("two", counting_hook(calls, "two"))
        app_interface.remove_global_input_hook("two")
        return "end"

    app = make_app("one", "two", "q")
    app.add_node("n", NodeType.NO_INPUT, "")
    app.add_callback("n", setup, HookType.EXIT)
    add_input_node(app, "end")
    assert run(app) == 0
    assert calls == ["new"]


# --------------------------------------------------------------------------
# Running: single input nodes
# --------------------------------------------------------------------------

@pytest.mark.parametrize("command", ["q", "quit"])
def test_quit_commands_exit_successfully(command):
    seen = []

    def on_input(state: State, app_state: AppState,
                 app_interface: AppInterface, value: str) -> str:
        seen.append(value)
        return value

    app = make_app(command)
    add_input_node(app, "n")
    app.add_callback("n", on_input, HookType.INPUT)
    assert run(app) == 0
    assert seen == []


def test_end_of_input_exits_successfully():
    exits = []
    app = make_app(exit_=lambda state, app_state, app_interface: exits.append(True))
    add_input_node(app, "n")
    assert run(app) == 0
    assert exits == [True]


def test_empty_line_and_spaces_are_valid_input():
    seen = []

    def leave(state: State, app_state: AppState,
              app_interface: AppInterface, value: Any) -> str:
        seen.append(value)
        return "n"

    app = make_app("", "  padded  ", "q")
    app.add_node("n", NodeType.SINGLE_INPUT, "")
    app.add_callback("n", leave, HookType.EXIT)
    assert run(app) == 0
    assert seen == ["", "  padded  "]


@pytest.mark.parametrize("prompt", ["Name: ", lambda state: "Name: "])
def test_prompt_is_shown(capsys, prompt):
    app = make_app("q")
    add_input_node(app, "n", prompt=prompt)
    run(app)
    assert capsys.readouterr().out == "Name: "


@pytest.mark.parametrize("result", [7, None, False, 0, ""])
def test_parsed_value_is_passed_to_exit(result):
    seen = []

    def parse(state: State, app_state: AppState,
              app_interface: AppInterface, value: str) -> Any:
        return result

    def leave(state: State, app_state: AppState,
              app_interface: AppInterface, value: Any) -> str:
        seen.append(value)
        return "n"

    app = make_app("x", "q")
    app.add_node("n", NodeType.SINGLE_INPUT, "")
    app.add_callback("n", parse, HookType.INPUT)
    app.add_callback("n", leave, HookType.EXIT)
    run(app)
    assert seen == [result]


def test_invalid_input_reprompts_without_reentering(capsys):
    events = []

    def parse(state: State, app_state: AppState,
              app_interface: AppInterface, value: str) -> Any:
        return NodeReturn.INVALID_INPUT if value == "bad" else value

    def invalid(state: State, app_state: AppState,
                app_interface: AppInterface, value: str) -> None:
        events.append(("invalid", value))

    def leave(state: State, app_state: AppState,
              app_interface: AppInterface, value: str) -> str:
        events.append(("exit", value))
        return "end"

    app = make_app("bad", "good", "q")
    app.add_node("n", NodeType.SINGLE_INPUT, "> ")
    app.add_callback("n", recorder(events, "enter"), HookType.ENTER)
    app.add_callback("n", parse, HookType.INPUT)
    app.add_callback("n", invalid, HookType.ON_INVALID)
    app.add_callback("n", leave, HookType.EXIT)
    add_input_node(app, "end")
    run(app)
    assert events == ["enter", ("invalid", "bad"), ("exit", "good")]
    assert capsys.readouterr().out == "> > "


def test_previous_values_are_recorded_per_node():
    final = {}

    def on_quit(state, app_state, app_interface):
        for name in ("first", "second"):
            final[name] = app_state.prev_return_values[name].prev_values

    app = make_app("1", "2", "q", entry="first", exit_=on_quit)
    add_input_node(app, "first", "second")
    add_input_node(app, "second", "end")
    add_input_node(app, "end")
    run(app)
    assert final == {"first": ["1"], "second": ["2"]}


# --------------------------------------------------------------------------
# Running: no input and multi input nodes
# --------------------------------------------------------------------------

def test_no_input_node_runs_without_reading():
    events = []

    def leave(state: State, app_state: AppState,
              app_interface: AppInterface) -> str:
        events.append("exit")
        return "end"

    stream = Script("q")
    app = make_app(stream=stream)
    app.add_node("n", NodeType.NO_INPUT, "")
    app.add_callback("n", recorder(events, "enter"), HookType.ENTER)
    app.add_callback("n", leave, HookType.EXIT)
    add_input_node(app, "end")
    assert run(app) == 0
    assert events == ["enter", "exit"]
    assert stream.lines == []


def test_no_input_exit_value_is_none():
    seen = []

    def leave(state: State, app_state: AppState,
              app_interface: AppInterface, value: Any) -> str:
        seen.append(value)
        return "end"

    app = make_app("q")
    app.add_node("n", NodeType.NO_INPUT, "")
    app.add_callback("n", leave, HookType.EXIT)
    add_input_node(app, "end")
    assert run(app) == 0
    assert seen == [None]


def test_no_input_nodes_can_be_chained():
    steps = []
    app = make_app("q", entry="a",
                   update=lambda state, app_state, app_interface: steps.append(1))
    add_auto_node(app, "a", "b")
    add_auto_node(app, "b", "end")
    add_input_node(app, "end")
    assert run(app) == 0
    assert len(steps) == 2


def test_multi_input_collects_until_update_returns_false():
    events, recorded = [], []

    def update(state: State, app_state: AppState,
               app_interface: AppInterface, value: list[str]) -> bool:
        events.append(("update", list(value)))
        return value[-1] != "done"

    def leave(state: State, app_state: AppState,
              app_interface: AppInterface, value: list[str]) -> str:
        events.append(("exit", list(value)))
        return "end"

    def on_quit(state, app_state, app_interface):
        recorded.extend(app_state.prev_return_values["n"].prev_values)

    app = make_app("a", "done", "q", exit_=on_quit)
    app.add_node("n", NodeType.MULTI_INPUT, "")
    app.add_callback("n", recorder(events, "enter"), HookType.ENTER)
    app.add_callback("n", update, HookType.UPDATE)
    app.add_callback("n", leave, HookType.EXIT)
    add_input_node(app, "end")
    assert run(app) == 0
    assert events == [
        "enter",
        ("update", ["a"]),
        ("update", ["a", "done"]),
        ("exit", ["a", "done"]),
    ]
    assert recorded == [["a", "done"]]


def test_multi_input_buffer_is_fresh_on_each_visit():
    buffers = []

    def update(state: State, app_state: AppState,
               app_interface: AppInterface, value: list[str]) -> bool:
        return False

    def leave(state: State, app_state: AppState,
              app_interface: AppInterface, value: list[str]) -> str:
        buffers.append(list(value))
        return "n"

    app = make_app("a", "b", "q")
    app.add_node("n", NodeType.MULTI_INPUT, "")
    app.add_callback("n", update, HookType.UPDATE)
    app.add_callback("n", leave, HookType.EXIT)
    run(app)
    assert buffers == [["a"], ["b"]]


def test_multi_input_stores_parsed_values_and_skips_invalid_ones():
    buffers = []

    def parse(state: State, app_state: AppState,
              app_interface: AppInterface, value: str) -> Any:
        return int(value) if value.isdigit() else NodeReturn.INVALID_INPUT

    def update(state: State, app_state: AppState,
               app_interface: AppInterface, value: list[int]) -> bool:
        buffers.append(list(value))
        return True

    app = make_app("1", "x", "2", "q")
    app.add_node("n", NodeType.MULTI_INPUT, "")
    app.add_callback("n", parse, HookType.INPUT)
    app.add_callback("n", update, HookType.UPDATE)
    assert run(app) == 0
    assert buffers == [[1], [1, 2]]


def test_multi_input_without_update_runs_until_quit():
    stream = Script("a", "b", "q")
    app = make_app(stream=stream)
    app.add_node("n", NodeType.MULTI_INPUT, "")
    assert run(app) == 0
    assert stream.lines == []


# --------------------------------------------------------------------------
# App lifecycle
# --------------------------------------------------------------------------

def test_init_receives_keyword_arguments():
    seen = []
    app = make_app("q", colour="red",
                   exit_=lambda state, app_state, app_interface: seen.append(state.options))
    add_input_node(app, "n")
    run(app)
    assert seen == [{"colour": "red"}]


def test_global_update_runs_after_each_completed_node():
    calls = []
    app = make_app("1", "2", "q",
                   update=lambda state, app_state, app_interface:
                   calls.append((state, app_state, app_interface)))
    add_input_node(app, "n")
    run(app)
    assert len(calls) == 2
    for state, app_state, app_interface in calls:
        assert isinstance(state, State)
        assert isinstance(app_state, AppState)
        assert isinstance(app_interface, AppInterface)


@pytest.mark.parametrize("error", [ValueError("boom"), MoreliaException("boom")])
def test_hook_error_runs_exit_hook_and_fails(capsys, error):
    exits = []

    def explode(state: State, app_state: AppState,
                app_interface: AppInterface) -> None:
        raise error

    app = make_app(exit_=lambda state, app_state, app_interface: exits.append(True))
    add_input_node(app, "n")
    app.add_callback("n", explode, HookType.ENTER)
    assert run(app) not in (0, None)
    assert exits == [True]
    captured = capsys.readouterr()
    assert "boom" in captured.out + captured.err


def test_ctrl_c_still_runs_exit_hook():
    class Interrupted(Script):
        def readline(self, *_):
            raise KeyboardInterrupt

    exits = []
    app = make_app(stream=Interrupted(),
                   exit_=lambda state, app_state, app_interface: exits.append(True))
    add_input_node(app, "n")
    assert run(app) == 0
    assert exits == [True]


def test_node_with_nowhere_to_go_fails_instead_of_looping():
    app = make_app("x")
    app.add_node("n", NodeType.SINGLE_INPUT, "")
    assert run(app) not in (0, None)


def test_unknown_entry_point():
    app = make_app(entry="missing")
    add_input_node(app, "n")
    with pytest.raises(NodeDoesNotExistError):
        app.start()


def test_apps_do_not_share_nodes():
    first, second = make_app(), make_app()
    add_input_node(first, "n")
    with pytest.raises(NodeDoesNotExistError):
        second.start()
