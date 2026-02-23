# targeting_dsl.py
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from typing import Any, Literal, cast

from fastapi import status
from lark import Lark, Transformer, UnexpectedInput, v_args
from lark import Token as LarkToken

from app.core.exceptions import ApiHTTPException, ErrorCode

DSL_GRAMMAR = r"""
?start: expr

?expr: or_expr
?or_expr: and_expr (OR and_expr)*   -> or_chain
?and_expr: not_expr (AND not_expr)* -> and_chain

?not_expr: NOT not_expr             -> not_
        | atom

?atom: "(" expr ")"                 -> group
     | in_expr
     | comp_expr

comp_expr: IDENT COMP_OP value      -> comparison
in_expr: IDENT (not_in_op | in_op) list_value -> in_list
in_op: IN
not_in_op: NOT IN

list_value: "[" [value ("," value)*] "]"

?value: DATE             -> date
      | BOOL             -> bool
      | NUMBER           -> number
      | STRING           -> string

AND.2: /AND/i
OR.2: /OR/i
NOT.2: /NOT/i
IN.2: /IN/i

COMP_OP: "==" | "!=" | ">=" | ">" | "<=" | "<"

IDENT: /[a-zA-Z_][a-zA-Z0-9_]*(\.[a-zA-Z_][a-zA-Z0-9_]*)*/

BOOL: /true|false/i
DATE.3: /\d{4}-\d{2}-\d{2}/
NUMBER: /-?\d+(\.\d+)?/
STRING: /'([^'\\]|\\.)*'|\"([^\"\\]|\\.)*\"/

%import common.WS
%ignore WS
"""


# ============================================================
# Ошибки
# ============================================================


class DslErrorCode(StrEnum):
    DSL_PARSE_ERROR = "DSL_PARSE_ERROR"
    DSL_INVALID_FIELD = "DSL_INVALID_FIELD"
    DSL_INVALID_OPERATOR = "DSL_INVALID_OPERATOR"
    DSL_TYPE_MISMATCH = "DSL_TYPE_MISMATCH"
    DSL_INVALID_LIST = "DSL_INVALID_LIST"


def _http_422(
    code: DslErrorCode, message: str, *, pos: int | None = None, near: str | None = None
) -> ApiHTTPException:
    """Создает HTTP 422 с унифицированной структурой ошибки DSL."""
    return ApiHTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        code=ErrorCode.VALIDATION_FAILED,
        message=message,
        details={
            "code": code.value,
            "message": message,
            "pos": pos,
            "near": near,
        },
    )


# ============================================================
# AST
# ============================================================

ValueType = Literal["string", "number", "bool", "date"]
FieldType = Literal["string", "number", "bool", "date"]


@dataclass(frozen=True)
class AstNode: ...


@dataclass(frozen=True)
class And(AstNode):
    left: AstNode
    right: AstNode


@dataclass(frozen=True)
class Or(AstNode):
    left: AstNode
    right: AstNode


@dataclass(frozen=True)
class Not(AstNode):
    node: AstNode


@dataclass(frozen=True)
class Comparison(AstNode):
    field: str
    operator: str
    value_type: ValueType
    value: str
    position: int


@dataclass(frozen=True)
class InList(AstNode):
    field: str
    negated: bool
    value_type: ValueType
    values: list[str]
    position: int


# ============================================================
# Конфиг таргетинга
# - fields: допустимые имена полей и их типы
# ============================================================


@dataclass(frozen=True)
class TargetingDslConfig:
    fields: dict[str, FieldType]
    semver_fields: frozenset[str] = frozenset()


# ============================================================
# Хелперы: экранирование и деэкранирование строк
# ============================================================


def _unescape_quoted_string(token: str) -> str:
    """Снимает экранирование со строкового токена вместе с внешними кавычками."""
    # Токен включает кавычки (одинарные или двойные).
    inner = token[1:-1]
    out: list[str] = []
    i = 0
    n = len(inner)
    while i < n:
        ch = inner[i]
        if ch != "\\":
            out.append(ch)
            i += 1
            continue
        if i + 1 < n:
            out.append(inner[i + 1])
            i += 2
        else:
            out.append("\\")
            i += 1
    return "".join(out)


def _escape_string(value: str) -> str:
    """Экранирует обратные слеши и одинарные кавычки для каноничного DSL."""
    return value.replace("\\", "\\\\").replace("'", "\\'")


