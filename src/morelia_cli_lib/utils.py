from enum import Enum, auto
from typing import Any, Callable

from errors import MoreliaException, NodeDoesNotExistError, NodeExistsError


class NoFunction(Enum):
    NO_FUNC = auto()


def call_func_if_not_none(func: Callable[[Any], Any], **kwargs) -> Any:
    if func is None:
        return NoFunction.NO_FUNC
    return func(**kwargs)


def add_to_dict_if_key_not_exists(
    key: str,
    value: Any,
    dict_: dict[str, Any],
    raises: MoreliaException = None,
) -> dict[str, Any]:
    if raises is None:
        raises = NodeExistsError(key)
    if key not in dict_:
        dict_[key] = value
    else:
        raise raises(key)
    return dict_


def remove_from_dict_if_key_exists(
    key: str, dict_: dict[str, Any], raises: MoreliaException = None
) -> dict[str, Any]:
    if raises is None:
        raises = NodeDoesNotExistError(key)
    if key in dict_:
        dict_.pop(key)
    else:
        raise raises(key)
    return dict_


def update_dict_if_key_exists(
    key: str,
    value: Any,
    dict_: dict[str, Any],
    raises: MoreliaException = None,
) -> dict[str, Any]:
    if raises is None:
        raises = NodeDoesNotExistError(key)
    if key in dict_:
        dict_[key] = value
    else:
        raise raises(key)
    return dict_
