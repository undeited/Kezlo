#!/usr/bin/env python3
"""Offline symbolic worksheet solver with explicit, checkable solution steps.

Uses SymPy locally for symbolic algebra. No model or network API is called.
"""
from __future__ import annotations

import re
from typing import Any

try:
    import sympy as sp
    from sympy.parsing.sympy_parser import (
        parse_expr, standard_transformations, implicit_multiplication_application,
        convert_xor, rationalize,
    )
except Exception:  # pragma: no cover - surfaced as a clear capability status
    sp = None
    parse_expr = None

TRANSFORMATIONS = standard_transformations + (
    implicit_multiplication_application, convert_xor, rationalize,
)


def _normalise_math(text: str) -> str:
    value = (text or "").strip()
    replacements = {
        "−": "-", "–": "-", "×": "*", "·": "*", "÷": "/",
        "²": "**2", "³": "**3", "⁴": "**4", "π": "pi",
        "√": "sqrt", "≤": "<=", "≥": ">=", "≠": "!=",
    }
    for old, new in replacements.items():
        value = value.replace(old, new)
    value = re.sub(r"\b(times|multiplied by)\b", "*", value, flags=re.I)
    value = re.sub(r"\bdivided by\b", "/", value, flags=re.I)
    value = re.sub(r"\bplus\b", "+", value, flags=re.I)
    value = re.sub(r"\bminus\b", "-", value, flags=re.I)
    value = re.sub(r"\bequals?\b", "=", value, flags=re.I)
    value = re.sub(r"(?<=\d)\s+(?=[a-zA-Z])", "", value)
    value = re.sub(r"\s+", "", value)
    return value


def _safe_parse(expr: str):
    if sp is None or parse_expr is None:
        raise RuntimeError("SymPy is not installed. Run setup_local.py or install requirements-worksheet.txt.")
    if not expr or len(expr) > 180:
        raise ValueError("No clear mathematical expression was found.")
    if not re.fullmatch(r"[0-9A-Za-z+*/().^=<>!\-]+", expr):
        raise ValueError("The expression contains unsupported characters; check the recognized text.")
    if "__" in expr or any(word in expr.lower() for word in ("import", "lambda", "exec", "eval", "attribute")):
        raise ValueError("The expression contains unsupported syntax.")
    names = set(re.findall(r"[a-zA-Z]+", expr))
    allowed_names = {"pi", "sqrt", "sin", "cos", "tan", "log", "ln", "abs", "exp"}
    if names - allowed_names and any(len(name) > 1 for name in names - allowed_names):
        # Multi-character words are not allowed as implicit function calls.
        raise ValueError("Please check the OCR text: an unexpected word was mixed into the equation.")
    symbols = {name: sp.Symbol(name) for name in set(re.findall(r"[a-zA-Z]", expr)) if name not in {"p", "i"} and name != "s"}
    local = {
        **symbols, "pi": sp.pi, "sqrt": sp.sqrt, "sin": sp.sin, "cos": sp.cos,
        "tan": sp.tan, "log": sp.log, "ln": sp.log, "abs": sp.Abs, "exp": sp.exp,
    }
    global_dict = {
        "Integer": sp.Integer, "Float": sp.Float, "Rational": sp.Rational,
        "Symbol": sp.Symbol, "Add": sp.Add, "Mul": sp.Mul, "Pow": sp.Pow,
        "Equality": sp.Equality, "Tuple": sp.Tuple,
    }
    return parse_expr(
        expr, local_dict=local, global_dict=global_dict,
        transformations=TRANSFORMATIONS, evaluate=True,
    )


def _format(value: Any) -> str:
    return str(value) if isinstance(value, sp.Basic) else str(value)