def _near(text: str | None, pos: int, radius: int = 12) -> str | None:
    """Возвращает фрагмент исходного текста вокруг позиции ошибки."""
    if not text:
        return None
    start = max(0, pos - radius)
    end = min(len(text), pos + radius)
    snippet = text[start:end]
    return snippet


# ============================================================
# Дерево разбора -> AST
# ============================================================


@v_args(meta=True)
class _DslAstBuilder(Transformer):
    def group(self, _meta: Any, children: list[AstNode]) -> AstNode:
        """Снимает скобочную группу и возвращает вложенный узел."""
        return children[0]

    def or_chain(self, _meta: Any, children: list[Any]) -> AstNode:
        """Сворачивает цепочку OR в левостороннее бинарное AST."""
        nodes = [c for c in children if isinstance(c, AstNode)]
        cur = nodes[0]
        for nxt in nodes[1:]:
            cur = Or(cur, nxt)
        return cur

    def and_chain(self, _meta: Any, children: list[Any]) -> AstNode:
        """Сворачивает цепочку AND в левостороннее бинарное AST."""
        nodes = [c for c in children if isinstance(c, AstNode)]
        cur = nodes[0]
        for nxt in nodes[1:]:
            cur = And(cur, nxt)
        return cur

    def not_(self, _meta: Any, children: list[Any]) -> AstNode:
        """Строит унарный узел отрицания NOT."""
        nodes = [c for c in children if isinstance(c, AstNode)]
        return Not(nodes[0])

    def number(self, _meta: Any, children: list[LarkToken]) -> tuple[str, Literal["number"]]:
        """Преобразует числовой токен в пару (значение, тип)."""
        (t,) = children
        return (str(t), "number")

    def bool(self, _meta: Any, children: list[LarkToken]) -> tuple[str, Literal["bool"]]:
        """Преобразует bool-токен в нормализованный нижний регистр."""
        (t,) = children
        return ("true" if str(t).lower() == "true" else "false", "bool")

    def date(self, _meta: Any, children: list[LarkToken]) -> tuple[str, Literal["date"]]:
        """Преобразует токен даты в пару (значение, тип)."""
        (t,) = children
        return (str(t), "date")

    def string(self, _meta: Any, children: list[LarkToken]) -> tuple[str, Literal["string"]]:
        """Преобразует строковый токен, убирая внешние кавычки и экранирование."""
        (t,) = children
        return (_unescape_quoted_string(str(t)), "string")

    def list_value(self, _meta: Any, children: list[Any]) -> tuple[list[str], ValueType | None]:
        """Собирает значения IN и проверяет единый тип элементов."""
        vals = [c for c in children if isinstance(c, tuple)]
        if not vals:
            return ([], None)
        t0 = vals[0][1]
        if any(t != t0 for _, t in vals):
            raise ValueError("Список IN должен содержать значения одного типа")
        return ([v for v, _ in vals], t0)

    def in_op(self, _meta: Any, _children: list[Any]) -> str:
        """Возвращает маркер оператора IN."""
        return "IN"

    def not_in_op(self, _meta: Any, _children: list[Any]) -> str:
        """Возвращает маркер оператора NOT IN."""
        return "NOT IN"

    def in_list(self, meta: Any, children: list[Any]) -> AstNode:
        """Строит узел IN/NOT IN с метаданными позиции."""
        field = str(children[0])
        op = children[1]  # "IN" или "NOT IN"
        values, vtype = children[2]
        if vtype is None:
            # Пустой список недопустим в DSL.
            pos = int(meta.start_pos) if meta and meta.start_pos is not None else 0
            raise ValueError(f"Пустой список IN в позиции {pos}")
        return InList(
            field=field,
            negated=(op == "NOT IN"),
            value_type=vtype,
            values=values,
            position=int(meta.start_pos) if meta and meta.start_pos is not None else 0,
        )

    def comparison(self, meta: Any, children: list[Any]) -> AstNode:
        """Строит узел бинарного сравнения."""
        field_tok, op_tok, raw = children
        value_str, value_type = raw
        return Comparison(
            field=str(field_tok),
            operator=str(op_tok),
            value_type=value_type,
            value=value_str,
            position=int(meta.start_pos) if meta and meta.start_pos is not None else 0,
        )


