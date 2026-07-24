# AI Agent Skills

个人维护的 AI Agent Skills 集合，可同时用于 Codex 和 Claude Code。

## Skills

### easyeda-schematic-analyzer

分析嘉立创 EDA / EasyEDA 原理图连接关系，适用于接口追踪、电源树检查和硬件设计审查。

- 解析 EasyEDA Standard 原理图 JSON、工程目录和 ZIP 中的可读 JSON。
- 解析嘉立创 EDA Pro 导出的 `PROTEL NETLIST 2.0` `.net` 网表。
- 按器件或网络查询，返回元件参考号、引脚号、符号引脚名和网络名。
- 对 `.net` 输入使用显式网表连接；不会从截图、PDF 或元件位置猜测连接关系。

要求：Python 3，无第三方 Python 依赖。

```bash
python3 easyeda-schematic-analyzer/scripts/easyeda_schematic.py overview <工程文件或目录>
python3 easyeda-schematic-analyzer/scripts/easyeda_schematic.py query <工程文件或目录> --component U1
python3 easyeda-schematic-analyzer/scripts/easyeda_schematic.py query <工程文件或目录> --net VBUS
```

安装时，将 `easyeda-schematic-analyzer/` 放入相应的 skills 目录：

```text
# Codex
~/.codex/skills/easyeda-schematic-analyzer/

# Claude Code（全局或项目内）
~/.claude/skills/easyeda-schematic-analyzer/
<project>/.claude/skills/easyeda-schematic-analyzer/
```

`agents/openai.yaml` 仅提供 Codex 的界面元数据；Claude Code 会忽略该文件并正常使用 `SKILL.md` 与脚本。
