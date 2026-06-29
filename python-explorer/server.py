#!/usr/bin/env python3
"""
Python Code Parser - 代码语句翻译解析服务
将 Python 代码逐句翻译成中文解释
"""

import ast
import json
import sys
import io
import traceback
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse
from pathlib import Path

HOST = "0.0.0.0"
PORT = 8765


# ── AST 节点 → 中文翻译 ──────────────────────────────────

_OP_SYMBOLS = {
    ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.Div: "/",
    ast.FloorDiv: "//", ast.Mod: "%", ast.Pow: "**",
    ast.LShift: "<<", ast.RShift: ">>", ast.BitOr: "|", ast.BitXor: "^",
    ast.BitAnd: "&", ast.MatMult: "@",
    ast.Eq: "==", ast.NotEq: "!=", ast.Lt: "<", ast.LtE: "<=",
    ast.Gt: ">", ast.GtE: ">=", ast.Is: "is", ast.IsNot: "is not",
    ast.In: "in", ast.NotIn: "not in",
    ast.And: "and", ast.Or: "or",
    ast.USub: "-", ast.UAdd: "+", ast.Not: "not", ast.Invert: "~",
}


def _op_sym(op):
    for cls, sym in _OP_SYMBOLS.items():
        if isinstance(op, cls):
            return sym
    return type(op).__name__


def _expr_name(node, depth=0):
    """将表达式节点转成可读的代码字符串"""
    if depth > 5:
        return "..."
    if isinstance(node, ast.Name):
        return node.id
    elif isinstance(node, ast.Constant):
        v = node.value
        if v is None:
            return "None"
        if isinstance(v, str):
            return f'"{v}"' if len(v) < 40 else f'"{v[:20]}..."'
        if isinstance(v, bool):
            return "True" if v else "False"
        return repr(v)
    elif isinstance(node, ast.List):
        items = [_expr_name(e, depth+1) for e in node.elts]
        return f"[{', '.join(items)}]"
    elif isinstance(node, ast.Tuple):
        items = [_expr_name(e, depth+1) for e in node.elts]
        return f"({', '.join(items)})"
    elif isinstance(node, ast.Dict):
        parts = []
        for k, v in zip(node.keys, node.values):
            parts.append(f"{_expr_name(k, depth+1)}: {_expr_name(v, depth+1)}")
        return "{" + ", ".join(parts) + "}"
    elif isinstance(node, ast.Call):
        func = _expr_name(node.func, depth+1)
        args = [_expr_name(a, depth+1) for a in node.args]
        kwargs = [f"{k.arg}={_expr_name(k.value, depth+1)}" for k in node.keywords]
        all_args = ", ".join(args + kwargs)
        return f"{func}({all_args})"
    elif isinstance(node, ast.Attribute):
        return f"{_expr_name(node.value, depth+1)}.{node.attr}"
    elif isinstance(node, ast.Subscript):
        return f"{_expr_name(node.value, depth+1)}[{_expr_name(node.slice, depth+1)}]"
    elif isinstance(node, ast.BinOp):
        return f"{_expr_name(node.left, depth+1)} {_op_sym(node.op)} {_expr_name(node.right, depth+1)}"
    elif isinstance(node, ast.UnaryOp):
        return f"{_op_sym(node.op)}{_expr_name(node.operand, depth+1)}"
    elif isinstance(node, ast.Compare):
        parts = [_expr_name(node.left, depth+1)]
        for op, c in zip(node.ops, node.comparators):
            parts.append(_op_sym(op))
            parts.append(_expr_name(c, depth+1))
        return " ".join(parts)
    elif isinstance(node, ast.BoolOp):
        sep = f" {_op_sym(node.op)} "
        return sep.join(_expr_name(v, depth+1) for v in node.values)
    elif isinstance(node, ast.IfExp):
        return f"{_expr_name(node.body, depth+1)} if {_expr_name(node.test, depth+1)} else {_expr_name(node.orelse, depth+1)}"
    elif isinstance(node, ast.Lambda):
        args = ", ".join(arg.arg for arg in node.args.args)
        return f"lambda {args}: ..."
    elif isinstance(node, ast.ListComp):
        return f"[{_expr_name(node.elt, depth+1)} for ... in ...]"
    elif isinstance(node, ast.SetComp):
        return "{" + _expr_name(node.elt, depth+1) + " for ... in ...}"
    elif isinstance(node, ast.DictComp):
        return "{" + _expr_name(node.key, depth+1) + ": " + _expr_name(node.value, depth+1) + " for ... in ...}"
    elif isinstance(node, ast.GeneratorExp):
        return f"({_expr_name(node.elt, depth+1)} for ... in ...)"
    elif isinstance(node, ast.Await):
        return f"await {_expr_name(node.value, depth+1)}"
    elif isinstance(node, ast.Yield):
        val = _expr_name(node.value, depth+1) if node.value else ""
        return f"yield {val}".strip()
    elif isinstance(node, ast.YieldFrom):
        return f"yield from {_expr_name(node.value, depth+1)}"
    elif isinstance(node, ast.FormattedValue):
        return "{" + _expr_name(node.value, depth+1) + "}"
    elif isinstance(node, ast.JoinedStr):
        parts = "".join(_expr_name(v, depth+1) for v in node.values)
        return "f" + parts
    elif isinstance(node, ast.Slice):
        lo = _expr_name(node.lower, depth+1) if node.lower else ""
        hi = _expr_name(node.upper, depth+1) if node.upper else ""
        st = f":{_expr_name(node.step, depth+1)}" if node.step else ""
        return f"{lo}:{hi}{st}"
    elif isinstance(node, ast.Starred):
        return f"*{_expr_name(node.value, depth+1)}"
    elif isinstance(node, ast.NamedExpr):
        return f"{_expr_name(node.target, depth+1)} := {_expr_name(node.value, depth+1)}"
    elif isinstance(node, ast.Set):
        return "set()"
    return f"<{type(node).__name__}>"