# ============================================================
# Нормализатор (каноничная строка DSL)
# - удаляет лишние скобки
# - разворачивает цепочки AND/OR
# - использует одинарные кавычки для строк
# ============================================================

_PREC_OR = 10
_PREC_AND = 20
_PREC_NOT = 30
_PREC_COMP = 40


class TargetingDslNormalizer:
    def normalize(self, node: AstNode) -> str:
        """Преобразует AST в каноничное строковое представление DSL."""
        return self._fmt(node, parent_prec=0)

    def _prec(self, node: AstNode) -> int:
        """Возвращает приоритет оператора для узла AST."""
        if isinstance(node, Or):
            return _PREC_OR
        if isinstance(node, And):
            return _PREC_AND
        if isinstance(node, Not):
            return _PREC_NOT
        return _PREC_COMP

    def _flatten(self, node: AstNode, typ: type[And] | type[Or]) -> list[AstNode]:
        """Линейно разворачивает вложенную бинарную цепочку AND или OR."""
        out: list[AstNode] = []

        def rec(n: AstNode) -> None:
            """Рекурсивно собирает листья цепочки нужного бинарного типа."""
            if isinstance(n, (And, Or)) and isinstance(n, typ):
                rec(n.left)
                rec(n.right)
            else:
                out.append(n)

        rec(node)
        return out

    def _fmt_value(self, value_type: ValueType, value: str) -> str:
        """Форматирует литерал в каноничную DSL-строку по типу."""
        if value_type == "string":
            return f"'{_escape_string(value)}'"
        if value_type == "bool":
            return "true" if value.lower() == "true" else "false"
        # Для number/date формат уже каноничный.
        return value

    def _fmt(self, node: AstNode, *, parent_prec: int) -> str:
        """Рекурсивно форматирует AST с учетом приоритетов и скобок."""
        if isinstance(node, Comparison):
            s = f"{node.field} {node.operator} {self._fmt_value(node.value_type, node.value)}"
            if parent_prec > _PREC_COMP:
                return f"({s})"
            return s

        if isinstance(node, InList):
            op = "NOT IN" if node.negated else "IN"
            items = ", ".join(self._fmt_value(node.value_type, v) for v in node.values)
            s = f"{node.field} {op} [{items}]"
            if parent_prec > _PREC_COMP:
                return f"({s})"
            return s

        if isinstance(node, Not):
            child_repr = self._fmt(node.node, parent_prec=_PREC_NOT)
            if self._prec(node.node) < _PREC_NOT:
                child_repr = f"({child_repr})"
            s = f"NOT {child_repr}"
            if parent_prec > _PREC_NOT:
                return f"({s})"
            return s

        if isinstance(node, And):
            parts: list[str] = []
            for part_node in self._flatten(node, And):
                c = self._fmt(part_node, parent_prec=_PREC_AND)
                if self._prec(part_node) < _PREC_AND:
                    c = f"({c})"
                parts.append(c)
            s = " AND ".join(parts)
            if parent_prec > _PREC_AND:
                return f"({s})"
            return s

        if isinstance(node, Or):
            or_parts: list[str] = []
            for part_node in self._flatten(node, Or):
                c = self._fmt(part_node, parent_prec=_PREC_OR)
                if self._prec(part_node) < _PREC_OR:
                    c = f"({c})"
                or_parts.append(c)
            s = " OR ".join(or_parts)
            if parent_prec > _PREC_OR:
                return f"({s})"
            return s

        raise RuntimeError(f"Неизвестный тип AST-узла: {type(node)!r}")


# ============================================================
# Движок: parse / validate / normalize / evaluate
# Правило отсутствующего атрибута:
# - если поле отсутствует или None, сравнение возвращает False
# ============================================================


