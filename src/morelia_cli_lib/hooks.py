from enum import Enum
from inspect import Parameter, Signature, signature
from types import NoneType, UnionType
from typing import Any, Callable, Union, Unpack, get_args, get_origin

from .app_data import CallbackArgs, GlobalEventHook
from .morelina_types import BaseState, NodeReturn, NodeType

NO_INPUT_HOOKS = ["enter", "exit"]
SINGLE_INPUT_HOOKS = ["input", "on_invalid"]
MULTI_INPUT_HOOKS = ["update"]


def set_hooks_to_default(
    hooks: dict[str, Any],
    name: str,
    _type: NodeType,
    no_input_hooks: list[str],
    single_input_hooks: list[str],
    multi_input_hooks: list[str],
) -> None:
    """Set every callback slot that applies to the node type to None."""
    for hook in no_input_hooks:
        hooks[name][hook] = None

    if _type is NodeType.SINGLE_INPUT or _type is NodeType.MULTI_INPUT:
        for hook in single_input_hooks:
            hooks[name][hook] = None

    if _type is NodeType.MULTI_INPUT:
        for hook in multi_input_hooks:
            hooks[name][hook] = None


def parse_generic(_input: str) -> str:
    """
    Reduce an annotation string to its class name, without type arguments.
    """
    _input = _input.removeprefix("<class '").removesuffix("'>")
    index = _input.find("[")
    if index == -1:
        return _input
    return _input[:index]


def get_signature(func: Callable) -> Signature:
    """signature() that also resolves string (postponed) annotations."""
    try:
        return signature(func, eval_str=True)
    except NameError:
        return signature(func)


def union_members(annotation: Any) -> tuple:
    """Return the types in a union, or the annotation alone as a tuple."""
    if get_origin(annotation) in (Union, UnionType):
        return get_args(annotation)
    return (NoneType if annotation is None else annotation,)


def check_annotations(
    p_para: tuple[int, Parameter],
    o_para: tuple[int, Parameter],
    allow_any: bool,
    base_check: bool,
    is_generic: bool = False,
) -> bool:

    """
    Compare a required parameter with a callback's parameter.

    Each parameter is a (name, Parameter) pair, so names must match too.
    """
    p_anno = p_para[1].annotation
    o_anno = o_para[1].annotation
    if is_generic and (parse_generic(str(p_anno)) == parse_generic(str(o_anno))):
        return True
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
    """A required callback signature and how strictly to check it."""
    def __init__(
        self,
        sig: Signature,
        check_base_class_map: dict[str, bool] = None,
        any_allowed_map: dict[str, bool] = None,
        is_generic_map: dict[str, bool] = None,
        kwargs: bool = False,
        allowed_returns: tuple = None,
    ) -> None:
        if check_base_class_map is None:
            check_base_class_map = dict()
        if any_allowed_map is None:
            any_allowed_map = dict()
        if is_generic_map is None:
            is_generic_map = dict()
        self.sig = sig
        self.check_base_class_map = check_base_class_map
        self.any_allowed_map = any_allowed_map
        self.is_generic_map = is_generic_map
        self.allowed_returns = allowed_returns

    def check_sig_eq(self, other: Signature) -> bool:
        """Return True if the signature satisfies this requirement."""
        if not len(other.parameters) == len(self.sig.parameters):
            return False
        for this_p, other_p in zip(
            self.sig.parameters.items(), other.parameters.items()
        ):
            base_check = self.check_base_class_map.get(this_p[0], False)
            allow_any = self.any_allowed_map.get(this_p[0], False)
            is_generic = self.is_generic_map.get(this_p[0], False)
            if check_annotations(this_p, other_p, allow_any, base_check, is_generic):
                continue
            else:
                return False

        returns = other.return_annotation
        if self.allowed_returns is not None:
            return all(m in self.allowed_returns for m in union_members(returns))
        allow_any = self.any_allowed_map.get("return_annotation", False)
        base_check = self.check_base_class_map.get("return_annotation", False)
        if base_check:
            return isinstance(returns, type) and issubclass(
                returns, self.sig.return_annotation
            )
        if not allow_any and (self.sig.return_annotation is Any or returns is Any):
            return False
        elif allow_any:
            return True
        return self.sig.return_annotation == returns


