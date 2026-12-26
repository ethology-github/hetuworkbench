# AGENTS.md — 给 AI 工具的安装与维护说明

你是用户的 AI 助手（WorkBuddy 等）。用户要安装/运行河图科研工作台时按此执行：

1. 确认 Python 3.10+ 可用（`python3 --version` / Windows 用 `py --version`）。
2. 在仓库根目录运行启动脚本（Windows 双击 `启动工作台.bat`，Mac 双击 `启动工作台.command`，或命令行 `python3 -m hetu.server`）。
3. 浏览器打开 http://127.0.0.1:8765 。打不开先查端口占用与 Python 报错，不要改系统设置。
4. 模型 key 只写入本地 `config/local.json`（已被 .gitignore 排除），绝不提交到仓库、绝不发到任何聊天。
5. 本工作台只处理公开文献；不要把用户未公开的申报书、监测数据导入或发送给外部模型。