def _extract_expression(raw: str) -> str:
    expr = re.sub(r"^\s*(?:(?:question|problem|number|no\.?|#)\s*)?\d{1,3}[.)]\s*", "", raw, flags=re.I)
    expr = re.sub(r"^\s*(?:question|problem|number|no\.?|#)\s*\d{1,3}\s*:\s*", "", expr, flags=re.I)
    expr = re.sub(r"\b(?:solve|simplify|evaluate|factor|expand|find|calculate|compute|what is|work out|determine)\b", " ", expr, flags=re.I)
    expr = re.sub(r"\b(?:for|the value of|the expression|the equation|the variable)\b", " ", expr, flags=re.I)
    expr = expr.strip(" ?.:;\n")
    # Prefer an explicit equation; otherwise prefer the strongest math-looking span.
    eq_match = re.search(r"([0-9A-Za-zπ√. ()+*/^×÷−\-]+=[0-9A-Za-zπ√. ()+*/^×÷−\-]+)", expr)
    if eq_match:
        return eq_match.group(1).strip()
    candidates = re.findall(r"[0-9A-Za-zπ√()+*/^×÷. \-]{3,140}", expr)
    candidates = [
        candidate.strip() for candidate in candidates
        if re.search(r"\d", candidate)
        and re.search(r"[+*/^=×÷\-]|\d\s*[a-zA-Z]|[a-zA-Z]\s*\d", candidate)
    ]
    return max(candidates, key=len) if candidates else expr


def _success(answer: str, steps: list[str], method: str, confidence: float = 0.94) -> dict:
    return {"ok": True, "answer": answer, "steps": steps, "method": method, "confidence": confidence}


