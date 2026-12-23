# Morelia

A small Python library for building interactive command-line apps out of **nodes**. Each node is one step: it shows a prompt, reads and validates input, then decides where to go next. Morelia keeps a history, so users can move back and forward between steps.

- Single-input, multi-input and no-input nodes
- Per-node validation and lifecycle callbacks
- Back and forward navigation
- Global input commands and event hooks
- No third-party dependencies at runtime

## Requirements

Python 3.12 or newer.

## Installation

From the project root:

```bash
pip install "git+https://github.com/Embyeee-main/Morelia-CLI-Library.git"
# or, with uv
uv pip install "git+https://github.com/Embyeee-main/Morelia-CLI-Library.git"
```

## Quick start

This app adds up numbers until you type `done`.

```python
import sys
from typing import Any, Unpack

from morelia_cli_lib import (App, BaseState, CallbackArgs, InvalidInput, Node,
                             NodeReturn, NodeType)


class State(BaseState):
    def __init__(self) -> None:
        self.totals: list[float] = []


def init(**kwargs: Unpack[dict[str, Any]]) -> State:
    return State()


def parse_number(args: CallbackArgs[State], value: str) -> float | str:
    if value == "done":
        return value
    try:
        return float(value)
    except ValueError:
        return InvalidInput


def keep_collecting(args: CallbackArgs[State], value: list) -> bool:
    return value[-1] != "done"


def show_total(args: CallbackArgs[State], value: list) -> None:
    total = sum(value[:-1])  # drop the trailing "done"
    args.state.totals.append(total)
    args.app_interface.output_value(f"Total: {total}")


def parse_yes_no(args: CallbackArgs[State], value: str) -> bool:
    return value == "y" if value in ("y", "n") else InvalidInput


def again(args: CallbackArgs[State], value: bool) -> str | NodeReturn:
    return "numbers" if value else NodeReturn.QUIT


def main() -> int:
    app = App(init, entry_point="numbers")

    numbers = app.add_node(Node(
        "numbers", NodeType.MULTI_INPUT, "Number (or 'done'): ",
        default_next_node="again",
    ))
    numbers.add_input_callback(parse_number)
    numbers.add_update_callback(keep_collecting)
    numbers.add_exit_callback(show_total)

    confirm = app.add_node(Node("again", NodeType.SINGLE_INPUT, "Again (y/n)? "))
    confirm.add_input_callback(parse_yes_no)
    confirm.add_exit_callback(again)

    return app.start()


if __name__ == "__main__":
    sys.exit(main())
```

Type `q` or `quit` at any prompt to leave.

## Nodes

```python
Node(name, type, prompt, default_next_node=None,
     default_on_invalid="Input is invalid.")
```

`prompt` is a string, a prompt callback, or `None`.

| Type | Behaviour | Exit callback receives |
|---|---|---|
| `SINGLE_INPUT` | Reads one valid value | The parsed value |
| `MULTI_INPUT` | Reads until the update callback returns `False` | A list of every value |
| `NO_INPUT` | Runs without reading anything | `False` |

A multi-input node **must** have an update callback. If a user navigates away partway through, the values collected so far are restored when they return.

## Callbacks

Morelia checks callback signatures when you register them. Parameters must be named `args` (and `value`), and the annotations below are required.

| Register with | Signature | Called |
|---|---|---|
| `add_enter_callback` | `(args: CallbackArgs[S]) -> None` | On arriving at the node, not on retries |
| `add_input_callback` | `(args: CallbackArgs[S], value: str) -> Any` | To parse each line |
| `add_on_invalid_callback` | `(args: CallbackArgs[S], value: str) -> None` | When parsing fails |
| `add_update_callback` | `(args: CallbackArgs[S], value) -> bool` | After each value; `True` keeps collecting |
| `add_exit_callback` | `(args: CallbackArgs[S], value) -> str \| NodeReturn \| None` | When the node finishes |
| `Node(prompt=...)` | `(args: CallbackArgs[S]) -> str` | Before each read |

