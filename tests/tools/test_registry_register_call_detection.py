"""Hermetic contract tests for the pure ``_is_registry_register_call`` AST helper.

``tools.registry`` discovers self-registering tool modules by AST-parsing their
source and looking for top-level ``registry.register(...)`` call expressions.
The syntactic predicate that decides whether a single statement qualifies is
``_is_registry_register_call``: it takes an :mod:`ast` node, performs no I/O,
and returns a boolean.  These tests pin down that predicate's boundary — the
exact call shape it accepts and the near misses it rejects — without importing
any tool modules or touching the filesystem.
"""

import ast

import pytest

from tools.registry import _is_registry_register_call


def _expr(source: str):
    """Parse a single statement and return its top-level AST node."""
    return ast.parse(source).body[0]


class TestRegistryRegisterCallAccepted:
    """The canonical ``registry.register(...)`` expression statement."""

    def test_no_arguments(self):
        assert _is_registry_register_call(_expr("registry.register()")) is True

    def test_keyword_arguments(self):
        node = _expr("registry.register(name='x', toolset='t', schema={}, handler=h)")
        assert _is_registry_register_call(node) is True

    def test_positional_arguments(self):
        assert _is_registry_register_call(_expr("registry.register('x', 't', {}, h)")) is True

    def test_starred_and_double_starred_arguments(self):
        node = _expr("registry.register(*args, **kwargs)")
        assert _is_registry_register_call(node) is True

    def test_whitespace_and_comments_are_irrelevant(self):
        node = _expr("registry . register (  # trailing comment\n  'x' )")
        assert _is_registry_register_call(node) is True

    def test_nested_in_a_function_body_is_still_a_matching_node(self):
        # The helper inspects the shape of one node; it does not care where
        # that node came from (the `top-level only` rule lives in the caller).
        func = ast.parse("def f():\n    registry.register(name='x')\n").body[0]
        assert _is_registry_register_call(func.body[0]) is True


class TestRegistryRegisterCallRejected:
    """Near-miss syntaxes must not be mistaken for registrations."""

    @pytest.mark.parametrize(
        "source",
        [
            "registry.register",                 # attribute reference, not a call
            "other.register(name='x')",          # wrong receiver name
            "registry.deregister(name='x')",     # wrong method name
            "registry.Register(name='x')",       # method name is case-sensitive
            "registry.registerx(name='x')",      # not an exact attribute match
            "register(name='x')",                # bare function, not an attribute
            "foo.registry.register(name='x')",   # receiver is an attribute, not a Name
            "registry().register(name='x')",     # receiver is itself a call
            "x = registry.register(name='x')",   # assignment, not an expression stmt
            "result: object = registry.register()",  # annotated assignment
        ],
    )
    def test_rejects_near_miss_expression(self, source):
        assert _is_registry_register_call(_expr(source)) is False

    def test_rejects_await_expression(self):
        # An Await statement is an Expr whose .value is an Await, not a Call.
        func = ast.parse("async def f():\n    await registry.register(name='x')\n").body[0]
        assert _is_registry_register_call(func.body[0]) is False

    def test_accepts_parenthesized_call(self):
        # Parentheses are erased by the parser: this is still Expr(Call).
        assert _is_registry_register_call(_expr("(registry.register(name='x'))")) is True

    def test_rejects_non_expression_statement_nodes(self):
        func = ast.parse("def registry():\n    pass\n").body[0]
        assert _is_registry_register_call(func) is False
        assert _is_registry_register_call(ast.parse("pass").body[0]) is False

    def test_rejects_decorator_call_node(self):
        # A decorator's value is a Call node directly, not wrapped in Expr.
        func = ast.parse("@registry.register(name='x')\ndef f():\n    pass\n").body[0]
        decorator_call = func.decorator_list[0]
        assert isinstance(decorator_call, ast.Call)
        assert _is_registry_register_call(decorator_call) is False

    def test_rejects_return_statement(self):
        func = ast.parse("def f():\n    return registry.register(name='x')\n").body[0]
        assert _is_registry_register_call(func.body[0]) is False


class TestRegistryRegisterCallNonAstInputs:
    """Defensive behaviour for non-AST inputs (all should degrade to False)."""

    @pytest.mark.parametrize("value", [None, "registry.register()", 42, [], {}])
    def test_non_ast_objects_return_false(self, value):
        assert _is_registry_register_call(value) is False
