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
    """
    One step of an app.

    Attributes:
        name: Unique name, used to navigate to the node.
        type: SINGLE_INPUT, MULTI_INPUT or NO_INPUT.
        prompt: A string, None, or a function with the signature
            ``(args: CallbackArgs[State]) -> str``.
        default_next_node: Used when there is no exit callback or it returns
            None. If this is also None, the app ends.
        default_on_invalid: Printed for bad input when there is no
            on_invalid callback.
    """
    name: str
    type: NodeType
    prompt: Union[str, Callable[[CallbackArgs], str]]
    default_next_node: str = None
    default_on_invalid: str = "Input is invalid."


@dataclass
class NodeInterface:
    """
    Handle returned by ``App.add_node``.

    Every callback must name its parameters ``args`` (and ``value``) and
    carry the annotations shown on the matching ``add_*_callback`` method.
    Methods raise NodeDoesNotExistError once the node has been removed.
    """
    _app: App
    _node: Node

    def _hooks(self) -> dict[str, HookCallback]:
        """Return this node's callback slots, checking it still exists."""
        if self._app._nodes.get(self._node.name) is not self._node:
            raise NodeDoesNotExistError(self._node.name)
        return self._app._node_hooks[self._node.name]

    def _hook_name(self, _type: HookType) -> str:
        """
        Return the slot name for a hook type.

        Raises:
            HookTypeError: This node type does not support the hook.
        """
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
        """
        Change the node's settings. Arguments left as None are unchanged.

        Args:
            _type: New node type. Callbacks that still apply are kept.
            prompt: A string or ``(args: CallbackArgs[State]) -> str``.
            default_next_node: New default destination.
            default_on_invalid: New message for bad input.
            reset_hooks: Remove all of the node's callbacks.
            reset_prev_values: Forget the node's previous values.
        """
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
        """
        Remove the node, its history and its previous values.

        A node that removes itself finishes running first.
        """
        self._app._remove_node(self._node)

    def add_callback(self, callback: HookCallback, _type: HookType) -> None:
        """
        Attach a callback of the given type.

        The ``add_<type>_callback`` methods describe each required signature.

        Raises:
            HookTypeError: This node type does not support the hook.
            HookDefinedError: The node already has this callback.
            CallbackTypeMissmatchError: The signature is wrong.
        """
        hooks = self._hooks()
        hook_name = self._hook_name(_type)
        check_func_sig_if(_type, callback)
        if hooks[hook_name] is not None:
            raise HookDefinedError(hook_name)
        hooks[hook_name] = callback

    def remove_callback(self, _type: HookType) -> None:
        """
        Remove the callback of the given type.

        Raises:
            HookTypeError: This node type does not support the hook.
            HookNotDefinedError: There is no callback to remove.
        """
        hooks = self._hooks()
        hook_name = self._hook_name(_type)
        if hooks[hook_name] is None:
            raise HookNotDefinedError(hook_name)
        hooks[hook_name] = None

    def hook_defined(self, _type: HookType) -> bool:
        """Return True if a callback of this type is attached."""
        return self._hooks().get(_type.name.lower()) is not None

    def modify_callback(self, callback: HookCallback, _type: HookType) -> None:
        """
        Replace a callback. The old one is kept if the new one is rejected.

        Raises:
            HookTypeError: This node type does not support the hook.
            HookNotDefinedError: There is no callback to replace.
            CallbackTypeMissmatchError: The signature is wrong.
        """
        hooks = self._hooks()
        hook_name = self._hook_name(_type)
        if hooks[hook_name] is None:
            raise HookNotDefinedError(hook_name)
        check_func_sig_if(_type, callback)  # validate before replacing
        hooks[hook_name] = callback

    def add_enter_callback(self, callback: HookCallback) -> None:
        """
        Attach the enter callback.

        Required signature::

            def on_enter(args: CallbackArgs[State]) -> None

        Runs on arriving at the node, including by back or forward navigation,
        but not on retries. Works on every node type.

        Raises the same errors as add_callback.
        """
        self.add_callback(callback, HookType.ENTER)

    def add_input_callback(self, callback: HookCallback) -> None:
        """
        Attach the input callback.

        Required signature::

            def parse(args: CallbackArgs[State], value: str) -> Any

        value is the typed line, without the newline. The result is the parsed
        value. Return InvalidInput, or raise InvalidInputException(value), to
        ask again. The return annotation may be anything or omitted. For
        SINGLE_INPUT and MULTI_INPUT nodes.

        Raises the same errors as add_callback.
        """
        self.add_callback(callback, HookType.INPUT)

    def add_exit_callback(self, callback: HookCallback) -> None:
        """
        Attach the exit callback.

        Required signature::

            def on_exit(args: CallbackArgs[State], value: Any) -> str | NodeReturn | None

        value is the parsed value (SINGLE_INPUT), the list of values
        (MULTI_INPUT) or False (NO_INPUT). Its annotation may be anything. The
        return annotation is required and may be any mix of str, NodeReturn and
        None. Return a node name to go there, a NodeReturn member to move or
        quit, or None to use default_next_node. Works on every node type.

        Raises the same errors as add_callback.
        """
        self.add_callback(callback, HookType.EXIT)

    def add_on_invalid_callback(self, callback: HookCallback) -> None:
        """
        Attach the on_invalid callback.

        Required signature::

            def on_invalid(args: CallbackArgs[State], value: str) -> None

        value is the rejected line. It replaces default_on_invalid. For
        SINGLE_INPUT and MULTI_INPUT nodes.

        Raises the same errors as add_callback.
        """
        self.add_callback(callback, HookType.ON_INVALID)

    def add_update_callback(self, callback: HookCallback) -> None:
        """
        Attach the update callback.

        Required signature::

            def update(args: CallbackArgs[State], value: list) -> bool

        value is every value collected so far; its annotation may be anything.
        Return True to keep collecting or False to finish. For MULTI_INPUT
        nodes, which must have this callback.

        Raises the same errors as add_callback.
        """
        self.add_callback(callback, HookType.UPDATE)

    def modify_enter_callback(self, callback: HookCallback) -> None:
        """
        Replace the enter callback. See add_enter_callback for the signature.
        """
        self.modify_callback(callback, HookType.ENTER)

    def modify_input_callback(self, callback: HookCallback) -> None:
        """
        Replace the input callback. See add_input_callback for the signature.
        """
        self.modify_callback(callback, HookType.INPUT)

    def modify_exit_callback(self, callback: HookCallback) -> None:
        """
        Replace the exit callback. See add_exit_callback for the signature.
        """
        self.modify_callback(callback, HookType.EXIT)

    def modify_on_invalid_callback(self, callback: HookCallback) -> None:
        """
        Replace the on_invalid callback. See add_on_invalid_callback for the signature.
        """
        self.modify_callback(callback, HookType.ON_INVALID)

    def modify_update_callback(self, callback: HookCallback) -> None:
        """
        Replace the update callback. See add_update_callback for the signature.
        """
        self.modify_callback(callback, HookType.UPDATE)

    def remove_enter_callback(self) -> None:
        """Remove the enter callback."""
        self.remove_callback(HookType.ENTER)

    def remove_input_callback(self) -> None:
        """Remove the input callback."""
        self.remove_callback(HookType.INPUT)

    def remove_exit_callback(self) -> None:
        """Remove the exit callback."""
        self.remove_callback(HookType.EXIT)

    def remove_on_invalid_callback(self) -> None:
        """Remove the on_invalid callback."""
        self.remove_callback(HookType.ON_INVALID)

    def remove_update_callback(self) -> None:
        """Remove the update callback."""
        self.remove_callback(HookType.UPDATE)

