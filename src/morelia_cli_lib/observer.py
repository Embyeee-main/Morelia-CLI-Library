from typing import Any, Callable

from .app_data import CallbackArgs
from .errors import SubjectDoesNotExistsError, SubjectExistsError
from .utils import (add_to_dict_if_key_not_exists,
                   remove_from_dict_if_key_exists, update_dict_if_key_exists)


class Subject:
    """One subscriber: ``func(args, value)``."""
    def __init__(self, func: Callable[[CallbackArgs, Any], None]) -> None:
        self.func = func

    def notify(self, args: CallbackArgs, value: Any) -> None:
        """Call the subscriber."""
        self.func(args, value)


class Observer:
    """The subscribers of one event."""
    def __init__(self) -> None:
        self.subjects: dict[str, Subject] = dict()

    def notify(self, args: CallbackArgs, value: Any) -> None:
        # copy: a subscriber may subscribe or unsubscribe while being notified
        """Call every subscriber in the order they subscribed."""
        for subject in list(self.subjects.values()):
            subject.notify(args, value)

    def subscribe(self, name: str, func: Callable[[CallbackArgs, Any], None]) -> None:
        """Add a subscriber; raise SubjectExistsError if the name is taken."""
        add_to_dict_if_key_not_exists(
            name, Subject(func), self.subjects, SubjectExistsError(name)
        )

    def modify(self, name: str, func: Callable[[CallbackArgs, Any], None]) -> None:
        """Replace a subscriber; raise SubjectDoesNotExistsError if absent."""
        update_dict_if_key_exists(
            name, Subject(func), self.subjects, SubjectDoesNotExistsError(name)
        )

    def unsubscribe(self, name: str) -> None:
        """Remove a subscriber; raise SubjectDoesNotExistsError if absent."""
        remove_from_dict_if_key_exists(
            name, self.subjects, SubjectDoesNotExistsError(name)
        )
