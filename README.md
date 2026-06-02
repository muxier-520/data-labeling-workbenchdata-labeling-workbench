# 📊 数据标注多任务工作台

> 文本语义预标注与浏览器采集助手 — 集成 AI 视觉识别的智能数据标注工具

[![Python](https://img.shields.io/badge/Python-3.10+-blue.svg)](https://python.org)
[![License](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

---

## 📖 项目简介

这是一个面向数据标注工作的**本地化智能工具**，结合了规则引擎与大语言模型（LLM）能力，提供文本分析、质量评估、网页采集与 AI 视觉识别等功能。

### ✨ 核心特性

| 功能 | 说明 |
|------|------|
| 📝 **文本语义分析** | 自动识别语义标签、情感倾向、意图分类、关键词提取 |
| 📋 **CSV 批量处理** | 支持多种任务类型的批量分析 |
| 🌐 **智能网页采集** | 自动滚动、点击展开、等待动态内容加载 |
| 📸 **AI 视觉识别** | 截图自动 OCR + 语义分析，支持手动上传图片 |
| ✅ **回复质量评估** | 检测指令遵循错误、事实错误、逻辑错误、语言混杂 |
| 🔍 **Judgement 复核** | 审查 AI 评判的准确性 |
| 📐 **指令维度评价** | 7 维度评估指令质量 |
| 🌏 **翻译语法检查** | 中译英语法错误检测与评分 |

### 🏗️ 技术架构

```
┌─────────────────────────────────────────────────────────────┐
│                    Web UI (HTML/CSS/JS)                      │
├─────────────────────────────────────────────────────────────┤
│                    Python HTTP Server                        │
├──────────────┬──────────────┬───────────────┬───────────────┤
│  文本分析引擎 │  质量评估模块 │  网页采集模块  │  AI 视觉模块  │
│  analyzer.py │ evaluator.py │  crawler.py   │   ocr.py      │
├──────────────┴──────────────┴───────────────┴───────────────┤
│                  LLM API Client (OpenAI/Anthropic)           │
└─────────────────────────────────────────────────────────────┘
```

### 🛠️ 技术栈

- **后端**: Python 3.10+，原生 HTTP Server，Playwright 浏览器自动化
- **前端**: 纯 HTML/CSS/JavaScript（无框架依赖）
- **AI**: 支持 OpenAI / Anthropic 协议的任何 LLM API
- **依赖**: 仅需 `playwright`，其余均为 Python 标准库

---

## 🚀 快速开始

### 环境要求

- Python 3.10 或更高版本
- 现代浏览器（Chrome/Edge/Firefox）

### 安装步骤

```bash
# 1. 克隆项目
git clone https://github.com/your-username/data-labeling-workbench.git
cd data-labeling-workbench

# 2. 创建虚拟环境
python -m venv .venv
source .venv/bin/activate  # Linux/Mac
# 或
.\.venv\Scripts\Activate   # Windows

# 3. 安装依赖
pip install -r requirements.txt

# 4. 安装 Playwright 浏览器
python -m playwright install chromium
```

### 启动应用

```bash
python ui.py
```

浏览器将自动打开 `http://127.0.0.1:8765`

> 💡 **国内加速**: 使用清华源安装依赖
> ```bash
> pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
> ```

---

## 📚 功能详解

### 1️⃣ 文本语义分析

- 自动分类：客户咨询、投诉反馈、技术问题、样本异常等 7 大类
- 情感分析：正面/负面/中性，带置信度评分
- 意图识别：咨询、投诉、技术求助、紧急求助
- 关键词提取：基于标签词库 + 频率统计

### 2️⃣ CSV 批量处理

支持多种任务类型：
- `semantic_text` - 普通文本语义分析
- `response_audit` - 回复质量审核
- `judgement_review` - Judgement 复核
- `instruction_dimensions` - 指令维度评价
- `translation_grammar` - 翻译语法检查

### 3️⃣ 智能网页采集

```mermaid
graph LR
    A[输入 URL] --> B{启用截图?}
    B -->|是| C[截取页面]
    B -->|否| D[提取文本]
    C --> E[AI 视觉识别]
    E --> F[合并分析]
    D --> F
```

自动化选项：
- ✅ 自动滚动（触发懒加载）
- ✅ 点击展开（CSS 选择器）
- ✅ 等待元素（动态内容加载）
- ✅ 多种等待策略（domcontentloaded/networkidle/load）

### 4️⃣ AI 视觉识别

- **自动模式**: 网页爬取时自动截图并识别
- **手动模式**: 上传本地图片进行分析
- **识别结果**: 专用文本框显示原始识别内容
- **分析结果**: 语义标签、情感、意图等深度分析

### 5️⃣ 质量评估体系

| 评估维度 | 检测内容 |
|----------|----------|
| 指令遵循 | 是否满足用户明确要求 |
| 事实正确 | 年份、来源、归属是否准确 |
| 内容逻辑 | 是否存在自相矛盾 |
| 语言混杂 | 中英文混用检测 |
| 其他错误 | 过短回复、AI 身份泄露等 |

---

## 📁 项目结构

```
data-labeling-workbench/
├── 📄 README.md              # 项目说明
├── 📄 INSTALL.md             # 安装指南
├── 📄 CONFIG_GUIDE.md        # API Key 配置指南
├── 📄 requirements.txt       # Python 依赖
├── 🚀 ui.py                  # Web UI 启动入口
├── 🖥️ run.py                 # CLI 启动入口
│
├── 📂 config/                # 配置文件
│   ├── labels.json           # 语义标签关键词
│   ├── local_api.json        # API 配置（⚠️ 不上传）
│   └── local_api.example.json # API 配置示例
│
├── 📂 src/text_label_assistant/  # 核心代码
│   ├── analyzer.py           # 文本分析引擎
│   ├── evaluator.py          # 质量评估模块
│   ├── annotation_tasks.py   # 扩展标注任务
│   ├── crawler.py            # 网页采集器
│   ├── ocr.py                # AI 视觉识别
│   ├── local_api.py          # LLM API 客户端
│   ├── cli.py                # 命令行接口
│   └── webapp.py             # Web 服务器
│
├── 📂 web/                   # 前端静态文件
│   ├── index.html
│   └── assets/
│       ├── app.js
│       └── app.css
│
├── 📂 data/                  # 示例数据
│   ├── texts.example.csv
│   └── urls.example.txt
│
└── 📂 outputs/               # 输出结果（自动创建）
```

---

## 🔧 配置说明

### API Key 安全

⚠️ **重要**: `config/local_api.json` 包含你的 API Key，已在 `.gitignore` 中排除。

**推荐方式**: 使用环境变量

```bash
# Windows PowerShell
$env:TextLabelApiKEY = "your-api-key"

# Linux/Mac
export TextLabelApiKEY="your-api-key"
```

详见 [CONFIG_GUIDE.md](CONFIG_GUIDE.md)

### 支持的 LLM 服务

| 服务商 | 协议 | Base URL |
|--------|------|----------|
| Ollama | OpenAI | `http://127.0.0.1:11434/v1` |
| LM Studio | OpenAI | `http://127.0.0.1:1234/v1` |
| OpenAI | OpenAI | `https://api.openai.com/v1` |
| DeepSeek | OpenAI | `https://api.deepseek.com` |
| Mimo | OpenAI | `https://token-plan-cn.xiaomimimo.com/v1` |
| Mimo | Anthropic | `https://token-plan-cn.xiaomimimo.com/anthropic` |

---

## 💻 命令行用法

### 分析 CSV 文本

```bash
python run.py analyze \
  --input data/texts.example.csv \
  --text-column text \
  --out outputs/analysis.csv \
  --jsonl outputs/analysis.jsonl
```

### 网页采集分析

```bash
python run.py crawl \
  --urls data/urls.example.txt \
  --out outputs/crawl.csv \
  --max-pages 5 \
  --delay 1
```

高级选项：
```bash
# 使用 Edge 浏览器
python run.py crawl --urls data/urls.example.txt --browser-channel msedge

# 可见浏览器模式（需要手动登录时）
python run.py crawl --urls data/urls.example.txt --headful --wait 8
```

---

## 🤝 贡献指南

欢迎提交 Issue 和 Pull Request！

1. Fork 项目
2. 创建功能分支 (`git checkout -b feature/AmazingFeature`)
3. 提交更改 (`git commit -m 'Add some AmazingFeature'`)
4. 推送到分支 (`git push origin feature/AmazingFeature`)
5. 创建 Pull Request

---

## 📄 许可证

本项目采用 MIT 许可证 - 详见 [LICENSE](LICENSE) 文件

---

## 🙏 致谢

- [Playwright](https://playwright.dev/) - 浏览器自动化
- [Python](https://python.org/) - 编程语言

---

<p align="center">如果这个项目对你有帮助，请给个 ⭐ Star 支持一下！</p>
