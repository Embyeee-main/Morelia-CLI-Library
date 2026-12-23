from dataclasses import dataclass
from typing import Any, Union, Unpack

from app import App
from app_data import CallbackArgs
from morelina_types import BaseState, InvalidInput, NodeReturn, NodeType
from node_data import Node
from errors import InvalidInputException

OP_MAP = {
    "+": lambda x, y: x + y,
    "-": lambda x, y: x - y,
    "*": lambda x, y: x * y,
    "/": lambda x, y: x / y,
}


class State(BaseState):
    def __init__(self) -> None:
        self.result_history = []


def init(**kwargs: Unpack[dict[str, Any]]) -> State:
    return State()


def print_history(args: CallbackArgs[State], value: Any) -> None:
    num_1_history = args.app_state.prev_return_values["num_1"].prev_values
    num_2_history = args.app_state.prev_return_values["num_2"].prev_values
    op_history = args.app_state.prev_return_values["op"].prev_values
    res_history = args.state.result_history

    if len(res_history) == 0:
        return

    buf = ["Result history:"]
    for num_1, num_2, op, res in zip(
        num_1_history, num_2_history, op_history, res_history
    ):
        buf.append(f"{num_1} {op} {num_2} = {res}")
    args.app_interface.output_value("\n".join(buf))


def exit_(args: CallbackArgs[State]) -> None:
    print_history(args, None)


def num_2_prompt(args: CallbackArgs[State]) -> str:
    num_1 = args.app_state.prev_return_values["num_1"].get_latest_value()
    return f"First num is {num_1}, type a second number: "


def num_2_exit(args: CallbackArgs[State], value: Any) -> Union[str, NodeReturn]:
    num_1 = args.app_state.prev_return_values["num_1"].get_latest_value()
    op = args.app_state.prev_return_values["op"].get_latest_value()
    res = OP_MAP[op](num_1, value)
    args.app_interface.output_value(f"{num_1} {op} {value} = {res}")
    args.state.result_history.append(res)
    return "continue"


def convert_float(args: CallbackArgs[State], value: str) -> float:
    try:
        return float(value)
    except ValueError:
        raise InvalidInputException(value)


def convert_float_no_zero(args: CallbackArgs[State], value: str) -> float:
    op = args.app_state.prev_return_values["op"].get_latest_value()
    if (val := convert_float(args, value)) == 0 and op == "/":
        return InvalidInput
    return val


def float_conversion_error(args: CallbackArgs[State], value: str) -> None:
    args.app_interface.output_value(f"{value} cannot be parsed as a float.")


def float_conversion_error_no_zero(args: CallbackArgs[State], value: str) -> None:
    try:
        if float(value) == 0:
            args.app_interface.output_value("Second number cannot be zero.")
    except ValueError:
        args.app_interface.output_value(f"{value} cannot be parsed as a float.")


def parse_yes_no(args: CallbackArgs[State], value: str) -> bool:
    return True if value == "y" else False if value == "n" else InvalidInput


def parse_op(args: CallbackArgs[State], value: str) -> str:
    return value if value in list(OP_MAP.keys()) else InvalidInput


def continue_exit_callback(
    args: CallbackArgs[State], value: bool
) -> Union[str, NodeReturn]:
    return "num_1" if value else NodeReturn.QUIT


def main():
    app = App(init, "num_1", exit_=exit_)
    app.add_input_hook("history", print_history)

    num_1 = app.add_node(
        Node("num_1", NodeType.SINGLE_INPUT, "type any number: ", "op")
    )
    num_1.add_input_callback(convert_float)
    num_1.add_on_invalid_callback(float_conversion_error)

    operator = app.add_node(
        Node("op", NodeType.SINGLE_INPUT, "Type in an operator (+, -, *, /): ", "num_2")
    )
    operator.add_input_callback(parse_op)

    num_2 = app.add_node(Node("num_2", NodeType.SINGLE_INPUT, num_2_prompt))
    num_2.add_input_callback(convert_float_no_zero)
    num_2.add_on_invalid_callback(float_conversion_error_no_zero)
    num_2.add_exit_callback(num_2_exit)

    continue_ = app.add_node(
        Node("continue", NodeType.SINGLE_INPUT, "Continue (y/n)? ", "num_1")
    )
    continue_.add_input_callback(parse_yes_no)
    continue_.add_exit_callback(continue_exit_callback)

    app.start()


if __name__ == "__main__":
    main()
