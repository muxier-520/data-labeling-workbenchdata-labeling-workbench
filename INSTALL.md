# 📦 安装与使用指南

本指南将帮助你快速安装和使用**数据标注多任务工作台**。

---

## 目录

- [系统要求](#-系统要求)
- [安装步骤](#-安装步骤)
  - [Windows](#windows)
  - [macOS](#macos)
  - [Linux](#linux)
- [配置 API](#-配置-api)
- [启动应用](#-启动应用)
- [功能使用](#-功能使用)
  - [文本分析](#1-文本分析)
  - [CSV 批量处理](#2-csv-批量处理)
  - [网页采集](#3-网页采集)
  - [AI 图片识别](#4-ai-图片识别)
  - [质量评估](#5-质量评估)
- [常见问题](#-常见问题)

---

## 💻 系统要求

| 组件 | 最低要求 |
|------|----------|
| 操作系统 | Windows 10+ / macOS 10.15+ / Ubuntu 18.04+ |
| Python | 3.10 或更高版本 |
| 内存 | 4GB RAM（推荐 8GB） |
| 磁盘空间 | 500MB（含浏览器） |
| 网络 | 需要访问 LLM API（可选） |

---

## 🚀 安装步骤

### Windows

#### 1. 安装 Python

从 [python.org](https://www.python.org/downloads/) 下载并安装 Python 3.10+，安装时勾选 **"Add Python to PATH"**。

验证安装：
```powershell
python --version
# 应显示 Python 3.10.x 或更高
```

#### 2. 克隆项目

```powershell
git clone https://github.com/your-username/data-labeling-workbench.git
cd data-labeling-workbench
```

#### 3. 创建虚拟环境

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

> 💡 如果遇到执行策略错误，运行：
> ```powershell
> Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser
> ```

#### 4. 安装依赖

```powershell
# 国内用户推荐使用清华源
pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple

# 或直接安装
pip install -r requirements.txt
```

#### 5. 安装浏览器

```powershell
python -m playwright install chromium
```

---

### macOS

#### 1. 安装 Python

使用 Homebrew：
```bash
brew install python@3.10
```

或从 [python.org](https://www.python.org/downloads/) 下载安装。

#### 2. 克隆项目

```bash
git clone https://github.com/your-username/data-labeling-workbench.git
cd data-labeling-workbench
```

#### 3. 创建虚拟环境

```bash
python3 -m venv .venv
source .venv/bin/activate
```

#### 4. 安装依赖

```bash
pip install -r requirements.txt
```

#### 5. 安装浏览器

```bash
python -m playwright install chromium
```

---

### Linux (Ubuntu/Debian)

#### 1. 安装 Python

```bash
sudo apt update
sudo apt install python3.10 python3.10-venv python3-pip
```

#### 2. 克隆项目

```bash
git clone https://github.com/your-username/data-labeling-workbench.git
cd data-labeling-workbench
```

#### 3. 创建虚拟环境

```bash
python3 -m venv .venv
source .venv/bin/activate
```

#### 4. 安装依赖

```bash
pip install -r requirements.txt
```

#### 5. 安装浏览器依赖

```bash
python -m playwright install-deps
python -m playwright install chromium
```

---

## 🔑 配置 API

### 方式一：环境变量（推荐）

**Windows PowerShell:**
```powershell
# 当前会话临时生效
$env:TextLabelApiKEY = "your-api-key-here"

# 永久生效（用户级别）
[Environment]::SetEnvironmentVariable("TextLabelApiKEY", "your-api-key-here", "User")
```

**Windows CMD:**
```cmd
set TextLabelApiKEY=your-api-key-here
```

**macOS/Linux:**
```bash
# 当前会话临时生效
export TextLabelApiKEY="your-api-key-here"

# 永久生效（添加到 shell 配置文件）
echo 'export TextLabelApiKEY="your-api-key-here"' >> ~/.zshrc  # macOS
# 或
echo 'export TextLabelApiKEY="your-api-key-here"' >> ~/.bashrc  # Linux
source ~/.zshrc  # 或 source ~/.bashrc
```

### 方式二：配置文件

```bash
# 复制示例配置
cp config/local_api.example.json config/local_api.json

# 编辑配置文件，填入你的 API Key
# Windows: notepad config/local_api.json
# macOS/Linux: nano config/local_api.json
```

配置文件示例：
```json
{
  "enabled": true,
  "base_url": "https://api.openai.com/v1",
  "api_key": "sk-your-api-key-here",
  "model": "gpt-4",
  "protocol": "openai"
}
```

> ⚠️ **安全提醒**: `config/local_api.json` 已在 `.gitignore` 中，不会被上传到 GitHub。

详见 [CONFIG_GUIDE.md](CONFIG_GUIDE.md)

---

## 🚀 启动应用

```bash
# 确保虚拟环境已激活
# Windows: .\.venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate

# 启动 Web UI
python ui.py
```

浏览器将自动打开 `http://127.0.0.1:8765`

### 命令行参数

```bash
# 指定端口
python ui.py --port 8080

# 指定主机
python ui.py --host 0.0.0.0

# 不自动打开浏览器
python ui.py --no-browser
```

---

## 📖 功能使用

### 1. 文本分析

1. 切换到「文本」标签页
2. 在文本框中输入或粘贴文本（多段落用空行分隔）
3. 点击「▶ 分析文本」
4. 查看结果：语义标签、情感、意图、关键词

### 2. CSV 批量处理

1. 切换到「CSV」标签页
2. 点击「选择文件」上传 CSV 文件
3. 选择文本列
4. 选择任务类型（可选）
5. 点击「▶ 分析 CSV」

### 3. 网页采集

1. 切换到「网页」标签页
2. 输入 URL（每行一个）
3. 配置选项：
   - 最多页面数
   - 等待时间
   - **截图 + AI 视觉分析**：自动截图并识别文字
   - **自动滚动**：触发懒加载内容
   - **点击展开**：CSS 选择器，展开折叠内容
4. 点击「▶ 抓取并分析」

### 4. AI 图片识别

1. 切换到「图片识别」标签页
2. 点击上传区域或拖拽图片
3. （可选）输入分析指令
4. 点击「▶ AI 分析图片」
5. 查看识别文本和分析结果

### 5. 质量评估

**回复质检:**
1. 切换到「回复质检」标签页
2. 输入指令和回复
3. 勾选「使用模型 API」（可选）
4. 点击「▶ 质检分类」

**Judgement 复核:**
1. 切换到「Judgement 复核」标签页
2. 输入指令、回复、Judgement
3. 点击「▶ 复核 Judgement」

**指令维度评价:**
1. 切换到「指令维度」标签页
2. 输入待评价指令
3. 点击「▶ 评价七维度」

**翻译语法检查:**
1. 切换到「中译英语法」标签页
2. 输入中文原文和英文译文
3. 点击「▶ 判定语法错误」

---

## ❓ 常见问题

### Q: 启动时报 "Playwright not found"

```bash
pip install playwright
python -m playwright install chromium
```

### Q: 浏览器启动失败

```bash
# 尝试安装系统依赖
python -m playwright install-deps

# 或指定已安装的浏览器
python ui.py
# 然后在网页中选择浏览器通道为 msedge 或 chrome
```

### Q: API 连接失败

1. 检查 API Key 是否正确配置
2. 确认网络连接正常
3. 检查防火墙设置
4. 尝试使用 `curl` 测试 API 连通性

### Q: 中文乱码

确保使用 UTF-8 编码：
```bash
# Windows PowerShell
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
```

### Q: 如何查看详细日志？

启动时可以将输出重定向到文件：
```bash
python ui.py > app.log 2>&1
```

---

## 🛠️ 开发相关

### 项目结构

```
src/text_label_assistant/
├── analyzer.py         # 文本分析核心
├── evaluator.py        # 质量评估模块
├── crawler.py          # 网页采集器
├── ocr.py              # AI 视觉识别
├── local_api.py        # LLM API 客户端
├── webapp.py           # Web 服务器
└── cli.py              # 命令行接口
```

### 运行测试

```bash
# 启动服务
python ui.py &

# 测试 API
curl -X POST http://127.0.0.1:8765/api/analyze-text \
  -H "Content-Type: application/json" \
  -d '{"text": "测试文本"}'
```

---

## 📞 获取帮助

- 📖 查看 [README.md](README.md) 项目说明
- 🔐 查看 [CONFIG_GUIDE.md](CONFIG_GUIDE.md) API 配置指南
- 🐛 提交 [Issue](https://github.com/your-username/data-labeling-workbench/issues)

---

<p align="center">祝你使用愉快！🎉</p>
