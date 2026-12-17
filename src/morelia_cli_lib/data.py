from dataclasses import dataclass
from enum import Enum, auto
from inspect import Parameter, Signature, signature
from typing import Any, Callable, Optional, Union, Unpack

from errors import (CallbackTypeMissmatchError, HookDefinedError,
                    HookNotDefinedError, NodeDoesNotExistError)
from utils import remove_from_dict_if_key_exists


class PrevReturnValues:
    def __init__(self) -> None:
        self.prev_values: list[Any] = []

    def add_value(self, value: Any) -> None:
        self.prev_values.append(value)

    def get_latest_value(self) -> Any:
        return self.prev_values[-1]


class AppState:
    def __init__(self) -> None:
        self.prev_return_values: dict[str, PrevReturnValues] = {}


class BaseState:
    pass


class App:
    pass


class NodeType(Enum):
    SINGLE_INPUT = auto()
    NO_INPUT = auto()
    MULTI_INPUT = auto()


class NodeReturn(Enum):
    NEXT_NODE = auto()
    LAST_NODE = auto()
    INVALID_INPUT = auto()


class HookType:
    pass


type HookCallback = Callable[[CallbackArgs, Optional[Any]], Any]


class AppInterface:
    def __init__(self, app: App) -> None:
        self._app = app

    def add_node(
        self, name: str, _type: NodeType, prompt: Union[str, Callable[[BaseState], str]]
    ) -> None:
        self._app.add_node(name, _type, prompt)

    def modify_node(
        self,
        name: str,
        _type: NodeType,
        prompt: Union[str, Callable[[BaseState], str]],
        reset_hooks: bool = False,
        reset_prev_values: bool = False,
    ) -> None:
        self._app.modify_node(name, _type, prompt,
                              reset_hooks, reset_prev_values)

    def remove_node(self, name: str) -> None:
        self._app.remove_node(name)

    def add_callback(
        self, node_name: str, callback: HookCallback, _type: HookType
    ) -> None:
        self._app.add_callback(node_name, callback, _type)

    def modify_callback(
        self, node_name: str, callback: HookCallback, _type: HookType
    ) -> None:
        self._app.modify_callback(node_name, callback, _type)

    def remove_callback(self, node_name: str, _type: HookType) -> None:
        self._app.remove_callback(node_name, _type)

    def add_global_input_hook(self, value: str, callback: HookCallback) -> None:
        self._app.add_global_input_hook(value, callback)

    def modify_global_input_hook(self, value: str, callback: HookCallback) -> None:
        self._app.modify_global_input_hook(value, callback)

    def remove_global_input_hook(self, value: str) -> None:
        self._app.remove_global_input_hook(value)

    def node_exists(self, name: str) -> bool:
        return self._app.node_exists(name)


@dataclass
class CallbackArgs:
    state: BaseState
    app_state: AppState
    app_interface: AppInterface


def check_annotations(
    p_para: tuple[int, Parameter],
    o_para: tuple[int, Parameter],
    allow_any: bool,
    base_check: bool,
) -> bool:
    p_anno = p_para[1].annotation
    o_anno = o_para[1].annotation
    if not p_para[0] == o_para[0]:
        return False
    if not allow_any and (p_anno is Any or o_anno is Any):
        return False
    elif allow_any:
        return True
    if base_check and (o_anno.__bases__[0] is not p_anno):
        return False
    elif base_check:
        return True
    if o_anno is not p_anno:
        return False
    return True


class HookTypeSig:
    def __init__(
        self,
        sig: Signature,
        check_base_class_map: dict[str, bool] = None,
        any_allowed_map: dict[str, bool] = None,
        kwargs: bool = False,
    ) -> None:
        if check_base_class_map is None:
            check_base_class_map = dict()
        if any_allowed_map is None:
            any_allowed_map = dict()
        self.sig = sig
        self.check_base_class_map = check_base_class_map
        self.any_allowed_map = any_allowed_map

    def check_sig_eq(self, other: Signature) -> bool:
        if not len(other.parameters) == len(self.sig.parameters):
            return False
        for this_p, other_p in zip(
            self.sig.parameters.items(), other.parameters.items()
        ):
            base_check = self.check_base_class_map.get(this_p[0], False)
            allow_any = self.any_allowed_map.get(this_p[0], False)
            if check_annotations(this_p, other_p, allow_any, base_check):
                continue
            else:
                return False

        allow_any = self.any_allowed_map.get("return_annotation", False)
        base_check = self.check_base_class_map.get("return_annotation", False)
        if base_check:
            return self.sig.return_annotation is other.return_annotation.__bases__[0]
        if not allow_any and (
            self.sig.return_annotation is Any or other.return_annotation is Any
        ):
            return False
        return self.sig.return_annotation is other.return_annotation