class TargetingDslEngine:
    _lark: Lark | None = None

    def __init__(self, config: TargetingDslConfig) -> None:
        """Инициализирует парсер DSL, трансформер AST и нормализатор."""
        self.config = config
        self._semver_fields = frozenset(getattr(config, "semver_fields", frozenset()))
        if TargetingDslEngine._lark is None:
            TargetingDslEngine._lark = Lark(
                DSL_GRAMMAR,
                parser="lalr",
                start="start",
                propagate_positions=True,
                maybe_placeholders=False,
            )
        self._parser = TargetingDslEngine._lark
        self._transformer = _DslAstBuilder()
        self._normalizer = TargetingDslNormalizer()

    # ------------------ Публичный API ------------------

    def parse(self, text: str) -> AstNode:
        """Парсит DSL-строку и возвращает AST с обработкой синтаксических ошибок."""
        try:
            tree = self._parser.parse(text)
        except UnexpectedInput as exc:
            pos = getattr(exc, "pos_in_stream", None)
            raise _http_422(
                DslErrorCode.DSL_PARSE_ERROR,
                "Некорректное выражение DSL",
                pos=int(pos) if pos is not None else None,
                near=_near(text, int(pos)) if pos is not None else None,
            ) from exc
        try:
            return cast(AstNode, self._transformer.transform(tree))
        except ValueError as exc:
            # Семантические ошибки трансформера (например, пустой список, смешанные типы).
            msg = str(exc)
            raise _http_422(DslErrorCode.DSL_PARSE_ERROR, msg) from exc

    def validate(self, text: str) -> None:
        """Парсит и валидирует DSL-строку без вычисления."""
        ast = self.parse(text)
        self.validate_ast(ast, original=text)

    def normalize(self, text: str) -> str:
        """Парсит, валидирует и возвращает каноничную форму DSL-выражения."""
        ast = self.parse(text)
        self.validate_ast(ast, original=text)
        return self._normalizer.normalize(ast)

    def evaluate(self, text: str, ctx: Any) -> bool:
        """Парсит, валидирует и вычисляет DSL-выражение на переданном контексте."""
        ast = self.parse(text)
        self.validate_ast(ast, original=text)
        return self._eval(ast, ctx)

    def evaluate_normalized(self, normalized_text: str, ctx: Any) -> bool:
        """Вычисляет нормализованный DSL, дополнительно выполняя защитную валидацию."""
        ast = self.parse(normalized_text)
        self.validate_ast(ast, original=normalized_text)
        return self._eval(ast, ctx)

    # ------------------ Валидация ------------------

    def validate_ast(self, ast: AstNode, *, original: str | None) -> None:
        """Проверяет узлы AST на корректность полей, типов и операторов."""
        for node in self._iter_nodes(ast):
            if isinstance(node, Comparison):
                self._validate_comparison(node, original)
            elif isinstance(node, InList):
                self._validate_in_list(node, original)

    def _validate_comparison(self, node: Comparison, original: str | None) -> None:
        """Валидирует Comparison с учетом типа поля и правил semver."""
        ftype = self.config.fields.get(node.field)
        if ftype is None:
            raise _http_422(
                DslErrorCode.DSL_INVALID_FIELD,
                "Некорректное поле",
                pos=node.position,
                near=_near(original, node.position),
            )

        # Разрешенные операторы по типу поля.
        if node.field in self._semver_fields:
            allowed_ops = {"==", "!=", ">", ">=", "<", "<="}
            if node.operator not in allowed_ops:
                raise _http_422(
                    DslErrorCode.DSL_INVALID_OPERATOR,
                    "Некорректный оператор для поля версии",
                    pos=node.position,
                    near=_near(original, node.position),
                )
            # Для сравнения версий литерал должен быть строкой.
            if node.value_type != "string":
                raise _http_422(
                    DslErrorCode.DSL_TYPE_MISMATCH,
                    "Для сравнения версии ожидается строковый литерал",
                    pos=node.position,
                    near=_near(original, node.position),
                )
            # Валидируем формат semver.
            try:
                _parse_semver(node.value)
            except ValueError as err:
                raise _http_422(
                    DslErrorCode.DSL_TYPE_MISMATCH,
                    "Некорректный литерал семантической версии",
                    pos=node.position,
                    near=_near(original, node.position),
                ) from err
            return

        allowed_ops_by_type: dict[FieldType, set[str]] = {
            "string": {"==", "!="},
            "number": {"==", "!=", ">", ">=", "<", "<="},
            "bool": {"==", "!="},
            "date": {"==", "!=", ">", ">=", "<", "<="},
        }
        allowed_ops = allowed_ops_by_type[ftype]
        if node.operator not in allowed_ops:
            raise _http_422(
                DslErrorCode.DSL_INVALID_OPERATOR,
                "Некорректный оператор для типа поля",
                pos=node.position,
                near=_near(original, node.position),
            )

        # Тип литерала должен совпадать с типом поля.
        if ftype != node.value_type:
            raise _http_422(
                DslErrorCode.DSL_TYPE_MISMATCH,
                "Тип литерала не совпадает с типом поля",
                pos=node.position,
                near=_near(original, node.position),
            )

        # Дополнительно валидируем формат даты.
        if node.value_type == "date":
            try:
                date.fromisoformat(node.value)
            except ValueError as err:
                raise _http_422(
                    DslErrorCode.DSL_TYPE_MISMATCH,
                    "Некорректный литерал даты (ожидается YYYY-MM-DD)",
                    pos=node.position,
                    near=_near(original, node.position),
                ) from err

    def _validate_in_list(self, node: InList, original: str | None) -> None:
        """Валидирует InList по полю, типам элементов и значениям."""
        ftype = self.config.fields.get(node.field)
        if ftype is None:
            raise _http_422(
                DslErrorCode.DSL_INVALID_FIELD,
                "Некорректное поле",
                pos=node.position,
                near=_near(original, node.position),
            )

        if not node.values:
            raise _http_422(
                DslErrorCode.DSL_INVALID_LIST,
                "Список IN не должен быть пустым",
                pos=node.position,
                near=_near(original, node.position),
            )

        # Для semver-полей элементы списка должны быть строковыми semver.
        if node.field in self._semver_fields:
            if node.value_type != "string":
                raise _http_422(
                    DslErrorCode.DSL_TYPE_MISMATCH,
                    "В IN-списке версий ожидаются строковые литералы",
                    pos=node.position,
                    near=_near(original, node.position),
                )
            for v in node.values:
                try:
                    _parse_semver(v)
                except ValueError as err:
                    raise _http_422(
                        DslErrorCode.DSL_TYPE_MISMATCH,
                        "Некорректная семантическая версия в IN-списке",
                        pos=node.position,
                        near=_near(original, node.position),
                    ) from err
            return

        # Иначе тип литералов должен совпадать с типом поля.
        if ftype != node.value_type:
            raise _http_422(
                DslErrorCode.DSL_TYPE_MISMATCH,
                "Тип элементов IN-списка не совпадает с типом поля",
                pos=node.position,
                near=_near(original, node.position),
            )

        if node.value_type == "date":
            for v in node.values:
                try:
                    date.fromisoformat(v)
                except ValueError as err:
                    raise _http_422(
                        DslErrorCode.DSL_TYPE_MISMATCH,
                        "Некорректный литерал даты в IN-списке (ожидается YYYY-MM-DD)",
                        pos=node.position,
                        near=_near(original, node.position),
                    ) from err

    # ------------------ Вычисление ------------------

    def _eval(self, node: AstNode, ctx: Any) -> bool:
        """Рекурсивно вычисляет AST-выражение на заданном контексте."""
        if isinstance(node, Or):
            return self._eval(node.left, ctx) or self._eval(node.right, ctx)
        if isinstance(node, And):
            return self._eval(node.left, ctx) and self._eval(node.right, ctx)
        if isinstance(node, Not):
            return not self._eval(node.node, ctx)
        if isinstance(node, Comparison):
            return self._eval_comparison(node, ctx)
        if isinstance(node, InList):
            return self._eval_in_list(node, ctx)
        raise RuntimeError(f"Неизвестный тип AST-узла: {type(node)!r}")

    def _eval_comparison(self, node: Comparison, ctx: Any) -> bool:
        """Вычисляет узел Comparison, включая специальную обработку semver."""
        left = _resolve_field(ctx, node.field)
        if left is None:
            return False  # Отсутствующее поле трактуется как False.

        # Специальный случай: semver.
        if node.field in self._semver_fields:
            try:
                left_semver = _parse_semver(str(left))
                right_semver = _parse_semver(node.value)
            except ValueError:
                return False
            return _compare(left_semver, node.operator, right_semver)

        ftype = self.config.fields[node.field]
        try:
            if ftype == "number":
                number_left = Decimal(str(left))
                number_right = Decimal(node.value)
                return _compare(number_left, node.operator, number_right)

            if ftype == "bool":
                bool_left = _to_bool(left)
                bool_right = node.value.lower() == "true"
                return _compare(bool_left, node.operator, bool_right)

            if ftype == "date":
                date_left = left if isinstance(left, date) else date.fromisoformat(str(left))
                date_right = date.fromisoformat(node.value)
                return _compare(date_left, node.operator, date_right)

            # Строка.
            string_left = str(left)
            string_right = node.value
            return _compare(string_left, node.operator, string_right)

        except (InvalidOperation, ValueError, TypeError):
            return False

    def _eval_in_list(self, node: InList, ctx: Any) -> bool:
        """Вычисляет узел InList, включая специальную обработку semver."""
        left = _resolve_field(ctx, node.field)
        if left is None:
            return False  # Отсутствующее поле трактуется как False.

        # Специальный случай: semver.
        if node.field in self._semver_fields:
            try:
                left_semver = _parse_semver(str(left))
                semver_items = [_parse_semver(v) for v in node.values]
            except ValueError:
                return False
            ok = left_semver in semver_items
            return (not ok) if node.negated else ok

        ftype = self.config.fields[node.field]
        try:
            if ftype == "number":
                number_left = Decimal(str(left))
                number_items = [Decimal(v) for v in node.values]
                ok = number_left in number_items
                return (not ok) if node.negated else ok
            elif ftype == "bool":
                bool_left = _to_bool(left)
                bool_items = [v.lower() == "true" for v in node.values]
                ok = bool_left in bool_items
                return (not ok) if node.negated else ok
            elif ftype == "date":
                date_left = left if isinstance(left, date) else date.fromisoformat(str(left))
                date_items = [date.fromisoformat(v) for v in node.values]
                ok = date_left in date_items
                return (not ok) if node.negated else ok
            else:
                string_left = str(left)
                ok = string_left in node.values
                return (not ok) if node.negated else ok
        except Exception:
            return False

    # ------------------ Утилиты ------------------

    def _iter_nodes(self, root: AstNode) -> list[AstNode]:
        """Обходит AST в глубину и возвращает плоский список узлов."""
        out: list[AstNode] = []

        def rec(n: AstNode) -> None:
            """Рекурсивно добавляет узлы дерева в результирующий список."""
            out.append(n)
            if isinstance(n, (Comparison, InList)):
                return
            if isinstance(n, Not):
                rec(n.node)
                return
            if isinstance(n, (And, Or)):
                rec(n.left)
                rec(n.right)
                return

        rec(root)
        return out