To reject input, return `InvalidInput` or raise `InvalidInputException(value)`. The node asks again until it gets a valid value.

Each callback type also has `modify_*_callback` and `remove_*_callback` methods.

### What `args` contains

| Attribute | Use |
|---|---|
| `args.state` | Your state object, as returned by `init` |
| `args.app_state.prev_return_values[name]` | Values a node has returned: `.get_latest_value()`, `.prev_values` |
| `args.app_interface` | `output_value()`, `node_exists()`, and methods to add nodes and hooks |

## Navigation

An exit callback chooses the next step:

| Return | Result |
|---|---|
| A node name | Go to that node (drops any forward history) |
| `NodeReturn.NEXT_NODE` | Go forward in history |
| `NodeReturn.LAST_NODE` | Go back in history |
| `NodeReturn.QUIT` | End the app |
| `None` | Use `default_next_node`; if there is none, end the app |

## Input hooks

Input hooks are commands that work at any prompt. They are handled before the node's parser sees the line. Raise `LastNode`, `NextNode` or `Quit(code)` to control the app.

```python
from morelia_cli_lib import LastNode


def go_back(args, value):
    raise LastNode()


app.add_input_hook("back", go_back)
```

Unlike other callbacks, input hook signatures are not checked, but the parameters must still be named `args` and `value`.

## Event hooks

Subscribers must annotate `value` as `Union[str, GlobalEventHook]` exactly. The `str | GlobalEventHook` spelling is currently rejected.

```python
from typing import Union

from morelia_cli_lib import CallbackArgs, GlobalEventHook


def on_back(args: CallbackArgs, value: Union[str, GlobalEventHook]) -> None:
    args.app_interface.output_value("Went back.")


app.subscribe_event_hook(GlobalEventHook.BACK_HISTORY, "announce", on_back)
```

| Built-in event | Fires |
|---|---|
| `BACK_HISTORY` | After moving back |
| `FOWARD_HISTORY` | After moving forward |
| `LEFT_EDGE_OF_HISTORY` | On trying to go back past the start |
| `RIGHT_EDGE_OF_HISTORY` | On trying to go forward past the end |

The two edge events print a message by default. To silence one, call `app.unsubscribe_event_hook(event, "default")`.

For your own events, use `app.add_event_hook(name)`, subscribe to it, then call `app.notify_event_hook(name)`.

## Running an app

```python
App(init, entry_point, update=None, exit_=None, input_stream=sys.stdin, **kwargs)
```

- `init(**kwargs: Unpack[dict[str, Any]])` builds your state, a subclass of `BaseState`. Extra keyword arguments to `App` are passed to it.
- `update(args) -> bool` runs after each node. Its return value is ignored.
- `exit_(args) -> None` runs however the app ends.

`start()` returns an exit code and does not end the process:

| Ending | Result |
|---|---|
| `q`, `quit`, `NodeReturn.QUIT`, no next node, end of input | `0` |
| `Ctrl+C` | `130` |
| `raise Quit(code)` | `code` |
| Any other exception | Propagates after `exit_` runs |

Calling `start()` again resets history, previous values and state. Nodes and hooks stay as they are.

## Changing nodes at runtime

`add_node` returns a handle with `modify_node()` and `remove_node()`. Removing a node also removes its history and previous values. If a node removes itself, it finishes running first. Pointing at a removed node raises `NodeDoesNotExistError`.

## Errors

All library errors subclass `MoreliaException`, including `NodeDoesNotExistError`, `NodeExistsError`, `CallbackTypeMissmatchError`, `HookDefinedError`, `HookNotDefinedError` and `HookTypeError`.

## Known limitations

- Going back onto a no-input node runs it again, which may send you straight forward.
- `q` and `quit` are reserved, so they cannot be entered as data. You can change what they do with `modify_input_hook`.

## Development

```bash
pip install pytest
pytest
```