class HookType(Enum):
    ENTER = HookTypeSig(
        Signature(
            [
                Parameter(
                    "args", Parameter.POSITIONAL_OR_KEYWORD, annotation=CallbackArgs
                ),
            ],
            return_annotation=None,
        ),
        {"state": True},
    )
    EXIT = HookTypeSig(
        Signature(
            [
                Parameter(
                    "args", Parameter.POSITIONAL_OR_KEYWORD, annotation=CallbackArgs
                ),
                Parameter("value", Parameter.POSITIONAL_OR_KEYWORD,
                          annotation=Any),
            ],
            return_annotation=Union[str, NodeReturn],
        ),
        any_allowed_map={"value": True},
    )
    INPUT = HookTypeSig(
        Signature(
            [
                Parameter(
                    "args", Parameter.POSITIONAL_OR_KEYWORD, annotation=CallbackArgs
                ),
                Parameter("value", Parameter.POSITIONAL_OR_KEYWORD,
                          annotation=str),
            ],
            return_annotation=Any,
        ),
        {"return_annotation": True},
    )
    ON_INVALID = HookTypeSig(
        Signature(
            [
                Parameter(
                    "args", Parameter.POSITIONAL_OR_KEYWORD, annotation=CallbackArgs
                ),
                Parameter("value", Parameter.POSITIONAL_OR_KEYWORD,
                          annotation=str),
            ],
            return_annotation=None,
        ),
    )
    UPDATE = HookTypeSig(
        Signature(
            [
                Parameter(
                    "args", Parameter.POSITIONAL_OR_KEYWORD, annotation=CallbackArgs
                ),
                Parameter("value", Parameter.POSITIONAL_OR_KEYWORD,
                          annotation=Any),
            ],
            return_annotation=bool,
        ),
        {"value": True},
    )
    PROMPT = HookTypeSig(
        Signature(
            [
                Parameter(
                    "args", Parameter.POSITIONAL_OR_KEYWORD, annotation=CallbackArgs
                )
            ],
            return_annotation=str,
        ),
    )
    APP_UPDATE = HookTypeSig(
        Signature(
            [
                Parameter(
                    "args", Parameter.POSITIONAL_OR_KEYWORD, annotation=CallbackArgs
                )
            ],
            return_annotation=bool,
        ),
        {"value": True},
    )
    APP_INIT = HookTypeSig(
        Signature(
            [
                Parameter(
                    "kwargs", Parameter.KEYWORD_ONLY, annotation=Unpack[dict[str, Any]]
                )
            ],
            return_annotation=BaseState,
        ),
        check_base_class_map={"return_annotation": True},
    )
    APP_EXIT = HookTypeSig(
        Signature(
            [
                Parameter(
                    "args", Parameter.POSITIONAL_OR_KEYWORD, annotation=CallbackArgs
                )
            ],
            return_annotation=None,
        )
    )
    APP_INPUT_HOOK = HookTypeSig(
        Signature(
            [
                Parameter(
                    "args", Parameter.POSITIONAL_OR_KEYWORD, annotation=CallbackArgs
                )
            ],
            return_annotation=None,
        )
    )


@dataclass
class NodeInterface:
    _app: App
    node_name: str

    def add_callback(
        self,
        callback: HookCallback,
        _type: HookType,
    ) -> None:
        hook_name = _type.name.lower()
        if not _type.value.check_sig_eq(signature(callback)):
            raise CallbackTypeMissmatchError(
                signature(callback), _type.value.sig)
        if self._app._hooks[self.node_name][hook_name] is not None:
            raise HookDefinedError(hook_name)
        self._app._hooks[self.node_name][hook_name] = callback

    def remove_callback(self, _type: HookType) -> None:
        hook_name = _type.name.lower()
        remove_from_dict_if_key_exists(
            hook_name, self._hooks[self.node_name], HookNotDefinedError(
                hook_name)
        )

    def hook_defined(self, _type: HookType) -> bool:
        return self._app._hooks[self.node_name].get(_type.name.lower()) is None

    def modify_callback(
        self,
        callback: HookCallback,
        _type: HookType,
    ) -> None:
        if not self.hook_defined(_type):
            raise HookDefinedError(_type.name)
        self.remove_callback(_type)
        self.add_callback(callback, _type)


@dataclass
class Node:
    type: NodeType
    prompt: Union[str, Callable[[CallbackArgs], str]]
    default_next_node: str


class State(BaseState):
    pass


def test_func(stat: State, app_state: AppState, app_interface: AppInterface) -> None:
    pass
