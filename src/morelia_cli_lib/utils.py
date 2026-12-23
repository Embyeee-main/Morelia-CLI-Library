from enum import Enum, auto
from typing import Any, Callable

from .errors import MoreliaException, NodeDoesNotExistError, NodeExistsError, CallbackTypeMissmatchError
from .hooks import (MULTI_INPUT_HOOKS, NO_INPUT_HOOKS, SINGLE_INPUT_HOOKS,
                   HookType, get_signature)
from .morelina_types import NodeType, NoFunction


def call_func_if_not_none(func: Callable[[Any], Any], **kwargs) -> Any:
    """Call func, or return NoFunction.NO_FUNC if it is None."""
    if func is None:
        return NoFunction.NO_FUNC
    return func(**kwargs)


def add_to_dict_if_key_not_exists(
    key: str,
    value: Any,
    dict_: dict[str, Any],
    raises: MoreliaException = None,
) -> dict[str, Any]:
    """Add a new key; raise ``raises`` or NodeExistsError if present."""
    if key not in dict_:
        dict_[key] = value
    else:
        raise raises or NodeExistsError(key)
    return dict_


def remove_from_dict_if_key_exists(
    key: str, dict_: dict[str, Any], raises: MoreliaException = None
) -> dict[str, Any]:
    """Remove a key; raise ``raises`` or NodeDoesNotExistError if absent."""
    if key in dict_:
        dict_.pop(key)
    else:
        raise raises or NodeDoesNotExistError(key)
    return dict_


def update_dict_if_key_exists(
    key: str,
    value: Any,
    dict_: dict[str, Any],
    raises: MoreliaException = None,
) -> dict[str, Any]:
    """Replace a value; raise ``raises`` or NodeDoesNotExistError if absent."""
    if key in dict_:
        dict_[key] = value
    else:
        raise raises or NodeDoesNotExistError(key)
    return dict_


def get_value_from_dict_if_key_exists(
    key: str, dict_: dict[str, Any], raises: MoreliaException = None
) -> Any:
    """Return a value; raise ``raises`` or NodeDoesNotExistError if absent."""
    if key in dict_:
        return dict_[key]
    else:
        raise raises or NodeDoesNotExistError(key)


def hook_matches_node_type(node_type: NodeType, hook_type: HookType) -> bool:
    """Return True if the node type supports the hook type."""
    hook_name = hook_type.name.lower()
    match node_type:
        case NodeType.NO_INPUT:
            valid_nodes = NO_INPUT_HOOKS
        case NodeType.SINGLE_INPUT:
            valid_nodes = NO_INPUT_HOOKS + SINGLE_INPUT_HOOKS
        case NodeType.MULTI_INPUT:
            valid_nodes = NO_INPUT_HOOKS + SINGLE_INPUT_HOOKS + MULTI_INPUT_HOOKS
        case _:
            raise TypeError("node type is not valid")
    return hook_name in valid_nodes


def check_func_sig_if(
    hook_type: HookType, func: Callable[[Any], Any], check: bool = True
) -> None:
    """
    Validate a callback's signature when check is true.

    Raises:
        CallbackTypeMissmatchError: The signature is wrong.
    """
    if check:
        sig = get_signature(func)
        if not hook_type.value.check_sig_eq(sig):
            raise CallbackTypeMissmatchError(sig, hook_type.value.sig)
