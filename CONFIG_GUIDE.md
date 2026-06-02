# 🔐 API Key 安全配置指南

本文档说明如何安全地配置 LLM API Key，保护你的敏感信息。

---

## 🚨 为什么需要配置？

项目使用大语言模型（LLM）提供智能分析功能，需要 API Key 进行身份验证。

**安全说明：**
- `config/local_api.json` 包含你的 API Key
- 该文件已在 `.gitignore` 中排除，**不会被上传到 GitHub**
- 推荐使用环境变量存储 API Key（更安全）

---

## 🔧 配置方式

### 方式一：环境变量（推荐）

环境变量不会被写入文件，更加安全。

#### Windows PowerShell

```powershell
# 当前会话临时生效（关闭终端后失效）
$env:TextLabelApiKEY = "your-api-key-here"

# 当前用户永久生效（推荐）
[Environment]::SetEnvironmentVariable("TextLabelApiKEY", "your-api-key-here", "User")

# 查看是否设置成功
[Environment]::GetEnvironmentVariable("TextLabelApiKEY", "User")
```

#### Windows CMD

```cmd
# 当前会话临时生效
set TextLabelApiKEY=your-api-key-here
```

#### macOS

```bash
# 当前会话临时生效
export TextLabelApiKEY="your-api-key-here"

# 永久生效（添加到 .zshrc）
echo 'export TextLabelApiKEY="your-api-key-here"' >> ~/.zshrc
source ~/.zshrc

# 验证配置
echo $TextLabelApiKEY
```

#### Linux

```bash
# 当前会话临时生效
export TextLabelApiKEY="your-api-key-here"

# 永久生效（添加到 .bashrc）
echo 'export TextLabelApiKEY="your-api-key-here"' >> ~/.bashrc
source ~/.bashrc

# 验证配置
echo $TextLabelApiKEY
```

---

### 方式二：配置文件

如果不想使用环境变量，可以使用配置文件。

#### 步骤 1：复制示例配置

```bash
cp config/local_api.example.json config/local_api.json
```

#### 步骤 2：编辑配置文件

**Windows:**
```powershell
notepad config/local_api.json
```

**macOS/Linux:**
```bash
nano config/local_api.json
```

#### 步骤 3：填入你的配置

```json
{
  "enabled": true,
  "base_url": "https://api.openai.com/v1",
  "api_key": "sk-your-api-key-here",
  "model": "gpt-4",
  "protocol": "openai",
  "system_prompt": "你是数据标注工作台的预标注助手。",
  "timeout": 90,
  "temperature": 0.1,
  "max_tokens": 1600
}
```

---

## 📋 支持的 API 服务

| 服务商 | 协议 | Base URL | 需要 API Key |
|--------|------|----------|--------------|
| Ollama | OpenAI | `http://127.0.0.1:11434/v1` | ❌ |
| LM Studio | OpenAI | `http://127.0.0.1:1234/v1` | ❌ |
| OpenAI | OpenAI | `https://api.openai.com/v1` | ✅ |
| DeepSeek | OpenAI | `https://api.deepseek.com` | ✅ |
| Mimo | OpenAI | `https://token-plan-cn.xiaomimimo.com/v1` | ✅ |
| Mimo | Anthropic | `https://token-plan-cn.xiaomimimo.com/anthropic` | ✅ |

---

## ✅ 验证配置

启动应用后，在右侧「模型 API」区域：

1. 填写或确认配置信息
2. 点击「测试」按钮
3. 如果显示「测试通过：模型名 · OK」，说明配置成功

如果测试失败，请检查：
- API Key 是否正确
- Base URL 是否可访问
- 网络连接是否正常
- 防火墙是否阻止

---

## 🛡️ 安全最佳实践

### ✅ 推荐做法

1. **使用环境变量**存储 API Key
2. **不要**将 API Key 提交到 Git 仓库
3. **定期轮换** API Key
4. **限制 API Key 权限**（如果服务商支持）
5. **使用 .env 文件**（确保 .env 在 .gitignore 中）

### ❌ 避免做法

1. 不要在代码中硬编码 API Key
2. 不要在公共仓库中提交包含 API Key 的文件
3. 不要通过邮件或聊天工具分享 API Key
4. 不要在客户端代码中暴露 API Key

### 🔒 .env 文件方式（可选）

如果想使用 .env 文件：

1. 安装 python-dotenv：
   ```bash
   pip install python-dotenv
   ```

2. 创建 `.env` 文件：
   ```
   TextLabelApiKEY=your-api-key-here
   ```

3. 确保 `.env` 在 `.gitignore` 中

4. 在代码中加载（项目已自动支持）

---

## 🐛 常见问题

### Q: 设置了环境变量但程序没识别到？

**Windows:** 需要重启终端或 IDE 才能读取新的环境变量。

**macOS/Linux:** 运行 `source ~/.zshrc` 或 `source ~/.bashrc` 使配置生效。

### Q: API Key 被误提交到 Git 了怎么办？

1. **立即撤销** API Key（在服务商控制台）
2. 生成新的 API Key
3. 更新本地配置
4. 从 Git 历史中清除（如果已推送）：
   ```bash
   # 使用 BFG Repo-Cleaner 或 git filter-branch
   ```

### Q: 如何检查 .gitignore 是否生效？

```bash
# 检查文件是否被忽略
git check-ignore -v config/local_api.json

# 应该输出：
# .gitignore:4:config/local_api.json	config/local_api.json
```

### Q: 多个用户共享项目时如何配置？

每个用户应该：
1. 克隆项目
2. 配置自己的 API Key（使用环境变量）
3. 不要提交本地配置文件

---

## 📞 获取帮助

如果遇到配置问题：

1. 查看 [README.md](README.md) 项目说明
2. 查看 [INSTALL.md](INSTALL.md) 安装指南
3. 提交 [Issue](https://github.com/your-username/data-labeling-workbench/issues)

---

<p align="center">安全配置，安心使用！🔒</p>
