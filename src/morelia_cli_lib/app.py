from sys import stdin, stdout
from typing import IO, Any, Callable, Optional, Union, Unpack

from .app_data import (AppInterface, AppState, CallbackArgs, GlobalEventHook,
                       HookCallback, PrevReturnValues)
from .errors import (HookDefinedError, HookNotDefinedError,
                     InvalidInputException, MoreliaException,
                     NodeDoesNotExistError)
from .hooks import (MULTI_INPUT_HOOKS, NO_INPUT_HOOKS, SINGLE_INPUT_HOOKS,
                    HookType, get_signature, set_hooks_to_default)
from .morelina_types import (BaseState, InvalidInput, NodeReturn, NodeType,
                             NoFunction)
from .node_data import Node, NodeInterface
from .observer import Observer
from .utils import (add_to_dict_if_key_not_exists, call_func_if_not_none,
                    check_func_sig_if, get_value_from_dict_if_key_exists,
                    remove_from_dict_if_key_exists, update_dict_if_key_exists)

_NO_VALUE = object()  # lets None be passed to callbacks as a real value


class Quit(MoreliaException):
    """
    Raise to end the app. ``start()`` returns the given code.

    Usually raised from an input hook: ``raise Quit(0)``.
    """

    def __init__(self, code: int) -> None:
        super().__init__(code)


class NextNode(MoreliaException):
    """Raise from a callback or input hook to move forward in history."""

    def __init__(self) -> None:
        super().__init__(None)


class LastNode(MoreliaException):
    """Raise from a callback or input hook to move back in history."""

    def __init__(self) -> None:
        super().__init__(None)


def callback_matches_hook_type(func: HookCallback, _type: HookType) -> None:
    """Return True if func has the signature required by the hook type."""
    return _type.value.check_sig_eq(get_signature(func))


def default_quit_func(args: CallbackArgs, value: Any) -> None:
    """Built-in input hook for ``q`` and ``quit``: end the app with code 0."""
    raise Quit(0)


def default_edge_hist_func(
    args: CallbackArgs, value: Union[str, GlobalEventHook]
) -> None:
    """Built-in subscriber that reports hitting either end of history."""
    args.app_interface.output_value(
        f"At {
            "end" if value is GlobalEventHook.RIGHT_EDGE_OF_HISTORY else "beginning"} of history."
    )


