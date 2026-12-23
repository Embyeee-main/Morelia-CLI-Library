"""Morelia: build interactive command-line apps out of nodes.

from morelia_cli_lib import App, Node, NodeType
"""

from .app import App, LastNode, NextNode, Quit
from .app_data import AppInterface, AppState, CallbackArgs, GlobalEventHook
from .errors import (CallbackTypeMissmatchError, HookDefinedError,
                     HookNotDefinedError, HookTypeError, InvalidInputException,
                     MoreliaException, NodeDoesNotExistError, NodeExistsError,
                     SubjectDoesNotExistsError, SubjectExistsError)
from .hooks import HookType
from .morelina_types import BaseState, InvalidInput, NodeReturn, NodeType
from .node_data import Node, NodeInterface
from .special_nodes import Option, create_menu_node
from .user_utils import InputChecker

__all__ = [
    # building an app
    "App",
    "Node",
    "NodeInterface",
    "NodeType",
    "BaseState",
    # used inside callbacks
    "CallbackArgs",
    "AppInterface",
    "AppState",
    "NodeReturn",
    "InvalidInput",
    "GlobalEventHook",
    "HookType",
    # control flow
    "NextNode",
    "LastNode",
    "Quit",
    # errors
    "MoreliaException",
    "InvalidInputException",
    "NodeDoesNotExistError",
    "NodeExistsError",
    "CallbackTypeMissmatchError",
    "HookDefinedError",
    "HookNotDefinedError",
    "HookTypeError",
    "SubjectExistsError",
    "SubjectDoesNotExistsError",
    # others
    "InputChecker",
    "Option",
    "create_menu_node"
]
