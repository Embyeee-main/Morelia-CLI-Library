from dataclasses import dataclass
from typing import Callable, Union

from .app_data import (App, BaseState, CallbackArgs,
                      HookCallback, PrevReturnValues)
from .errors import (HookDefinedError, HookNotDefinedError, HookTypeError,
                    NodeDoesNotExistError)
from .hooks import HookType
from .morelina_types import NodeType
from .utils import (check_func_sig_if, hook_matches_node_type,
                   update_dict_if_key_exists)


@dataclass
class Node:
    name: str
    type: NodeType
    prompt: Union[str, Callable[[CallbackArgs], str]]
    default_next_node: str = None
    default_on_invalid: str = "Input is invalid."


@dataclass
class NodeInterface:
    _app: App
    _node: Node

    def _hooks(self) -> dict[str, HookCallback]:
        if self._app._nodes.get(self._node.name) is not self._node:
            raise NodeDoesNotExistError(self._node.name)
        return self._app._node_hooks[self._node.name]

    def _hook_name(self, _type: HookType) -> str:
        if not hook_matches_node_type(self._node.type, _type):
            raise HookTypeError(str(_type), self._node.type.name)
        return _type.name.lower()

    def modify_node(
        self,
        _type: NodeType = None,
        prompt: Union[str, Callable[[BaseState], str]] = None,
        default_next_node: str = None,
        default_on_invalid: str = None,
        reset_hooks: bool = False,
        reset_prev_values: bool = False,
    ) -> None:
        old_hooks = self._hooks()
        check_func_sig_if(HookType.PROMPT, prompt, callable(prompt))
        type_changed = _type is not None and _type is not self._node.type

        changes = {
            "type": _type,
            "prompt": prompt,
            "default_next_node": default_next_node,
            "default_on_invalid": default_on_invalid,
        }
        for key, value in changes.items():
            if value is not None:
                setattr(self._node, key, value)

        if reset_hooks or type_changed:
            del self._app._node_hooks[self._node.name]
            self._app._set_hooks_to_default(self._node.name, self._node.type)
            if not reset_hooks:
                new_hooks = self._app._node_hooks[self._node.name]
                for key in new_hooks:
                    new_hooks[key] = old_hooks.get(key)
        if reset_prev_values:
            update_dict_if_key_exists(
                self._node.name,
                PrevReturnValues(),
                self._app._app_state.prev_return_values,
            )

    def remove_node(self) -> None:
        self._app._remove_node(self._node)

    def add_callback(self, callback: HookCallback, _type: HookType) -> None:
        hooks = self._hooks()
        hook_name = self._hook_name(_type)
        check_func_sig_if(_type, callback)
        if hooks[hook_name] is not None:
            raise HookDefinedError(hook_name)
        hooks[hook_name] = callback

    def remove_callback(self, _type: HookType) -> None:
        hooks = self._hooks()
        hook_name = self._hook_name(_type)
        if hooks[hook_name] is None:
            raise HookNotDefinedError(hook_name)
        hooks[hook_name] = None

    def hook_defined(self, _type: HookType) -> bool:
        return self._hooks().get(_type.name.lower()) is not None

    def modify_callback(self, callback: HookCallback, _type: HookType) -> None:
        hooks = self._hooks()
        hook_name = self._hook_name(_type)
        if hooks[hook_name] is None:
            raise HookNotDefinedError(hook_name)
        check_func_sig_if(_type, callback)  # validate before replacing
        hooks[hook_name] = callback

    def add_enter_callback(self, callback: HookCallback) -> None:
        self.add_callback(callback, HookType.ENTER)

    def add_input_callback(self, callback: HookCallback) -> None:
        self.add_callback(callback, HookType.INPUT)

    def add_exit_callback(self, callback: HookCallback) -> None:
        self.add_callback(callback, HookType.EXIT)

    def add_on_invalid_callback(self, callback: HookCallback) -> None:
        self.add_callback(callback, HookType.ON_INVALID)

    def add_update_callback(self, callback: HookCallback) -> None:
        self.add_callback(callback, HookType.UPDATE)

    def modify_enter_callback(self, callback: HookCallback) -> None:
        self.modify_callback(callback, HookType.ENTER)

    def modify_input_callback(self, callback: HookCallback) -> None:
        self.modify_callback(callback, HookType.INPUT)

    def modify_exit_callback(self, callback: HookCallback) -> None:
        self.modify_callback(callback, HookType.EXIT)

    def modify_on_invalid_callback(self, callback: HookCallback) -> None:
        self.modify_callback(callback, HookType.ON_INVALID)

    def modify_update_callback(self, callback: HookCallback) -> None:
        self.modify_callback(callback, HookType.UPDATE)

    def remove_enter_callback(self) -> None:
        self.remove_callback(HookType.ENTER)

    def remove_input_callback(self) -> None:
        self.remove_callback(HookType.INPUT)

    def remove_exit_callback(self) -> None:
        self.remove_callback(HookType.EXIT)

    def remove_on_invalid_callback(self) -> None:
        self.remove_callback(HookType.ON_INVALID)

    def remove_update_callback(self) -> None:
        self.remove_callback(HookType.UPDATE)