class App:
    """
    A command-line app made of nodes, with navigable history.

    Register nodes with ``add_node``, attach callbacks through the returned
    NodeInterface, then call ``start``.
    """

    def __init__(
        self,
        init: Callable[[Unpack[dict[str, Any]]], BaseState],
        entry_point: str,
        update: Optional[HookCallback] = None,
        exit_: Optional[HookCallback] = None,
        input_stream: IO = stdin,
        **kwargs: Any,
    ) -> None:
        """
        Create the app and build its state.

        Args:
            init: Builds the state object. It is called now, and again on each
                later ``start()``. Required signature::

                    def init(**kwargs: Unpack[dict[str, Any]]) -> State

                where State is a subclass of BaseState.
            entry_point: Name of the first node. It may be added later, but must
                exist when ``start()`` is called.
            update: Optional. Runs after each node; the result is ignored::

                    def update(args: CallbackArgs[State]) -> bool

            exit_: Optional. Runs however the app ends::

                    def exit_(args: CallbackArgs[State]) -> None

            input_stream: Where input lines are read from.
            **kwargs: Passed to init.

        Raises:
            CallbackTypeMissmatchError: A callback has the wrong signature.
        """
        self._input_hooks: dict[str, HookCallback] = {
            "q": default_quit_func,
            "quit": default_quit_func,
        }
        self._event_hooks: dict[str, Observer] = dict()

        self._global_event_hooks: dict[GlobalEventHook, Observer] = {
            GlobalEventHook.BACK_HISTORY: Observer(),
            GlobalEventHook.FOWARD_HISTORY: Observer(),
            GlobalEventHook.LEFT_EDGE_OF_HISTORY: Observer(),
            GlobalEventHook.RIGHT_EDGE_OF_HISTORY: Observer(),
        }
        self._global_event_hooks[GlobalEventHook.LEFT_EDGE_OF_HISTORY].subscribe(
            "default", default_edge_hist_func
        )
        self._global_event_hooks[GlobalEventHook.RIGHT_EDGE_OF_HISTORY].subscribe(
            "default", default_edge_hist_func
        )

        check_func_sig_if(HookType.APP_INIT, init)
        check_func_sig_if(HookType.APP_UPDATE, update, update is not None)
        check_func_sig_if(HookType.APP_EXIT, exit_, exit_ is not None)

        self._init = init
        self._init_kwargs = kwargs
        self._entry_point = entry_point
        self._state = init(**kwargs)
        self._update = update
        self._exit = exit_
        self._node_hooks: dict[str, dict[str, HookCallback]] = dict()
        self._nodes: dict[str, Node] = dict()
        self._history: list[str] = [entry_point]
        self._input_stream = input_stream
        self._history_pointer = 0
        self._arrived = True  # whether the next node run should call enter
        self._running: Optional[str] = None
        self._pending_removal: set[str] = set()
        # unfinished multi-input values
        self._buffers: dict[str, list[Any]] = dict()
        self._started = False
        self._app_state = AppState()
        self._app_interface = AppInterface(self)

    def _set_hooks_to_default(self, name: str, _type: NodeType) -> None:
        """Create the empty callback slots for a node of the given type."""
        add_to_dict_if_key_not_exists(name, dict(), self._node_hooks)
        set_hooks_to_default(
            self._node_hooks,
            name,
            _type,
            NO_INPUT_HOOKS,
            SINGLE_INPUT_HOOKS,
            MULTI_INPUT_HOOKS,
        )

    def add_node(self, node: Node) -> NodeInterface:
        """
        Register a node.

        Args:
            node: The node to add. If ``node.prompt`` is a function it must be
                ``(args: CallbackArgs[State]) -> str``.

        Returns:
            A handle for adding callbacks to the node, changing or removing it.

        Raises:
            NodeExistsError: The name is already taken.
            CallbackTypeMissmatchError: The prompt function has the wrong signature.
        """
        check_func_sig_if(
            HookType.PROMPT,
            node.prompt,
            node.prompt is not None and not isinstance(node.prompt, str),
        )
        add_to_dict_if_key_not_exists(node.name, node, self._nodes)
        add_to_dict_if_key_not_exists(
            node.name, PrevReturnValues(), self._app_state.prev_return_values
        )
        self._set_hooks_to_default(node.name, node.type)
        return NodeInterface(self, node)

    def node_exists(self, name: str) -> bool:
        """Return True if a node with this name is registered."""
        if not isinstance(name, str):
            return False
        return name in self._nodes

    def add_input_hook(self, callback: HookCallback, *values: str) -> None:
        """
        Add a command that works at any prompt, handled before the node's parser.

        Args:
            value: The exact line that triggers the hook.
            callback: ``callback(args, value)``, where value is the typed line.
                The parameters must have these names. The signature is not
                checked and the result is ignored. It may raise NextNode,
                LastNode or Quit.

        Raises:
            HookDefinedError: A hook already exists for value.
        """
        for value in values:
            add_to_dict_if_key_not_exists(
                value, callback, self._input_hooks, HookDefinedError(value)
            )

    def modify_input_hook(self, value: str, callback: HookCallback) -> None:
        """
        Replace an input hook. See ``add_input_hook`` for the callback signature.

        Raises:
            HookNotDefinedError: No hook exists for value.
        """
        update_dict_if_key_exists(
            value, callback, self._input_hooks, HookNotDefinedError(value)
        )

    def remove_input_hook(self, value: str) -> None:
        """
        Remove an input hook.

        Raises:
            HookNotDefinedError: No hook exists for value.
        """
        remove_from_dict_if_key_exists(
            value, self._input_hooks, HookNotDefinedError(value)
        )

    def add_event_hook(self, name: str) -> None:
        """
        Create a custom event that can be subscribed to and notified.

        Raises:
            HookDefinedError: The event already exists.
        """
        add_to_dict_if_key_not_exists(
            name, Observer(), self._event_hooks, HookDefinedError(name)
        )

    def remove_event_hook(self, name: str) -> None:
        """
        Delete a custom event and its subscribers.

        Raises:
            HookNotDefinedError: The event does not exist.
        """
        remove_from_dict_if_key_exists(
            name, self._event_hooks, HookNotDefinedError(name)
        )

    def subscribe_event_hook(
        self,
        event_name: Union[str, GlobalEventHook],
        subject_name: str,
        func: HookCallback,
    ) -> None:
        """
        Call a function each time an event is notified.

        Args:
            event_name: A custom event name or a GlobalEventHook member.
            subject_name: A name for this subscription, unique within the event.
            func: Required signature::

                    def func(args: CallbackArgs[State],
                             value: Union[str, GlobalEventHook]) -> None

                value is the event that fired. The return annotation may be
                omitted. ``str | GlobalEventHook`` is not currently accepted.

        Raises:
            HookNotDefinedError: The event does not exist.
            SubjectExistsError: subject_name is already subscribed.
            CallbackTypeMissmatchError: func has the wrong signature.
        """
        check_func_sig_if(HookType.EVENT_HOOK, func)
        dict_ = (
            self._global_event_hooks
            if isinstance(event_name, GlobalEventHook)
            else self._event_hooks
        )
        hook = get_value_from_dict_if_key_exists(
            event_name, dict_, HookNotDefinedError(event_name)
        )
        hook.subscribe(subject_name, func)

    def modify_event_hook(
        self,
        event_name: Union[str, GlobalEventHook],
        subject_name: str,
        func: HookCallback,
    ) -> None:
        """
        Replace a subscriber. See ``subscribe_event_hook`` for the signature.

        Raises:
            HookNotDefinedError: The event does not exist.
            SubjectDoesNotExistsError: subject_name is not subscribed.
            CallbackTypeMissmatchError: func has the wrong signature.
        """
        check_func_sig_if(HookType.EVENT_HOOK, func)
        dict_ = (
            self._global_event_hooks
            if isinstance(event_name, GlobalEventHook)
            else self._event_hooks
        )
        hook = get_value_from_dict_if_key_exists(
            event_name, dict_, HookNotDefinedError(event_name)
        )
        hook.modify(subject_name, func)

    def unsubscribe_event_hook(
        self, event_name: Union[str, GlobalEventHook], subject_name: str
    ) -> None:
        """
        Remove a subscriber from an event.

        Raises:
            HookNotDefinedError: The event does not exist.
            SubjectDoesNotExistsError: subject_name is not subscribed.
        """
        dict_ = (
            self._global_event_hooks
            if isinstance(event_name, GlobalEventHook)
            else self._event_hooks
        )
        hook = get_value_from_dict_if_key_exists(
            event_name, dict_, HookNotDefinedError(event_name)
        )
        hook.unsubscribe(subject_name)

    def notify_event_hook(self, name: Union[str, GlobalEventHook]) -> None:
        """
        Call every subscriber of an event.

        Raises:
            HookNotDefinedError: The event does not exist.
        """
        dict_: dict[Union[str, GlobalEventHook], Observer] = (
            self._global_event_hooks
            if isinstance(name, GlobalEventHook)
            else self._event_hooks
        )
        hook: Observer = get_value_from_dict_if_key_exists(
            name, dict_, HookNotDefinedError(name)
        )
        self._call_func_with_args(hook.notify, name)

    # ---------------------------------------------------------------- removal

    def _remove_node(self, node: Node) -> None:
        """
        Remove a node, deferring deletion if it is currently running.

        Raises:
            NodeDoesNotExistError: The node has already been removed.
        """
        name = node.name
        if self._nodes.get(name) is not node or name in self._pending_removal:
            raise NodeDoesNotExistError(name)
        if name == self._running:
            self._pending_removal.add(name)  # deleted once it has finished
        else:
            self._delete_node(name, keep_current=True)

    def _delete_node(self, name: str, keep_current: bool) -> None:
        """
        Delete a node and its history.

        keep_current leaves the current history entry in place, so that removing
        the node about to run raises NodeDoesNotExistError instead of silently
        running a different one.
        """
        del self._nodes[name]
        del self._node_hooks[name]
        del self._app_state.prev_return_values[name]
        self._buffers.pop(name, None)

        current = self._history_pointer
        kept: list[str] = []
        pointer = 0
        for index, entry in enumerate(self._history):
            if entry == name and not (keep_current and index == current):
                if index == current:
                    self._arrived = True
                continue
            if index < current:
                pointer += 1
            kept.append(entry)
        self._history = kept
        self._history_pointer = max(0, min(pointer, len(kept) - 1))

    def _delete_pending(self) -> None:
        """Delete nodes that removed themselves while running."""
        while self._pending_removal:
            self._delete_node(self._pending_removal.pop(), keep_current=False)

    # ------------------------------------------------------------- navigation

    def _move(self, destination: Union[str, NodeReturn]) -> Optional[GlobalEventHook]:
        """
        Update history for a destination.

        Returns:
            The history event to notify, or None for a jump to a named node.

        Raises:
            Quit: The destination is NodeReturn.QUIT.
            NodeDoesNotExistError: The named node does not exist.
        """
        if destination is NodeReturn.QUIT:
            raise Quit(0)
        if destination is NodeReturn.NEXT_NODE:
            step, edge, moved = (
                1,
                GlobalEventHook.RIGHT_EDGE_OF_HISTORY,
                GlobalEventHook.FOWARD_HISTORY,
            )
        elif destination is NodeReturn.LAST_NODE:
            step, edge, moved = (
                -1,
                GlobalEventHook.LEFT_EDGE_OF_HISTORY,
                GlobalEventHook.BACK_HISTORY,
            )
        else:
            if destination not in self._nodes or destination in self._pending_removal:
                raise NodeDoesNotExistError(destination)
            # keep everything up to and including the current node
            self._history = self._history[: self._history_pointer + 1]
            self._history.append(destination)
            self._history_pointer = len(self._history) - 1
            self._arrived = True
            return None

        target = self._history_pointer + step
        if not 0 <= target < len(self._history):
            return edge
        self._history_pointer = target
        self._arrived = True
        return moved

    def _leave(self, destination: Union[str, NodeReturn]) -> None:
        """Leave the current node: move, clean up, then notify."""
        self._running = None
        event = self._move(destination)
        self._delete_pending()
        if event is not None:
            self.notify_event_hook(event)

    def get_current_node(self) -> Optional[str]:
        """Return the current node's name, or None if history is empty."""
        if not self._history:
            return None
        return self._history[self._history_pointer]

    # -------------------------------------------------------------- execution

    def _call_func_with_args(self, func: HookCallback, value: Any = _NO_VALUE) -> Any:
        """
        Call a callback with a fresh CallbackArgs, and value if one is given.

        Returns NoFunction.NO_FUNC if func is None.
        """
        args = {"args": CallbackArgs(
            self._state, self._app_state, self._app_interface)}
        if value is not _NO_VALUE:
            args["value"] = value
        return call_func_if_not_none(func, **args)

    def _handle_invalid_input(
        self, node: Node, hooks: dict[str, HookCallback], cur_input: str
    ) -> None:
        """Run on_invalid, or print the node's default message."""
        if (
            self._call_func_with_args(hooks["on_invalid"], cur_input)
            is NoFunction.NO_FUNC
        ):
            self._app_interface.output_value(node.default_on_invalid)

    def _get_single_input(self, node: Node, hooks: dict[str, HookCallback]) -> Any:
        """
        Prompt until a line parses, and return and record the parsed value.

        Input hooks are handled here. End of input raises Quit(0).
        """
        while True:
            prompt = node.prompt
            if callable(prompt):
                prompt = self._call_func_with_args(prompt)
            stdout.write(prompt or "")
            stdout.flush()

            line = self._input_stream.readline()
            if not line:  # end of input
                raise Quit(0)
            cur_input = line.strip("\n")

            if cur_input in self._input_hooks:
                self._call_func_with_args(
                    self._input_hooks[cur_input], cur_input)
                continue
            try:
                parsed = self._call_func_with_args(hooks["input"], cur_input)
            except InvalidInputException:
                parsed = InvalidInput
            if parsed is InvalidInput:
                self._handle_invalid_input(node, hooks, cur_input)
                continue

            if parsed is NoFunction.NO_FUNC:
                parsed = cur_input
            self._app_state.prev_return_values[node.name].add_value(parsed)
            return parsed

    def _get_multi_input(self, node: Node, hooks: dict[str, HookCallback]) -> list[Any]:
        # The buffer outlives navigation away, so it is restored on return.
        """
        Collect values until the update callback returns a false value.

        Unfinished values are kept if the user navigates away.
        """
        buf = self._buffers.setdefault(node.name, [])
        while True:
            buf.append(self._get_single_input(node, hooks))
            if not self._call_func_with_args(hooks["update"], buf):
                return self._buffers.pop(node.name, buf)

    def _check_update_callback(self, node: Node) -> None:
        """
        Check that a multi-input node has an update callback.

        Raises:
            MoreliaException: The callback is missing.
        """
        if (
            node.type is NodeType.MULTI_INPUT
            and self._node_hooks[node.name]["update"] is None
        ):
            raise MoreliaException(f"Node {node.name} has no update callback.")

    def _run_current_node(self) -> Union[str, NodeReturn]:
        """Run the current node and return where to go next."""
        if not self._history:  # the last node removed itself
            raise Quit(0)
        name = self.get_current_node()
        if (node := self._nodes.get(name)) is None:
            raise NodeDoesNotExistError(name)
        self._check_update_callback(node)
        hooks = self._node_hooks[name]
        self._running = name

        if self._arrived:
            self._arrived = False
            self._call_func_with_args(hooks["enter"])

        match node.type:
            case NodeType.NO_INPUT:
                value = False
            case NodeType.SINGLE_INPUT:
                value = self._get_single_input(node, hooks)
            case NodeType.MULTI_INPUT:
                value = self._get_multi_input(node, hooks)

        self._app_interface.output_value()
        destination = self._call_func_with_args(hooks["exit"], value)
        if destination is NoFunction.NO_FUNC or destination is None:
            destination = node.default_next_node
            if destination is None:
                destination = NodeReturn.QUIT
        return destination

    def _run(self) -> None:
        """Run nodes until an exception, such as Quit, ends the loop."""
        move = None  # set when NextNode or LastNode is raised
        while True:
            try:
                if move is None:
                    self._leave(self._run_current_node())
                    self._call_func_with_args(self._update)
                else:
                    destination, move = move, None
                    self._leave(destination)
            except NextNode:
                move = NodeReturn.NEXT_NODE
            except LastNode:
                move = NodeReturn.LAST_NODE

    def _reset(self) -> None:
        """Restart history and, after the first run, state and values."""
        if self._started:
            self._state = self._init(**self._init_kwargs)
            for name in self._app_state.prev_return_values:
                self._app_state.prev_return_values[name] = PrevReturnValues()
        self._started = True
        self._history = [self._entry_point]
        self._history_pointer = 0
        self._arrived = True
        self._buffers.clear()

    def start(self) -> int:
        """
        Run the app from the entry point until it ends.

        Nodes and hooks are kept between calls; history, previous values and
        state are reset.

        Returns:
            0 on a normal ending or end of input, 130 on Ctrl+C, or the code
            given to Quit. The process is not exited.

        Raises:
            NodeDoesNotExistError: A node that is needed is missing.
            MoreliaException: A multi-input node has no update callback.
            Exception: Anything raised by a callback, after exit_ has run.
        """
        self._reset()
        code = 0
        try:
            if self._entry_point not in self._nodes:
                raise NodeDoesNotExistError(self._entry_point)
            for node in self._nodes.values():
                self._check_update_callback(node)
            self._run()
        except Quit as e:
            code = e.args[0]
        except KeyboardInterrupt:
            code = 130
        finally:
            self._running = None
            self._delete_pending()
            self._call_func_with_args(self._exit)
        return code
