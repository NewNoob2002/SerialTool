# SerialTool

一个面向调试代理和人工终端使用的现代化串口工具。

## 功能

- 彩色终端串口监视：自动给 `ERROR/WARN/INFO/OK` 等日志上色。
- 普通 CLI：列端口、发送数据、持续监视、保存 JSONL 日志。
- MCP stdio server：可让支持 MCP 的客户端直接列端口、打开串口、读取日志、写入数据。
- 无 GUI 依赖，适合在 Codex/终端/远程环境里使用。

## 安装

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e .
```

## CLI 用法

```bash
.venv/bin/serialtool list
.venv/bin/serialtool list --json
.venv/bin/serialtool monitor --port /dev/ttyUSB0 --baud 115200 --timestamp
.venv/bin/serialtool monitor --auto --baud 115200 --timestamp
.venv/bin/serialtool monitor --port COM3 --baud 921600 --hex --save logs/uart.jsonl
.venv/bin/serialtool send --port /dev/ttyUSB0 --baud 115200 "status?"
```

`monitor` 默认只读取串口。如果希望从当前终端输入并发送到串口，加 `--stdin`：

```bash
.venv/bin/serialtool monitor --port /dev/ttyUSB0 --baud 115200 --stdin
```

常用体验参数：

- `list` 默认隐藏 Linux 下低价值的 `/dev/ttyS*` 占位端口；用 `list --all` 查看完整列表。
- `--auto` 自动选择更像 USB 串口的端口。
- `--duration 5` 采集 5 秒后自动退出。
- `--color auto|always|never` 控制 ANSI 颜色；`--no-color` 等价于 `--color never`。
- `--batch-size` 和 `--flush-interval` 控制高频日志输出批量刷新。
- `--log-flush-interval` 控制 JSONL 日志文件 flush 频率。
- `--quiet` 隐藏 monitor 启动提示。

## 颜色规则

日志等级标记会给整行上色，大小写不敏感：

- `[E]` 红色加粗
- `[W]` 黄色加粗
- `[I]` 绿色
- `[D]` 青色
- `[V]` 灰色

显式前景/背景色标记会按出现位置生效：

```text
[F_RED]error[RESET]
[F_GREEN][B_BLACK]ok[RESET]
[B_BLUE]panel[B_NULL]
```

支持的前景色：`F_BLACK`、`F_RED`、`F_GREEN`、`F_YELLOW`、`F_BLUE`、`F_MAGENTA`、`F_CYAN`、`F_WHITE`。

支持的背景色：`B_NULL`、`B_BLACK`、`B_RED`、`B_GREEN`、`B_YELLOW`、`B_BLUE`、`B_MAGENTA`、`B_CYAN`、`B_WHITE`。

使用 `--no-color` 时，显式颜色标记会被剥离，只输出正文。

## MCP 用法

启动 MCP server：

```bash
.venv/bin/serialtool mcp
```

可用工具：

- `serial_list_ports`
- `serial_open`
- `serial_read`
- `serial_write`
- `serial_close`

示例 MCP 配置片段：

```json
{
  "mcpServers": {
    "serialtool": {
      "command": "/home/gtc/Desktop/workspace/SerialTool/.venv/bin/serialtool",
      "args": ["mcp"]
    }
  }
}
```

## 构建单文件可执行版

当前项目可以构建为一个可直接执行的单文件：

```bash
.venv/bin/python scripts/build_zipapp.py
```

构建产物：

```bash
dist/serialtool
```

安装到当前用户全局 PATH：

```bash
install -m 0755 dist/serialtool /home/gtc/.npm-global/bin/serialtool
```

安装后可在任意项目中直接使用：

```bash
serialtool list
serialtool mcp
```

开发时也可以直接使用源码目录：

```json
{
  "mcpServers": {
    "serialtool": {
      "command": "/home/gtc/Desktop/workspace/SerialTool/.venv/bin/python",
      "args": ["-m", "serialtool", "mcp"],
      "cwd": "/home/gtc/Desktop/workspace/SerialTool"
    }
  }
}
```
