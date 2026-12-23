from dataclasses import dataclass
from typing import Callable, Optional, Union

from .app_data import App, CallbackArgs
from .morelina_types import InvalidInput, NodeReturn
from .node_data import Node, NodeInterface, NodeType
from .user_utils import InputChecker


@dataclass
class Option:
    name: str
    goto: Union[str, NodeReturn]
    desc: str
    option_shortcut: str = None
    callback: Callable[[CallbackArgs, str], None] = None


def create_menu_node(
    app: App, name: str, *options: Option, input_prompt: str = "Type in an option: "
) -> NodeInterface:
    valid_inputs = []
    callbacks = dict()
    longest_name = 0
    for option in options:
        callbacks[option.name] = (option.goto, option.callback)
        valid_inputs.append(option.name)
        if option.option_shortcut is not None:
            valid_inputs.append(option.option_shortcut)
            callbacks[option.option_shortcut] = (option.goto, option.callback)
        name_len = len(option.name)
        longest_name = name_len if name_len > longest_name else longest_name

    prompt = "\n".join(
        f"{option.name.ljust(longest_name + 1)}{"(" + option.option_shortcut +
                                                ")" if option.option_shortcut is not None else ""}: {option.desc}"
        for option in options
    )
    prompt += "\n" + input_prompt

    input_checker = InputChecker(in_=valid_inputs)
    cur_node = app.add_node(Node(name, NodeType.SINGLE_INPUT, prompt))

    def parser(args: CallbackArgs, value: str) -> Optional[InvalidInput]:
        nonlocal input_checker
        value = value.strip().lower()
        return value if input_checker.check(value) else InvalidInput

    def on_exit(args: CallbackArgs, value: str) -> Union[str, NodeReturn]:
        nonlocal callbacks
        callback = callbacks.get(value)
        if callback[1] is not None:
            callback[1](args, value)
        return callback[0]

    cur_node.add_input_callback(parser)
    cur_node.add_exit_callback(on_exit)
    return cur_node
