from enum import Enum, auto


class NodeType(Enum):
    SINGLE_INPUT = auto()
    NO_INPUT = auto()
    MULTI_INPUT = auto()


class NodeReturn(Enum):
    NEXT_NODE = auto()
    LAST_NODE = auto()
    QUIT = auto()


class NoFunction(Enum):
    NO_FUNC = auto()


class BaseState:
    pass


class InvalidInput:
    pass
