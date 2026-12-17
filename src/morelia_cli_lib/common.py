from typing import Any

from data import NodeType


def set_hooks_to_default(
    hooks: dict[str, Any],
    name: str,
    _type: NodeType,
    no_input_hooks: list[str],
    single_input_hooks: list[str],
    multi_input_hooks: list[str],
) -> None:
    for hook in no_input_hooks:
        hooks[name][hook] = None

    if _type is NodeType.SINGLE_INPUT or _type is NodeType.MULTI_INPUT:
        for hook in single_input_hooks:
            hooks[name][hook] = None

    if _type is NodeType.MULTI_INPUT:
        for hook in multi_input_hooks:
            hooks[name][hook] = None
