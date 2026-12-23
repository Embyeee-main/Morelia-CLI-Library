from typing import Any, Callable

from .app_data import CallbackArgs
from .errors import SubjectDoesNotExistsError, SubjectExistsError
from .utils import (add_to_dict_if_key_not_exists,
                   remove_from_dict_if_key_exists, update_dict_if_key_exists)


class Subject:
    def __init__(self, func: Callable[[CallbackArgs, Any], None]) -> None:
        self.func = func

    def notify(self, args: CallbackArgs, value: Any) -> None:
        self.func(args, value)


class Observer:
    def __init__(self) -> None:
        self.subjects: dict[str, Subject] = dict()

    def notify(self, args: CallbackArgs, value: Any) -> None:
        # copy: a subscriber may subscribe or unsubscribe while being notified
        for subject in list(self.subjects.values()):
            subject.notify(args, value)

    def subscribe(self, name: str, func: Callable[[CallbackArgs, Any], None]) -> None:
        add_to_dict_if_key_not_exists(
            name, Subject(func), self.subjects, SubjectExistsError(name)
        )

    def modify(self, name: str, func: Callable[[CallbackArgs, Any], None]) -> None:
        update_dict_if_key_exists(
            name, Subject(func), self.subjects, SubjectDoesNotExistsError(name)
        )

    def unsubscribe(self, name: str) -> None:
        remove_from_dict_if_key_exists(
            name, self.subjects, SubjectDoesNotExistsError(name)
        )
