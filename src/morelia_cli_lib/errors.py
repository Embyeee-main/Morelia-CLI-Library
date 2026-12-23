from typing import Any


class MoreliaException(Exception):
    """Base class for all library errors."""

    def __init__(self, args) -> None:
        super().__init__(args)


class NodeDoesNotExistError(MoreliaException):
    """A named node is not registered."""

    def __init__(self, name: str) -> None:
        super().__init__(f"Node {name} does not exist.")


class NodeExistsError(MoreliaException):
    """A node with this name is already registered."""

    def __init__(self, name: str) -> None:
        super().__init__(f"Node {name} already exists.")


class CallbackTypeMissmatchError(MoreliaException):
    """A callback does not have the required signature."""

    def __init__(self, func_sig, expected_sig) -> None:
        super().__init__(f"Callback sig is {
            str(func_sig)}, must be {str(expected_sig)}.")


class HookDefinedError(MoreliaException):
    """A hook or callback is already defined."""

    def __init__(self, hook: str) -> None:
        super().__init__(f"Hook {hook} already exists.")


class HookNotDefinedError(MoreliaException):
    """A hook or callback is not defined."""

    def __init__(self, hook: str) -> None:
        super().__init__(f"Hook {hook} does not exist.")


class HookTypeError(MoreliaException):
    """The node type does not support this callback."""

    def __init__(self, hook_type: str, node_type: str) -> None:
        super().__init__(f"Hook {hook_type} is not valid for node type {node_type}")


class InvalidInputException(MoreliaException):
    """Raise from an input callback to reject a line."""

    def __init__(self, _input: str) -> None:
        super().__init__(f"{_input} is invalid.")


class SubjectExistsError(MoreliaException):
    """An event already has a subscriber with this name."""

    def __init__(self, name: str) -> None:
        super().__init__(f"Subject {name} already exists")


class SubjectDoesNotExistsError(MoreliaException):
    """An event has no subscriber with this name."""

    def __init__(self, name: str) -> None:
        super().__init__(f"Subject {name} does not exist")


class ParseError(MoreliaException):
    def __init__(self, value: Any) -> None:
        super().__init__(str(value) + "could not be parsed.")
