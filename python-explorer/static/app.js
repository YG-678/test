// ── 状态 ───────────────────────────────────────────────
const state = {
  code: "",
  parseResult: null,
  executeResult: null,
  loading: false,
};

const API_BASE = "";

// ── DOM 引用 ───────────────────────────────────────────
const $ = (s) => document.querySelector(s);
const $$ = (s) => document.querySelectorAll(s);

const editor = $("#codeEditor");
const lineNumbers = $("#lineNumbers");
const lineCount = $("#lineCount");
const charCount = $("#charCount");
const btnParse = $("#btnParse");
const btnRun = $("#btnRun");
const btnClear = $("#btnClear");
const btnLoadDemo = $("#btnLoadDemo");
const loadingOverlay = $("#loadingOverlay");
const statementsList = $("#statementsList");
const overviewBar = $("#overviewBar");
const overviewText = $("#overviewText");
const statSummary = $("#statSummary");
const tabs = $$(".tab");
const tabContents = {
  translation: $("#tabTranslation"),
  output: $("#tabOutput"),
};
const outputArea = $("#outputArea");
const statusDot = $("#statusDot");
const statusText = $("#statusText");

// ── 行号 ───────────────────────────────────────────────
function updateLineNumbers() {
  const lines = editor.value.split("\n");
  const nums = lines.map((_, i) => i + 1).join("\n");
  lineNumbers.textContent = nums;
  lineCount.textContent = `${lines.length} 行`;
  charCount.textContent = `${editor.value.length} 字符`;
}

editor.addEventListener("input", updateLineNumbers);
editor.addEventListener("scroll", () => {
  lineNumbers.scrollTop = editor.scrollTop;
});

// ── Tab 切换 ───────────────────────────────────────────
tabs.forEach((tab) => {
  tab.addEventListener("click", () => {
    tabs.forEach((t) => t.classList.remove("active"));
    tab.classList.add("active");
    const target = tab.dataset.tab;
    Object.values(tabContents).forEach((c) => c.classList.remove("active"));
    tabContents[target].classList.add("active");
  });
});

// ── 示例代码 ───────────────────────────────────────────
const DEMO_CODE = `import math
import json


class Calculator:
    """一个简单的计算器类"""

    def __init__(self, name="默认"):
        self.name = name
        self.history = []

    def add(self, a, b):
        """加法运算"""
        result = a + b
        self.history.append(f"{a} + {b} = {result}")
        return result

    def divide(self, a, b):
        if b == 0:
            raise ValueError("除数不能为0")
        return a / b

    def show_history(self):
        for entry in self.history:
            print(entry)


def factorial(n):
    if n <= 1:
        return 1
    return n * factorial(n - 1)


if __name__ == "__main__":
    calc = Calculator("我的计算器")
    x = calc.add(10, 20)
    y = calc.divide(100, 4)
    print(f"结果: x={x}, y={y}")
    calc.show_history()`;

// ── 渲染翻译结果 ───────────────────────────────────────
function renderStatements(statements) {
  if (!statements || statements.length === 0) {
    statementsList.innerHTML = `<div class="empty-state">
      <p>没有找到可解析的语句</p>
    </div>`;
    return;
  }

  statementsList.innerHTML = statements
    .map(
      (stmt, idx) => `
    <div class="stmt-card" data-index="${idx}">
      <div class="stmt-header" onclick="this.closest('.stmt-card').classList.toggle('expanded')">
        <span class="stmt-line">${stmt.line || "?"}</span>
        <span class="stmt-type-badge">${stmt.type}</span>
        <span class="stmt-desc">${stmt.description}</span>
        <span class="stmt-chevron">
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="9 18 15 12 9 6"/></svg>
        </span>
      </div>
      <div class="stmt-body">
        <div class="stmt-code-block">${escHtml(stmt.code)}</div>
        <div class="stmt-detail">${stmt.details || ""}</div>
      </div>
    </div>`
    )
    .join("");
}