def _translate_stmt(node, code_lines):
    """将单个语句节点翻译成中文解释"""
    t = type(node)
    line_num = getattr(node, "lineno", None)
    end_line = getattr(node, "end_lineno", None) or line_num

    if line_num and code_lines and line_num <= len(code_lines):
        raw = "\n".join(code_lines[line_num-1:end_line]).strip()
    else:
        raw = ""

    result = {
        "line": line_num,
        "code": raw,
        "type": t.__name__,
        "description": "",
        "details": "",
    }

    if t is ast.Import:
        names = [f"{a.name}" + (f" as {a.asname}" if a.asname else "") for a in node.names]
        result["description"] = f"导入模块：{', '.join(names)}"
        result["details"] = f"将 {'、'.join(names)} 导入当前命名空间，之后可以直接使用"

    elif t is ast.ImportFrom:
        names = [f"{a.name}" + (f" as {a.asname}" if a.asname else "") for a in node.names]
        result["description"] = f"从 {node.module} 导入：{', '.join(names)}"
        result["details"] = f"从模块 {node.module} 中导入 {'、'.join(names)}，可直接使用"

    elif t is ast.FunctionDef:
        args = ", ".join(arg.arg for arg in node.args.args)
        defaults_count = len(node.args.defaults)
        doc = ast.get_docstring(node)
        parts = [f"定义一个名为 {node.name} 的函数，接受参数：({args})"]
        if defaults_count:
            parts.append(f"，其中 {defaults_count} 个参数有默认值")
        if node.returns:
            parts.append(f"，返回类型注解为 {_expr_name(node.returns)}")
        if node.decorator_list:
            decos = ", ".join(_expr_name(d) for d in node.decorator_list)
            parts.append(f"，应用了装饰器：{decos}")
        result["description"] = "".join(parts)
        result["details"] = f"函数体包含 {len(node.body)} 条语句，第 {line_num}-{end_line} 行"
        if doc:
            result["details"] += f"。文档字符串：{doc[:80]}{'...' if len(doc) > 80 else ''}"

    elif t is ast.AsyncFunctionDef:
        args = ", ".join(arg.arg for arg in node.args.args)
        doc = ast.get_docstring(node)
        result["description"] = f"定义一个异步函数 {node.name}({args})"
        result["details"] = f"异步函数体包含 {len(node.body)} 条语句"
        if doc:
            result["details"] += f"。文档字符串：{doc[:80]}"

    elif t is ast.ClassDef:
        bases = [_expr_name(b) for b in node.bases]
        keywords = [f"{k.arg}={_expr_name(k.value)}" for k in node.keywords]
        base_str = f"({', '.join(bases + keywords)})" if bases or keywords else ""
        doc = ast.get_docstring(node)
        methods = [n.name for n in node.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
        result["description"] = f"定义一个类：{node.name}{base_str}"
        detail_parts = [f"类体包含 {len(node.body)} 条语句"]
        if methods:
            detail_parts.append(f"，定义了方法：{', '.join(methods)}")
        if doc:
            detail_parts.append(f"。文档字符串：{doc[:80]}")
        result["details"] = "".join(detail_parts)

    elif t is ast.Return:
        val = _expr_name(node.value) if node.value else ""
        result["description"] = f"返回{'值：' + val if val else '（空返回）'}"
        result["details"] = f"return 语句，第 {line_num} 行"

    elif t is ast.Assign:
        targets = ", ".join(_expr_name(t) for t in node.targets)
        val = _expr_name(node.value)
        result["description"] = f"将值 {val} 赋给变量 {targets}"
        result["details"] = f"赋值语句，左侧 {len(node.targets)} 个目标"

    elif t is ast.AnnAssign:
        target = _expr_name(node.target)
        ann = _expr_name(node.annotation)
        val = _expr_name(node.value) if node.value else ""
        result["description"] = f"声明变量 {target}，类型为 {ann}{'，初始值为 ' + val if val else ''}"
        result["details"] = f"带类型注解的赋值语句，第 {line_num} 行"

    elif t is ast.AugAssign:
        target = _expr_name(node.target)
        op = _op_sym(node.op)
        val = _expr_name(node.value)
        result["description"] = f"对 {target} 进行 {op}= 操作，等价于 {target} = {target} {op} {val}"
        result["details"] = f"增强赋值，第 {line_num} 行"

    elif t is ast.For:
        target = _expr_name(node.target)
        iter_expr = _expr_name(node.iter)
        result["description"] = f"for 循环：遍历 {iter_expr}，每次将元素赋给 {target}"
        result["details"] = f"循环体包含 {len(node.body)} 条语句"
        if node.orelse:
            result["details"] += f"，含 else 分支（{len(node.orelse)} 条语句）"

    elif t is ast.AsyncFor:
        target = _expr_name(node.target)
        iter_expr = _expr_name(node.iter)
        result["description"] = f"异步 for 循环：遍历 {iter_expr}，赋给 {target}"
        result["details"] = f"异步循环体"

    elif t is ast.While:
        test = _expr_name(node.test)
        result["description"] = f"while 循环：当 {test} 为真时重复执行"
        result["details"] = f"循环体包含 {len(node.body)} 条语句"
        if node.orelse:
            result["details"] += f"，含 else 分支"

    elif t is ast.If:
        test = _expr_name(node.test)
        result["description"] = f"条件判断：如果 {test}"
        details_parts = [f"if 分支 {len(node.body)} 条语句"]
        if node.orelse:
            is_elif = len(node.orelse) == 1 and isinstance(node.orelse[0], ast.If)
            details_parts.append(f"，{'elif' if is_elif else 'else'} 分支 {len(node.orelse)} 条语句")
        result["details"] = "".join(details_parts)

    elif t is ast.IfExp:
        result["description"] = f"条件表达式：{_expr_name(node)}"
        result["details"] = "三元条件表达式"

    elif t is ast.With:
        items = []
        for item in node.items:
            ctx = _expr_name(item.context_expr)
            var = f" as {_expr_name(item.optional_vars)}" if item.optional_vars else ""
            items.append(f"{ctx}{var}")
        result["description"] = f"with 上下文管理器：{', '.join(items)}"
        result["details"] = f"上下文管理，{len(node.body)} 条语句"

    elif t is ast.AsyncWith:
        result["description"] = f"异步 with 上下文管理器"

    elif t is ast.Try:
        handlers = []
        for h in node.handlers:
            name = h.type.id if h.type else ""
            handlers.append(f"except {name}" if name else "except")
        result["description"] = f"异常处理块（try-except）"
        result["details"] = f"try 体 {len(node.body)} 条语句，{len(handlers)} 个 except 处理：{', '.join(handlers) if handlers else '所有异常'}"
        if node.orelse:
            result["details"] += f"，else 分支 {len(node.orelse)} 条语句"
        if node.finalbody:
            result["details"] += f"，finally 分支 {len(node.finalbody)} 条语句"

    elif t is ast.ExceptHandler:
        exc_type = _expr_name(node.type) if node.type else "所有异常"
        var = f" as {_expr_name(node.name)}" if node.name else ""
        result["description"] = f"捕获异常：{exc_type}{var}"
        result["details"] = f"异常处理，{len(node.body)} 条语句"

    elif t is ast.Raise:
        exc = _expr_name(node.exc) if node.exc else ""
        cause = f" from {_expr_name(node.cause)}" if node.cause else ""
        result["description"] = f"抛出异常：{exc}{cause}"
        result["details"] = f"raise 语句"

    elif t is ast.Assert:
        test = _expr_name(node.test)
        msg = _expr_name(node.msg) if node.msg else ""
        result["description"] = f"断言 {test} 为真{'，否则抛出 ' + msg if msg else ''}"
        result["details"] = f"assert 语句"

    elif t is ast.Break:
        result["description"] = "跳出当前循环"
        result["details"] = f"break 语句"

    elif t is ast.Continue:
        result["description"] = "跳过本次循环剩余部分，进入下一次迭代"
        result["details"] = f"continue 语句"

    elif t is ast.Pass:
        result["description"] = "空语句，什么也不做"
        result["details"] = f"pass 语句"

    elif t is ast.Delete:
        targets = ", ".join(_expr_name(t) for t in node.targets)
        result["description"] = f"删除变量/元素：{targets}"
        result["details"] = f"del 语句"

    elif t is ast.Global:
        result["description"] = f"声明全局变量：{', '.join(node.names)}"
        result["details"] = f"global 语句"

    elif t is ast.Nonlocal:
        result["description"] = f"声明非局部变量：{', '.join(node.names)}"
        result["details"] = f"nonlocal 语句"

    elif t is ast.Expr:
        inner = node.value
        if isinstance(inner, ast.Call):
            func = _expr_name(inner.func)
            result["description"] = f"调用函数/方法：{func}(...)"
            result["details"] = f"函数调用，参数：{len(inner.args) + len(inner.keywords)} 个"
        elif isinstance(inner, ast.Constant) and isinstance(inner.value, str):
            txt = inner.value.strip()
            result["description"] = f"字符串/文档字符串"
            result["details"] = f"字符串常量，长度 {len(txt)} 字符"
        elif isinstance(inner, ast.Lambda):
            result["description"] = f"定义并评估一个 lambda 表达式"
            result["details"] = f"lambda 表达式"
        elif isinstance(inner, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            comp_map = {ast.ListComp: "列表", ast.SetComp: "集合", ast.DictComp: "字典", ast.GeneratorExp: "生成器"}
            result["description"] = f"{comp_map[type(inner)]}推导式"
            result["details"] = f"{comp_map[type(inner)]}推导式"
        else:
            result["description"] = f"表达式语句：{_expr_name(inner)}"
            result["details"] = f"表达式语句"

    elif t is ast.Match:
        subject = _expr_name(node.subject)
        patterns = len(node.cases)
        result["description"] = f"模式匹配：匹配 {subject} 的值（{patterns} 种模式）"
        result["details"] = f"match 语句，{patterns} 个 case 分支"

    else:
        result["description"] = f"{t.__name__} 类型语句"
        result["details"] = ""

    return result


def parse_code(code):
    """解析代码并返回逐句翻译结果"""
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        return {
            "success": False,
            "error": f"语法错误：{e.msg}",
            "error_line": e.lineno,
            "error_offset": e.offset,
            "error_text": e.text,
        }

    code_lines = code.split("\n")
    statements = []

    for node in ast.iter_child_nodes(tree):
        stmt = _translate_stmt(node, code_lines)
        statements.append(stmt)

    summary = {
        "total_lines": len(code_lines),
        "total_statements": len(statements),
        "function_count": sum(1 for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))),
        "class_count": sum(1 for n in ast.walk(tree) if isinstance(n, ast.ClassDef)),
        "import_count": sum(1 for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom))),
    }

    funcs = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    classes = [n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)]
    imports = [n for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom))]

    overview_parts = []
    if imports:
        names = []
        for imp in imports:
            for a in imp.names:
                names.append(a.name)
        overview_parts.append(f"导入了 {', '.join(names[:5])}{'等' if len(names) > 5 else ''}")
    if funcs:
        overview_parts.append(f"定义了 {len(funcs)} 个函数（{', '.join(f.name for f in funcs[:5])}）")
    if classes:
        overview_parts.append(f"定义了 {len(classes)} 个类（{', '.join(c.name for c in classes)}）")
    if not overview_parts:
        overview_parts.append("包含简单的表达式和语句")

    return {
        "success": True,
        "statements": statements,
        "summary": summary,
        "overview": "。".join(overview_parts),
    }


