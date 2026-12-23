class MoreliaException(Exception):
    def __init__(self, args) -> None:
        super().__init__(args)


class NodeDoesNotExistError(MoreliaException):
    def __init__(self, name: str) -> None:
        super().__init__(f"Node {name} does not exist.")


class NodeExistsError(MoreliaException):
    def __init__(self, name: str) -> None:
        super().__init__(f"Node {name} already exists.")


class CallbackTypeMissmatchError(MoreliaException):
    def __init__(self, func_sig, expected_sig) -> None:
        super().__init__(f"Callback sig is {
            str(func_sig)}, must be {str(expected_sig)}.")


class HookDefinedError(MoreliaException):
    def __init__(self, hook: str) -> None:
        super().__init__(f"Hook {hook} already exists.")


class HookNotDefinedError(MoreliaException):
    def __init__(self, hook: str) -> None:
        super().__init__(f"Hook {hook} does not exist.")


class HookTypeError(MoreliaException):
    def __init__(self, hook_type: str, node_type: str) -> None:
        super().__init__(
            f"Hook {hook_type} is not valid for node type {node_type}")


class InvalidInputException(MoreliaException):
    def __init__(self, _input: str) -> None:
        super().__init__(f"{_input} is invalid.")


class SubjectExistsError(MoreliaException):
    def __init__(self, name: str) -> None:
        super().__init__(f"Subject {name} already exists")


class SubjectDoesNotExistsError(MoreliaException):
    def __init__(self, name: str) -> None:
        super().__init__(f"Subject {name} does not exist")