# ============================================================
# Разрешение полей
# IDENT поддерживает пути с точками: user.country, app.version и т.д.
# ctx может быть dict или объектом с атрибутами
# ============================================================


def _resolve_field(ctx: Any, path: str) -> Any:
    """Читает значение поля из контекста по dot-path."""
    cur = ctx
    for part in path.split("."):
        if cur is None:
            return None
        cur = cur.get(part) if isinstance(cur, dict) else getattr(cur, part, None)
    return cur


def _to_bool(value: Any) -> bool:
    """Безопасно приводит значение к bool по строковым правилам true/false."""
    if isinstance(value, bool):
        return value
    s = str(value).strip().lower()
    if s == "true":
        return True
    if s == "false":
        return False
    # Любое другое значение -> False (безопасное поведение).
    return False


def _compare(left: Any, op: str, right: Any) -> bool:
    """Сравнивает два значения по оператору DSL."""
    if op == "==":
        return bool(left == right)
    if op == "!=":
        return bool(left != right)
    if op == ">":
        return bool(left > right)
    if op == ">=":
        return bool(left >= right)
    if op == "<":
        return bool(left < right)
    if op == "<=":
        return bool(left <= right)
    return False


def _parse_semver(s: str) -> tuple[int, int, int]:
    """Парсит минимальный semver: "1", "1.6", "1.6.0" (только цифры)."""
    raw = s.strip()
    if not raw:
        raise ValueError("пустая semver")
    parts = raw.split(".")
    nums: list[int] = []
    for p in parts[:3]:
        if not p.isdigit():
            raise ValueError("некорректная semver")
        nums.append(int(p))
    while len(nums) < 3:
        nums.append(0)
    return (nums[0], nums[1], nums[2])


# ============================================================
# Пример конфигурации по умолчанию (измените под свои задачи)
# ============================================================

DEFAULT_TARGETING_CONFIG = TargetingDslConfig(
    fields={
        "user.country": "string",
        "user.region": "string",
        "user.age": "number",
        "user.is_employee": "bool",
        "platform": "string",
        "app.version": "string",
        "user.birthday": "date",
    },
    semver_fields=frozenset({"app.version"}),
)