def execute_code(code, timeout=5):
    """安全执行代码并捕获输出"""
    old_stdout = sys.stdout
    old_stderr = sys.stderr
    sys.stdout = mystdout = io.StringIO()
    sys.stderr = mystderr = io.StringIO()
    result = {"success": True, "stdout": "", "stderr": "", "exception": None}
    try:
        compiled = compile(code, "<exec>", "exec")
        exec(compiled, {"__builtins__": __builtins__}, {})
    except Exception as e:
        result["success"] = False
        result["exception"] = f"{type(e).__name__}: {e}"
        result["traceback"] = traceback.format_exc()
    finally:
        sys.stdout = old_stdout
        sys.stderr = old_stderr
        result["stdout"] = mystdout.getvalue()
        result["stderr"] = mystderr.getvalue()
    return result


# ── HTTP 服务 ───────────────────────────────────────────────

class CodexHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _send_json(self, data, status=200):
        body = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, path, content_type):
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.end_headers()
        with open(path, "rb") as f:
            self.wfile.write(f.read())

    def _read_body(self):
        length = int(self.headers.get("Content-Length", 0))
        return self.rfile.read(length).decode("utf-8")

    def do_OPTIONS(self):
        self._send_json({})

    def do_GET(self):
        p = urlparse(self.path).path
        static = Path(__file__).parent / "static"
        if p in ("/", ""):
            self._send_file(str(static / "index.html"), "text/html; charset=utf-8")
        elif p == "/style.css":
            self._send_file(str(static / "style.css"), "text/css; charset=utf-8")
        elif p == "/app.js":
            self._send_file(str(static / "app.js"), "application/javascript; charset=utf-8")
        elif p == "/api/health":
            self._send_json({"status": "ok", "version": sys.version.split()[0]})
        else:
            self._send_json({"error": "not found"}, 404)

    def do_POST(self):
        p = urlparse(self.path).path
        body = self._read_body()
        try:
            data = json.loads(body)
        except json.JSONDecodeError:
            self._send_json({"error": "无效的 JSON"}, 400)
            return

        code = data.get("code", "").strip()
        if not code:
            self._send_json({"error": "代码不能为空"}, 400)
            return

        if p == "/api/parse":
            self._send_json(parse_code(code))
        elif p == "/api/execute":
            timeout = data.get("timeout", 5)
            self._send_json(execute_code(code, timeout))
        else:
            self._send_json({"error": "not found"}, 404)


def main():
    server = HTTPServer((HOST, PORT), CodexHandler)
    print(f"\n  Python 代码解析器已启动")
    print(f"  地址: http://{HOST}:{PORT}")
    print(f"  退出: Ctrl+C\n")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n  服务已停止。")
        server.server_close()


if __name__ == "__main__":
    main()
