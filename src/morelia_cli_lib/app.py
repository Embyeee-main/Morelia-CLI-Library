from inspect import signature
from sys import stdin, stdout
from typing import IO, Any, Callable, Optional, Union, Unpack

from common import set_hooks_to_default
from data import (MULTI_INPUT_HOOKS, NO_INPUT_HOOKS, SINGLE_INPUT_HOOKS,
                  AppInterface, AppState, BaseState, CallbackArgs,
                  HookCallback, HookType, Node, NodeInterface, NodeReturn,
                  NodeType, PrevReturnValues)
from errors import (CallbackTypeMissmatchError, HookDefinedError,
                    HookNotDefinedError, MoreliaException,
                    NodeDoesNotExistError)
from utils import (NoFunction, add_to_dict_if_key_not_exists,
                   call_func_if_not_none, remove_from_dict_if_key_exists,
                   update_dict_if_key_exists)


class Quit(MoreliaException):
    def __init__(self, code: int) -> None:
        super().__init__(code)


def callback_matches_hook_type(func: HookCallback, _type: HookType) -> None:
    return _type.value.check_sig_eq(signature(func))


def generic_quit_func(args) -> None:
    raise Quit(0)


class App:
    def __init__(
        self,
        init: Callable[[Unpack[dict[str, Any]]], BaseState],
        entry_point: str,
        update: Optional[HookCallback] = None,
        exit_: Optional[HookCallback] = None,
        input_stream: IO = stdin,
        **kwargs: Any,
    ) -> None:
        self._input_hooks: dict[str, HookCallback] = {
            "q": generic_quit_func,
            "quit": generic_quit_func,
        }
        if not HookType.APP_INIT.value.check_sig_eq(signature(init)):
            raise CallbackTypeMissmatchError(
                signature(init), HookType.APP_INIT.value.sig
            )
        if update is not None:
            if not HookType.APP_UPDATE.value.check_sig_eq(signature(update)):
                raise CallbackTypeMissmatchError(
                    signature(update), HookType.APP_UPDATE.value.sig
                )
        if exit_ is not None:
            if not HookType.APP_EXIT.value.check_sig_eq(signature(exit_)):
                raise CallbackTypeMissmatchError(
                    signature(exit_), HookType.APP_EXIT.value.sig
                )

        self._state = init(**kwargs)
        self._update = update
        self._exit = exit_
        self._hooks: dict[str, dict[str, HookCallback]] = dict()
        self._nodes: dict[str, Node] = dict()
        self._history: list[str] = [entry_point]
        self._current_node = entry_point
        self._input_stream = input_stream
        self._history_pointer = 0
        self._app_state = AppState()
        self._app_interface = AppInterface(self)

    def _set_hooks_to_default(self, name: str, _type: NodeType) -> None:
        add_to_dict_if_key_not_exists(name, dict(), self._hooks)
        set_hooks_to_default(
            self._hooks,
            name,
            _type,
            NO_INPUT_HOOKS,
            SINGLE_INPUT_HOOKS,
            MULTI_INPUT_HOOKS,
        )

    def add_node(
        self,
        name: str,
        _type: NodeType,
        prompt: Union[str, Callable[[CallbackArgs], str]],
        default_next_node: str = None,
    ) -> NodeInterface:
        add_to_dict_if_key_not_exists(
            name, Node(_type, prompt, default_next_node), self._nodes
        )
        add_to_dict_if_key_not_exists(
            name, PrevReturnValues(), self._app_state.prev_return_values
        )
        self._set_hooks_to_default(name, _type)
        return NodeInterface(self, name)

    def modify_node(
        self,
        name: str,
        _type: NodeType,
        prompt: Union[str, Callable[[BaseState], str]],
        default_next_node: str = None,
        reset_hooks: bool = False,
        reset_prev_values: bool = False,
    ) -> None:
        update_dict_if_key_exists(
            name, Node(_type, prompt, default_next_node), self._nodes
        )
        if reset_hooks:
            remove_from_dict_if_key_exists(
                name, self._hooks, HookNotDefinedError(name))
            self._set_hooks_to_default(name, _type)
        if reset_prev_values:
            update_dict_if_key_exists(
                name, PrevReturnValues(), self._app_state.prev_return_values
            )

    def remove_node(self, name: str) -> None:
        remove_from_dict_if_key_exists(name, self._hooks)
        remove_from_dict_if_key_exists(name, self._nodes)
        remove_from_dict_if_key_exists(
            name, self._app_state.prev_return_values)
        new_history = []
        for node in self._history:
            if node == name:
                continue
            new_history.append(node)
        self._history = new_history

    def node_exists(self, name: str) -> bool:
        if not isinstance(name, str):
            return False
        return name in self._nodes

    def add_global_input_hook(self, value: str, callback: HookCallback) -> None:
        add_to_dict_if_key_not_exists(
            value, callback, self._input_hooks, HookDefinedError(value)
        )

    def modify_global_input_hook(self, value: str, callback: HookCallback) -> None:
        update_dict_if_key_exists(
            value, callback, self._input_hooks, HookNotDefinedError(value)
        )

    def remove_global_input_hook(self, value: str) -> None:
        remove_from_dict_if_key_exists(
            value, self._input_hooks, HookNotDefinedError(value)
        )

    def _set_node_as_next(self) -> None:
        if self._history_pointer + 1 >= len(self._history):
            return
        self._history_pointer += 1

    def _set_node_as_last(self) -> None:
        if self._history_pointer - 1 < 0:
            return
        self._history_pointer -= 1

    def _set_current_node(self, next_node: Union[str, NodeReturn]) -> None:
        if isinstance(next_node, str):
            if not self._history_pointer == len(self._history) - 1:
                self._history = self._history[: self._history_pointer]
            self._history_pointer = len(self._history)
            self._history.append(next_node)
            self._current_node = next_node
        elif next_node is NodeReturn.NEXT_NODE:
            self._set_node_as_next()
        elif next_node is NodeReturn.LAST_NODE:
            self._set_node_as_last()
        elif next_node not in self._nodes:
            raise NodeDoesNotExistError(next_node)

    def get_current_node(self) -> str:
        return self._history[self._history_pointer]

    def _call_func_with_args(self, func: HookCallback, value: Any = None) -> Any:
        args = (
            {
                "args": CallbackArgs(self._state, self._app_state, self._app_interface),
                "value": value,
            }
            if value is not None
            else {
                "args": CallbackArgs(self._state, self._app_state, self._app_interface)
            }
        )
        return call_func_if_not_none(func, **args)

    def _get_single_input(self, name: str, node: dict[str, Any]) -> Any:
        while True:
            prompt = self._nodes.get(name).prompt
            stdout.write(prompt if isinstance(
                prompt, str) else prompt(self._state))
            stdout.flush()
            cur_input = self._input_stream.readline().strip("\n")
            if cur_input in self._input_hooks:
                self._call_func_with_args(self._input_hooks[cur_input])
            parsed = call_func_if_not_none(
                node["input"], state=self._state, value=cur_input
            )
            if parsed is NoFunction.NO_FUNC:
                parsed = cur_input
            elif parsed is NodeReturn.INVALID_INPUT:
                self._call_func_with_args(node["on_invalid"], cur_input)
                continue
            return parsed

    def _init_node(self, name: str) -> dict[str, Any]:
        if (node := self._hooks.get(name)) is None:
            raise NodeDoesNotExistError(name)
        self._call_func_with_args(node["enter"])
        return node

    def _exit_node(self, name: str, node: dict[str, Any], parsed: Any) -> None:
        next_node = self._call_func_with_args(node["exit"], parsed)
        if isinstance(next_node, str) and not self.node_exists(next_node):
            raise NodeDoesNotExistError(name)
        elif next_node is NoFunction.NO_FUNC:
            n = self._nodes.get(name)
            if n.default_next_node is not None:
                next_node = n.default_next_node
            else:
                raise Quit(0)
        self._set_current_node(next_node)
        self._app_state.prev_return_values[name].add_value(parsed)

    def _call_no_input_node(self, name: str) -> None:
        node = self._init_node(name)
        next_node = self._call_func_with_args(node["exit"], False)
        self._set_current_node(next_node)

    def _call_single_input_node(self, name: str) -> None:
        node = self._init_node(name)
        parsed = self._get_single_input(name, node)
        self._exit_node(name, node, parsed)

    def _call_multi_input_node(self, name: str) -> None:
        node = self._init_node(name)
        buf = []
        while True:
            parsed = self._get_single_input(name, node)
            buf.append(parsed)
            quit_ = self._call_func_with_args(node["update"], buf)
            if quit_ is NoFunction.NO_FUNC:
                continue
            elif not quit_:
                break
        self._exit_node(name, node, parsed)

    def _call_current_node(self) -> None:
        match self._nodes.get((name := self._history[self._history_pointer])).type:
            case NodeType.NO_INPUT:
                self._call_no_input_node(name)
            case NodeType.SINGLE_INPUT:
                self._call_single_input_node(name)
            case NodeType.MULTI_INPUT:
                self._call_multi_input_node(name)

    def start(self) -> None:
        if self._current_node not in self._nodes:
            raise NodeDoesNotExistError(self._current_node)
        while True:
            try:
                self._call_current_node()
                self._call_func_with_args(self._update)
            except Quit as e:
                self._call_func_with_args(self._exit)
                exit(e.args[0])
            except KeyboardInterrupt:
                self._call_func_with_args(self._exit)
                exit(0)
            """except Exception as e:
                self._call_global_functions(self._exit)
                print(str(e))
                exit(-1)"""
