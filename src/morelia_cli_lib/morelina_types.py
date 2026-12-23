from enum import Enum, auto


class NodeType(Enum):
    """How a node reads input."""
    SINGLE_INPUT = auto()
    NO_INPUT = auto()
    MULTI_INPUT = auto()


class NodeReturn(Enum):
    """Destinations an exit callback can return besides a node name."""
    NEXT_NODE = auto()
    LAST_NODE = auto()
    QUIT = auto()


class NoFunction(Enum):
    """Marker meaning no callback was set."""
    NO_FUNC = auto()


class BaseState:
    """Base class for your app's state."""
    pass


class InvalidInput:
    """Return this class from an input callback to reject a line."""
    pass