def solve_math_question(question: str) -> dict:
    """Return an answer with transparent steps, or explicitly request review."""
    raw = str(question or "").strip()
    if not raw:
        return {"ok": False, "reason": "The question is empty."}
    low = raw.casefold()

    # Word-problem templates are handled before general symbolic parsing.
    percent = re.search(r"(-?\d+(?:\.\d+)?)\s*%\s*of\s*(-?\d+(?:\.\d+)?)", raw, re.I)
    if percent:
        rate, amount = map(float, percent.groups())
        answer = rate / 100.0 * amount
        shown = int(answer) if answer.is_integer() else round(answer, 8)
        return _success(str(shown), [
            f"Convert the percent to a decimal: {rate:g} / 100 = {rate/100:g}.",
            f"Multiply by the amount: {rate/100:g} × {amount:g} = {shown}.",
        ], "percentage", 0.99)

    rectangle = re.search(r"(?:rectangle|rectangular).{0,90}?(?:length|l)\s*(?:of|=|:)?\s*(\d+(?:\.\d+)?).{0,60}?(?:width|w)\s*(?:of|=|:)?\s*(\d+(?:\.\d+)?)", raw, re.I)
    if rectangle and re.search(r"area", low):
        length, width = map(float, rectangle.groups())
        answer = length * width
        shown = int(answer) if answer.is_integer() else round(answer, 8)
        return _success(str(shown), ["Use the area formula for a rectangle: A = length × width.", f"Substitute: A = {length:g} × {width:g} = {shown}."], "rectangle_area", 0.99)

    rectangle_perimeter = re.search(r"(?:rectangle|rectangular).{0,90}?(?:length|l)\s*(?:of|=|:)?\s*(\d+(?:\.\d+)?).{0,60}?(?:width|w)\s*(?:of|=|:)?\s*(\d+(?:\.\d+)?)", raw, re.I)
    if rectangle_perimeter and re.search(r"perimeter", low):
        length, width = map(float, rectangle_perimeter.groups())
        answer = 2 * (length + width)
        shown = int(answer) if answer.is_integer() else round(answer, 8)
        return _success(str(shown), ["Use the rectangle perimeter formula: P = 2l + 2w.", f"Substitute: P = 2({length:g}) + 2({width:g}) = {shown}."], "rectangle_perimeter", 0.99)

    circle = re.search(r"(?:circle|circular).{0,80}?(?:radius|r)\s*(?:of|=|:)?\s*(\d+(?:\.\d+)?)", raw, re.I)
    if circle and re.search(r"(?:area|circumference)", low):
        radius = sp.Rational(circle.group(1))
        if "circumference" in low:
            answer = 2 * sp.pi * radius
            radius_display = str(radius)
            return _success(str(sp.simplify(answer)), ["Use C = 2πr.", f"Substitute r = {radius_display}: C = 2π({radius_display}) = {sp.simplify(answer)} ≈ {float(answer):.4f}."], "circle_circumference", 0.98)
        answer = sp.pi * radius**2
        radius_display = str(radius)
        return _success(str(sp.simplify(answer)), ["Use A = πr².", f"Substitute r = {radius_display}: A = π({radius_display})² = {sp.simplify(answer)} ≈ {float(answer):.4f}."], "circle_area", 0.98)

    slope = re.search(r"slope.{0,100}?\(?\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*\)?.{0,60}?(?:and|to).{0,30}?\(?\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*\)?", raw, re.I)
    if slope:
        x1, y1, x2, y2 = map(float, slope.groups())
        if x2 == x1:
            return _success("undefined", ["Use m = (y₂ - y₁) / (x₂ - x₁).", "The x-coordinates are equal, so the line is vertical and its slope is undefined."], "slope", 0.99)
        value = (y2 - y1) / (x2 - x1)
        shown = int(value) if value.is_integer() else round(value, 8)
        return _success(str(shown), ["Use the slope formula: m = (y₂ - y₁) / (x₂ - x₁).", f"Substitute: m = ({y2:g} - {y1:g}) / ({x2:g} - {x1:g}) = {shown}."], "slope", 0.98)

    triangle = re.search(r"(?:triangle|triangular).{0,90}?(?:base|b)\s*(?:of|=|:)?\s*(\d+(?:\.\d+)?).{0,60}?(?:height|h)\s*(?:of|=|:)?\s*(\d+(?:\.\d+)?)", raw, re.I)
    if triangle and re.search(r"area", low):
        base, height = map(float, triangle.groups())
        answer = base * height / 2
        shown = int(answer) if answer.is_integer() else round(answer, 8)
        return _success(str(shown), ["Use the triangle area formula: A = ½ × base × height.", f"Substitute: A = ½ × {base:g} × {height:g} = {shown}."], "triangle_area", 0.99)

    average = re.search(r"(?:mean|average)\s+(?:of\s+)?([\d.,\s]+)", raw, re.I)
    if average:
        values = [float(item) for item in re.findall(r"-?\d+(?:\.\d+)?", average.group(1))]
        if len(values) >= 2:
            answer = sum(values) / len(values)
            shown = int(answer) if answer.is_integer() else round(answer, 8)
            return _success(str(shown), [f"Add the values: {' + '.join(map(str, values))} = {sum(values):g}.", f"Divide by the {len(values)} values: {sum(values):g} / {len(values)} = {shown}."], "mean", 0.97)

    # Solve ordinary two-equation systems from a line such as
    # "Solve the system: 2x + y = 7; x - y = 2".
    if re.search(r"\b(system|simultaneous equations)\b", low):
        system_text = re.split(r"[:：]", raw, maxsplit=1)[-1]
        pieces = [part.strip(" .;\n") for part in re.split(r"[;\n]+|\band\b", system_text, flags=re.I) if "=" in part]
        equations = []
        try:
            for piece in pieces[:4]:
                left_text, right_text = piece.split("=", 1)
                left, right = _safe_parse(_normalise_math(left_text)), _safe_parse(_normalise_math(right_text))
                equations.append(sp.Eq(left, right))
            symbols = sorted(set().union(*(equation.free_symbols for equation in equations)), key=lambda item: item.name)
            if len(equations) >= 2 and len(symbols) >= 2:
                solutions = sp.solve(equations, symbols, dict=True)
                if solutions:
                    first = solutions[0]
                    answer = ", ".join(f"{symbol} = {sp.simplify(first[symbol])}" for symbol in symbols if symbol in first)
                    steps = ["Write the two equations as a system:"]
                    steps.extend(f"  {sp.sstr(equation.lhs)} = {sp.sstr(equation.rhs)}" for equation in equations)
                    steps.append(f"Solve the system simultaneously: {answer}.")
                    return _success(answer, steps, "linear_system", 0.96)
                return _success("No solution", ["Set the equations equal as a system.", "The system has no common solution."], "linear_system", 0.94)
        except Exception:
            # Fall through to the safe single-expression parser; do not guess.
            pass

    # Extract and parse a symbolic equation or expression.
    expr = _normalise_math(_extract_expression(raw))
    if not re.search(r"\d", expr):
        return {"ok": False, "reason": "No clear numeric or algebraic expression was detected. Check the crop or recognized symbols."}

    try:
        if "=" in expr:
            left_text, right_text = expr.split("=", 1)
            left, right = _safe_parse(left_text), _safe_parse(right_text)
            difference = sp.expand(left - right)
            equation = sp.Eq(left, right)
            variables = sorted(equation.free_symbols, key=lambda item: item.name)
            if not variables:
                is_true = bool(sp.simplify(difference) == 0)
                return _success(
                    "True" if is_true else "False",
                    [f"Evaluate the left side: {sp.simplify(left)}.", f"Evaluate the right side: {sp.simplify(right)}.", f"The statement is {'true' if is_true else 'false'} because the two sides {'are equal' if is_true else 'are not equal'}."] ,
                    "equation_check", 0.98,
                )
            variable = variables[0]
            solutions = sp.solve(equation, variable)
            if not solutions:
                return _success("No solution", [f"Set the two sides equal: {str(equation)}.", "The equation has no value of the variable that makes both sides equal."], "symbolic_equation", 0.95)
            if len(variables) > 1:
                simultaneous = sp.solve(equation, variables, dict=True)
                if simultaneous:
                    answer = ", ".join(f"{name} = {value}" for name, value in simultaneous[0].items())
                else:
                    answer = "; ".join(f"{variable} = {solution}" for solution in solutions)
                return _success(answer, [f"Start with: {str(equation)}.", f"Solve the equation for its variables: {answer}."], "symbolic_equation", 0.91)

            equation_display = f"{sp.sstr(left)} = {sp.sstr(right)}"
            poly = sp.Poly(difference, variable)
            degree = poly.degree()
            if degree == 1:
                coefficient = sp.simplify(poly.coeff_monomial(variable))
                constant = sp.simplify(poly.coeff_monomial(1))
                rhs = sp.simplify(-constant)
                steps = [f"Start with: {equation_display}.", f"Move the variable terms to one side and constants to the other: {str(coefficient * variable)} = {str(rhs)}."]
                if coefficient not in (1, -1):
                    steps.append(f"Divide both sides by {coefficient}: {variable} = {sp.simplify(rhs / coefficient)}.")
                else:
                    steps.append(f"Isolate the variable: {variable} = {sp.simplify(rhs / coefficient)}.")
                answer = f"{variable} = {sp.simplify(rhs / coefficient)}"
                return _success(answer, steps, "linear_equation", 0.99)
            if degree == 2:
                factored = sp.factor(difference)
                discriminant = sp.discriminant(difference, variable)
                steps = [f"Start with: {equation_display}.", f"Move all terms to one side: {str(difference)} = 0."]
                if factored != difference:
                    steps.append(f"Factor: {str(factored)} = 0.")
                else:
                    a, b, c = poly.all_coeffs()
                    steps.append(f"Use the quadratic formula with a = {a}, b = {b}, c = {c}: x = (-b ± √(b² - 4ac)) / (2a). The discriminant is {discriminant}.")
                answer = f"{variable} = " + ", ".join(str(item) for item in solutions)
                steps.append(f"The solution(s) are {answer}.")
                return _success(answer, steps, "quadratic_equation", 0.98)
            answer = f"{variable} = " + ", ".join(str(item) for item in solutions)
            return _success(answer, [f"Start with: {equation_display}.", f"Solve for {variable}: {answer}."], "symbolic_equation", 0.93)

        expression = _safe_parse(expr)
        if re.search(r"\bfactor\b", low):
            result = sp.factor(expression)
            return _success(str(result), [f"Rewrite the expression as a product of factors: {result}."], "factor", 0.96)
        if re.search(r"\bexpand\b", low):
            result = sp.expand(expression)
            return _success(str(result), [f"Distribute multiplication and combine terms: {result}."], "expand", 0.96)
        if re.search(r"\bsimplify\b", low):
            result = sp.simplify(expression)
            return _success(str(result), [f"Combine like terms and simplify: {result}."], "simplify", 0.96)
        result = sp.simplify(expression)
        return _success(str(result), [f"Expression: {str(expression)}.", "Apply order of operations: parentheses, exponents, multiplication/division, then addition/subtraction.", f"Result: {result}."], "arithmetic", 0.97)
    except Exception as exc:
        return {"ok": False, "reason": f"Could not safely solve the recognized expression: {str(exc)[:180]}"}
