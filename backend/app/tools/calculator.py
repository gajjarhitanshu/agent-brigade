"""Safe arithmetic evaluator (AST walk; never eval())."""
import ast
import math
import operator as op

from pydantic import BaseModel, Field

from app.tools.registry import Tool, ToolContext, ToolError

_BIN = {ast.Add: op.add, ast.Sub: op.sub, ast.Mult: op.mul, ast.Div: op.truediv,
        ast.FloorDiv: op.floordiv, ast.Mod: op.mod, ast.Pow: op.pow}
_UNARY = {ast.UAdd: op.pos, ast.USub: op.neg}
_FUNCS = {"sqrt": math.sqrt, "abs": abs, "round": round, "min": min, "max": max,
          "floor": math.floor, "ceil": math.ceil, "log": math.log, "log10": math.log10}
_CONSTS = {"pi": math.pi, "e": math.e}
MAX_POW = 1000


def _eval(n: ast.AST) -> float:
    if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
        return n.value
    if isinstance(n, ast.Name) and n.id in _CONSTS:
        return _CONSTS[n.id]
    if isinstance(n, ast.UnaryOp) and type(n.op) in _UNARY:
        return _UNARY[type(n.op)](_eval(n.operand))
    if isinstance(n, ast.BinOp) and type(n.op) in _BIN:
        a, b = _eval(n.left), _eval(n.right)
        if isinstance(n.op, ast.Pow) and abs(b) > MAX_POW:
            raise ToolError(f"exponent too large (max {MAX_POW})")
        return _BIN[type(n.op)](a, b)
    if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in _FUNCS and not n.keywords:
        return _FUNCS[n.func.id](*[_eval(a) for a in n.args])
    raise ToolError("unsupported expression; use numbers, + - * / // % **, parentheses, "
                    + ", ".join(sorted(_FUNCS)) + ", pi, e")


def evaluate(expression: str) -> float:
    if len(expression) > 500:
        raise ToolError("expression too long")
    try:
        tree = ast.parse(expression.strip(), mode="eval")
        value = _eval(tree.body)
    except ToolError:
        raise
    except ZeroDivisionError:
        raise ToolError("division by zero") from None
    except (SyntaxError, ValueError, TypeError, OverflowError) as e:
        raise ToolError(f"cannot evaluate: {e}") from e
    return value


class CalcArgs(BaseModel):
    expression: str = Field(description="Arithmetic expression, e.g. '(12.5 * 4) / 3'")


async def _run(a: CalcArgs, ctx: ToolContext) -> float:
    return evaluate(a.expression)


calculator = Tool("calculator", "Evaluate an arithmetic expression exactly. Use for any math.", CalcArgs, _run)