function escHtml(s) {
  if (!s) return "";
  return s
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

// ── 渲染概要 ───────────────────────────────────────────
function renderOverview(overview, summary) {
  if (overview) {
    overviewBar.style.display = "flex";
    overviewText.textContent = overview;
  }

  if (summary) {
    statSummary.style.display = "flex";
    $("#statStmts").textContent = `语句: ${summary.total_statements || 0}`;
    $("#statFuncs").textContent = `函数: ${summary.function_count || 0}`;
    $("#statClasses").textContent = `类: ${summary.class_count || 0}`;
    $("#statImports").textContent = `导入: ${summary.import_count || 0}`;
  }
}

// ── 渲染执行输出 ───────────────────────────────────────
function renderOutput(result) {
  let html = "";
  if (result.success) {
    if (result.stdout) {
      html += `<div class="output-content stdout">${escHtml(result.stdout)}</div>`;
    }
    if (result.stderr) {
      html += `<div class="output-content stderr">${escHtml(result.stderr)}</div>`;
    }
    if (!result.stdout && !result.stderr) {
      html += `<div class="output-content stdout" style="color:var(--text-dim)">（代码执行完毕，无输出）</div>`;
    }
  } else {
    html += `<div class="output-content exception">${escHtml(result.exception || "执行出错")}</div>`;
    if (result.traceback) {
      html += `<div class="output-traceback">${escHtml(result.traceback)}</div>`;
    }
  }
  outputArea.innerHTML = html;
}

// ── 显示错误 ───────────────────────────────────────────
function renderError(errorData) {
  const lineInfo =
    errorData.error_line
      ? `第 ${errorData.error_line} 行`
      : "";
  const codeHtml = errorData.error_text
    ? `<div class="error-code">${escHtml(errorData.error_text)}${' '.repeat(errorData.error_offset || 0)}^</div>`
    : "";
  statementsList.innerHTML = `
    <div class="error-block">
      <div class="error-icon">
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"/><line x1="15" y1="9" x2="9" y2="15"/><line x1="9" y1="9" x2="15" y2="15"/></svg>
      </div>
      <div>
        <div class="error-title">${lineInfo} 语法错误</div>
        <div>${escHtml(errorData.error || "未知错误")}</div>
        ${codeHtml}
      </div>
    </div>`;
}

// ── API 调用 ───────────────────────────────────────────
async function apiPost(endpoint, data) {
  const resp = await fetch(`${API_BASE}${endpoint}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
  if (!resp.ok) {
    const err = await resp.json().catch(() => ({ error: resp.statusText }));
    throw new Error(err.error || `HTTP ${resp.status}`);
  }
  return resp.json();
}

async function apiGet(endpoint) {
  const resp = await fetch(`${API_BASE}${endpoint}`);
  if (!resp.ok) throw new Error(resp.statusText);
  return resp.json();
}

// ── 解析 ───────────────────────────────────────────────
async function parseCode() {
  const code = editor.value.trim();
  if (!code) {
    return;
  }

  state.loading = true;
  loadingOverlay.style.display = "flex";
  btnParse.disabled = true;
  btnRun.disabled = true;

  try {
    const result = await apiPost("/api/parse", { code });
    state.parseResult = result;

    // 清空上次执行输出
    tabContents.output.classList.remove("active");
    tabContents.translation.classList.add("active");
    tabs.forEach((t) => t.classList.toggle("active", t.dataset.tab === "translation"));

    if (!result.success) {
      renderError(result);
      overviewBar.style.display = "none";
      statSummary.style.display = "none";
    } else {
      renderStatements(result.statements);
      renderOverview(result.overview, result.summary);
    }
  } catch (err) {
    statementsList.innerHTML = `
      <div class="error-block">
        <div class="error-icon">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"/><line x1="15" y1="9" x2="9" y2="15"/><line x1="9" y1="9" x2="15" y2="15"/></svg>
        </div>
        <div>
          <div class="error-title">请求失败</div>
          <div>${escHtml(err.message)}</div>
        </div>
      </div>`;
    overviewBar.style.display = "none";
    statSummary.style.display = "none";
  } finally {
    state.loading = false;
    loadingOverlay.style.display = "none";
    btnParse.disabled = false;
    btnRun.disabled = false;
  }
}

// ── 执行 ───────────────────────────────────────────────
async function runCode() {
  const code = editor.value.trim();
  if (!code) {
    return;
  }

  state.loading = true;
  loadingOverlay.style.display = "flex";
  btnParse.disabled = true;
  btnRun.disabled = true;

  // 切换到输出标签
  tabs.forEach((t) => t.classList.toggle("active", t.dataset.tab === "output"));
  Object.values(tabContents).forEach((c) => c.classList.remove("active"));
  tabContents.output.classList.add("active");
  outputArea.innerHTML = `<div class="output-content stdout" style="color:var(--text-dim)">正在执行...</div>`;

  try {
    const result = await apiPost("/api/execute", { code });
    state.executeResult = result;
    renderOutput(result);
  } catch (err) {
    outputArea.innerHTML = `
      <div class="output-content exception">
        请求失败: ${escHtml(err.message)}
      </div>`;
  } finally {
    state.loading = false;
    loadingOverlay.style.display = "none";
    btnParse.disabled = false;
    btnRun.disabled = false;
  }
}

// ── 事件绑定 ───────────────────────────────────────────
btnParse.addEventListener("click", parseCode);
btnRun.addEventListener("click", runCode);

btnClear.addEventListener("click", () => {
  editor.value = "";
  updateLineNumbers();
  statementsList.innerHTML = `<div class="empty-state">
    <svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" opacity=".3"><circle cx="12" cy="12" r="10"/><path d="M16 8l-4 4-4-4M16 14l-4 4-4-4"/></svg>
    <p>在左侧编写代码，点击「解析翻译」查看逐句解释</p>
  </div>`;
  overviewBar.style.display = "none";
  statSummary.style.display = "none";
});

btnLoadDemo.addEventListener("click", () => {
  editor.value = DEMO_CODE;
  updateLineNumbers();
});

// Ctrl+Enter 快捷键
editor.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
    e.preventDefault();
    if (e.shiftKey) {
      runCode();
    } else {
      parseCode();
    }
  }
});

// ── 健康检查 ───────────────────────────────────────────
async function checkHealth() {
  try {
    const data = await apiGet("/api/health");
    statusDot.className = "status-dot online";
    statusText.textContent = `Python ${data.version}`;
  } catch {
    statusDot.className = "status-dot error";
    statusText.textContent = "服务离线";
  }
}

// ── 初始化 ─────────────────────────────────────────────
updateLineNumbers();
checkHealth();
setInterval(checkHealth, 15000);
