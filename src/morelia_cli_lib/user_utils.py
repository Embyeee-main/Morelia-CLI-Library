from dataclasses import dataclass
from re import match
from typing import Any, Callable, Generic, TypeVar, Unpack

from .errors import ParseError

T = TypeVar("T")


@dataclass
class InputChecker(Generic[T]):
    parser: Callable[[str], T] = None
    in_: list[T] = None
    not_in: list[T] = None
    type_: type = str
    regex: str = None
    callback: Callable[[T, Unpack[dict[str, Any]]], bool] = None

    def check(self, value: str, **kwargs: Any) -> bool:
        if self.parser is not None:
            value = self.parser(value)
            if self.regex is not None and isinstance(value, str):
                raise ParseError(value)
        return all(
            [
                (self.in_ is None or value in self.in_),
                (self.not_in is None or value not in self.not_in),
                (isinstance(value, self.type_)),
                (self.regex is None or match(self.regex, value)),
                (self.callback is None or self.callback(value, **kwargs)),
            ]
        )