class HookType(Enum):
    """
    Every kind of callback, with its required signature.

    See the NodeInterface and App methods for what each one does.
    """
    ENTER = HookTypeSig(
        Signature(
            [
                Parameter(
                    "args",
                    Parameter.POSITIONAL_OR_KEYWORD,
                    annotation=CallbackArgs[BaseState],
                ),
            ],
            return_annotation=None,
        ),
        {"state": True},
        is_generic_map={"args": True},
    )
    EXIT = HookTypeSig(
        Signature(
            [
                Parameter(
                    "args",
                    Parameter.POSITIONAL_OR_KEYWORD,
                    annotation=CallbackArgs[BaseState],
                ),
                Parameter("value", Parameter.POSITIONAL_OR_KEYWORD,
                          annotation=Any),
            ],
            return_annotation=Union[str, NodeReturn],
        ),
        any_allowed_map={"value": True},
        is_generic_map={"args": True},
        allowed_returns=(str, NodeReturn, NoneType),
    )
    INPUT = HookTypeSig(
        Signature(
            [
                Parameter(
                    "args",
                    Parameter.POSITIONAL_OR_KEYWORD,
                    annotation=CallbackArgs[BaseState],
                ),
                Parameter("value", Parameter.POSITIONAL_OR_KEYWORD,
                          annotation=str),
            ],
            return_annotation=Any,
        ),
        any_allowed_map={"return_annotation": True},
        is_generic_map={"args": True},
    )
    ON_INVALID = HookTypeSig(
        Signature(
            [
                Parameter(
                    "args",
                    Parameter.POSITIONAL_OR_KEYWORD,
                    annotation=CallbackArgs[BaseState],
                ),
                Parameter("value", Parameter.POSITIONAL_OR_KEYWORD,
                          annotation=str),
            ],
            return_annotation=None,
        ),
        is_generic_map={"args": True},
    )
    UPDATE = HookTypeSig(
        Signature(
            [
                Parameter(
                    "args",
                    Parameter.POSITIONAL_OR_KEYWORD,
                    annotation=CallbackArgs[BaseState],
                ),
                Parameter("value", Parameter.POSITIONAL_OR_KEYWORD,
                          annotation=Any),
            ],
            return_annotation=bool,
        ),
        any_allowed_map={"value": True},
        is_generic_map={"args": True},
    )
    PROMPT = HookTypeSig(
        Signature(
            [
                Parameter(
                    "args",
                    Parameter.POSITIONAL_OR_KEYWORD,
                    annotation=CallbackArgs[BaseState],
                )
            ],
            return_annotation=str,
        ),
        is_generic_map={"args": True},
    )
    APP_UPDATE = HookTypeSig(
        Signature(
            [
                Parameter(
                    "args",
                    Parameter.POSITIONAL_OR_KEYWORD,
                    annotation=CallbackArgs[BaseState],
                )
            ],
            return_annotation=bool,
        ),
        {"value": True},
        is_generic_map={"args": True},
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
                    "args",
                    Parameter.POSITIONAL_OR_KEYWORD,
                    annotation=CallbackArgs[BaseState],
                )
            ],
            return_annotation=None,
        ),
        is_generic_map={"args": True},
    )
    APP_INPUT_HOOK = HookTypeSig(
        Signature(
            [
                Parameter(
                    "args",
                    Parameter.POSITIONAL_OR_KEYWORD,
                    annotation=CallbackArgs[BaseState],
                ),
                Parameter("value", Parameter.POSITIONAL_OR_KEYWORD,
                          annotation=Any),
            ],
            return_annotation=None,
        ),
        any_allowed_map={"value": True},
        is_generic_map={"args": True},
    )
    EVENT_HOOK = HookTypeSig(
        Signature(
            [
                Parameter(
                    "args",
                    Parameter.POSITIONAL_OR_KEYWORD,
                    annotation=CallbackArgs[BaseState],
                ),
                Parameter(
                    "value",
                    Parameter.POSITIONAL_OR_KEYWORD,
                    annotation=Union[str, GlobalEventHook],
                )
            ]
        ),
        is_generic_map={"args": True},
        allowed_returns=(NoneType, Signature.empty),
    )


"""
class Test(BaseState):
    pass


def test(args: CallbackArgs[Test], value: str) -> float:
    pass


print(HookType.INPUT.value.check_sig_eq(signature(test)))"""
