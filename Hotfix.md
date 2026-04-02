# Qwen Chat App - 问题修复记录 (Hotfix)

本文档记录了从需求提出到最终实现过程中遇到的所有问题、原因分析和解决方案。

---

## 目录

1. [Session 切换 Bug](#1-session-切换-bug)
2. [Markdown 复制功能失效](#2-markdown-复制功能失效)
3. [钉钉机器人事件循环冲突](#3-钉钉机器人事件循环冲突)
4. [钉钉机器人 reply_markdown 参数错误](#4-钉钉机器人-reply_markdown-参数错误)
5. [qwen CLI stdin 输入问题](#5-qwen-cli-stdin-输入问题)
6. [前端 highlight.js 加载错误](#6-前端-highlightjs-加载错误)
7. [Session TTL 过期问题](#7-session-ttl-过期问题)

---

## 1. Session 切换 Bug

### 问题描述
页面有 3 个 session，切换到其他 session 时，右侧问答页面仍显示第一个 session 的内容。

### 错误现象
```javascript
// 浏览器 console 报错
Failed to load session: ReferenceError: hljs is not defined
```

### 根本原因
`renderMessages` 函数使用了全局 `sessions` 数组，而不是从 API 获取的 session 数据。

```javascript
// ❌ 错误代码
function renderMessages(messages) {
    // messages 参数被忽略，使用了错误的 sessions 数组
    const messages = sessions.find(s => s.session_id === currentSessionId)?.messages || [];
}
```

### 解决方案
修改 `selectSession` 和 `renderMessages` 函数，确保使用 API 返回的数据：

```javascript
// ✅ 正确代码
async function selectSession(sessionId) {
    if (sessionId === currentSessionId) return;
    
    // 先清除 currentSessionId
    currentSessionId = null;
    chatMessages.innerHTML = '<div class="loading-spinner">Loading...</div>';
    
    try {
        const response = await fetch(`${API_BASE}/sessions/${sessionId}`);
        const session = await response.json();

        currentSessionId = sessionId;
        renderMessages(session.messages);  // 使用 API 返回的 messages
    } catch (error) {
        console.error('Failed to load session:', error);
    }
}
```

### 相关文件
- `static/app.js`

---

## 2. Markdown 复制功能失效

### 问题描述
点击复制按钮，复制的内容不是原始 Markdown 格式，表格和链接格式丢失。

### 根本原因
1. 渲染后的 HTML 没有存储原始 Markdown 内容
2. 复制时只能获取渲染后的文本或 HTML

### 解决方案
在 `createMessageHTML` 和 `streamResponse` 中存储原始 Markdown 到 data 属性：

```javascript
// 存储原始 Markdown
function createMessageHTML(role, content, timestamp) {
    const renderedContent = md.render(content);
    const escapedContent = escapeHtml(content);
    
    return `
        <div class="message message-${role}">
            <div class="message-content">
                <div class="message-content-rendered" 
                     data-raw-markdown="${escapedContent}">
                    ${renderedContent}
                </div>
                <!-- 复制按钮 -->
            </div>
        </div>
    `;
}

// 复制时从 data 属性获取
function copyMessage(btn, format) {
    const contentRendered = messageEl.querySelector('.message-content-rendered');
    
    if (format === 'markdown') {
        const rawMarkdown = contentRendered.getAttribute('data-raw-markdown');
        // 反转义 HTML 实体
        const textarea = document.createElement('textarea');
        textarea.innerHTML = rawMarkdown;
        textToCopy = textarea.value;
    }
}
```

### 相关文件
- `static/app.js`

---

## 3. 钉钉机器人事件循环冲突

### 问题描述
```
Error: Task <Task pending> got Future <Future pending> attached to a different loop
```

### 根本原因
`dingtalk_stream` SDK 在独立线程中运行，创建了自己的事件循环。而 `aiohttp.ClientSession` 是在主事件循环中创建的，导致跨事件循环访问冲突。

### 错误代码
```python
# ❌ 在 dingtalk_stream 的线程中使用主循环创建的 ClientSession
async def process(self, callback):
    async with aiohttp.ClientSession() as session:  # 错误！
        async with session.post(url) as resp:
            # ...
```

### 解决方案
创建完全同步的 `SyncQwenClient`，使用 `subprocess.run` 和 `requests`：

```python
# ✅ 正确代码
class SyncQwenClient:
    def chat(self, messages: List[Dict]) -> str:
        context = self._build_context(messages)
        
        # 使用 subprocess.run (同步)
        result = subprocess.run(
            ["qwen", "-y", "-i"],
            input=context,
            capture_output=True,
            text=True,
            timeout=120
        )
        return result.stdout.strip()

# Handler 中使用 run_in_executor 避免阻塞
async def process(self, callback):
    loop = asyncio.get_event_loop()
    response_text = await loop.run_in_executor(
        None,
        lambda: self.qwen_client.chat(messages)
    )
```

### 架构对比

| 组件 | Web 界面 | DingTalk Bot |
|------|---------|-------------|
| Qwen 客户端 | 异步 (async) | 同步 (SyncQwenClient) |
| HTTP 请求 | httpx (async) | requests (sync) |
| 事件循环 | FastAPI 主循环 | dingtalk_stream 独立循环 |
| 流式输出 | ✅ 支持 | ❌ 整块返回 |

### 相关文件
- `dingtalk_bot.py`

---

## 4. 钉钉机器人 reply_markdown 参数错误

### 问题描述
```
TypeError: reply_markdown() missing 1 required positional argument: 'incoming_message'
```

### 根本原因
`reply_markdown` 需要 3 个参数，但调用时只传了 2 个。

### SDK 签名
```python
def reply_markdown(self, title: str, text: str, incoming_message: ChatbotMessage)
```

### 错误代码
```python
# ❌ 错误调用
self.reply_markdown("🤔 Thinking...", incoming_message)  # 缺少 text 参数
```

### 正确代码
```python
# ✅ 正确调用
self.reply_text("🤔 Thinking...", incoming_message)  # 简单消息用 reply_text
self.reply_markdown("Qwen Response", response_text, incoming_message)  # Markdown 需要 title + text
```

### 参数对比

| 方法 | 参数 | 示例 |
|------|------|------|
| `reply_text` | `(text, incoming_message)` | `self.reply_text("Hello", msg)` |
| `reply_markdown` | `(title, text, incoming_message)` | `self.reply_markdown("Title", "**bold**", msg)` |

### 相关文件
- `dingtalk_bot.py`

---

## 5. qwen CLI stdin 输入问题

### 问题描述
```
qwen CLI error (code 1): No input provided via stdin. 
Input can be provided by piping data into gemini or using the --prompt option.
```

### 根本原因
1. 空消息或格式错误的消息被传递给 qwen CLI
2. `subprocess.Popen` 在某些情况下 stdin 处理不稳定
3. 没有验证输入内容

### 错误代码
```python
# ❌ 可能传入空字符串
def _run_qwen_cli(self, context: str) -> str:
    process = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE
    )
    stdout, stderr = process.communicate(input=context.encode('utf-8'))
```

### 解决方案
```python
# ✅ 正确代码
def _build_context(self, messages: List[Dict]) -> str:
    """确保总有有效输入"""
    if not messages:
        return "User: Hello"  # 默认输入
    
    context_parts = []
    for msg in messages:
        content = msg.get("content", "")
        if not content:
            continue  # 跳过空内容
        context_parts.append(f"User: {content}")
    
    if not context_parts:
        return "User: Hello"  # 确保总有输入
    
    return "\n\n".join(context_parts)

def _run_qwen_cli(self, context: str) -> str:
    """验证输入并使用 subprocess.run"""
    if not context or not context.strip():
        raise ValueError("Context cannot be empty")
    
    result = subprocess.run(
        ["qwen", "-y", "-i"],
        input=context,      # 直接传字符串
        capture_output=True,
        text=True,          # 自动处理编码
        timeout=120
    )
    
    if result.returncode != 0:
        raise Exception(f"qwen CLI error: {result.stderr}")
    
    return result.stdout.strip()
```

### 关键点
1. 使用 `subprocess.run` 替代 `Popen`（更稳定）
2. 使用 `text=True` 自动处理编码
3. 输入验证和默认值保护
4. 添加调试日志

### 相关文件
- `dingtalk_bot.py`

---

## 6. 前端 highlight.js 加载错误

### 问题描述
```
Uncaught ReferenceError: hljs is not defined
Uncaught SyntaxError: Identifier 'IDENT_RE' has already been declared
```

### 根本原因
1. highlight.js 通过 CDN 加载，但可能加载顺序或作用域问题
2. 某些版本使用 ES 模块格式，与直接 script 标签加载冲突

### 解决方案
```javascript
// ✅ 正确代码 - 使用 window.hljs 检查
const md = window.markdownit({
    highlight: function(str, lang) {
        if (lang && window.hljs && window.hljs.getLanguage && window.hljs.getLanguage(lang)) {
            try {
                return window.hljs.highlight(str, { language: lang }).value;
            } catch (__) {}
        }
        return md.utils.escapeHtml(str);
    }
});
```

### HTML 加载顺序
```html
<!-- 1. 先加载 highlight.js core -->
<script src="https://cdn.jsdelivr.net/npm/highlight.js@11/lib/core.min.js"></script>

<!-- 2. 加载语言包 -->
<script src="https://cdn.jsdelivr.net/npm/highlight.js@11/lib/languages/python.min.js"></script>

<!-- 3. 最后加载应用代码 -->
<script src="/static/app.js"></script>
```

### 相关文件
- `templates/index.html`
- `static/app.js`

---

## 7. Session TTL 过期问题

### 问题描述
配置的 3 个 session，过一段时间后只剩 2 个或更少。

### 根本原因
`SESSION_TTL=3600`（1 小时），过期的 session 会被 Redis 自动删除。

### 解决方案
修改 `.env` 配置：

```env
# Session Configuration
# 604800 seconds = 7 days (default)
# 3600 seconds = 1 hour
SESSION_TTL=604800
```

### Session 过期机制
- 每次访问 session 时，TTL 会重置
- 超过 TTL 未访问的 session 会被 Redis 自动删除
- 删除后无法恢复，需要重新创建

### 相关文件
- `.env`
- `.env.example`
- `session_manager.py`

---

## 8. 钉钉 Session 不显示内容

### 问题描述
1. 左侧显示很多 "DingTalk Chat..." 的 session
2. 即使成功的 session，右侧也没有内容显示

### 根本原因
`_add_message` 方法是空的，消息没有保存到 Redis：

```python
# ❌ 错误代码
def _add_message(self, session_id: str, role: str, content: str):
    pass  # 没有实际保存
```

### 解决方案
1. 添加专用的保存消息 API 端点
2. 在 `_add_message` 中调用 API 保存

```python
# ✅ 正确代码
# routes.py - 新增端点
@router.post("/sessions/{session_id}/messages")
async def save_message(session_id: str, request: dict, session_manager):
    role = request.get("role")
    content = request.get("content")
    await session_manager.add_message(session_id, role, content)

# dingtalk_bot.py - 调用 API
def _add_message(self, session_id: str, role: str, content: str):
    response = requests.post(
        f"http://localhost:8000/api/sessions/{session_id}/messages",
        json={"role": role, "content": content},
        timeout=10
    )
```

### 相关文件
- `routes.py`
- `dingtalk_bot.py`

---

## 9. 钉钉用户消息不显示

### 问题描述
DingTalk session 中只显示 AI 回复，不显示用户发送的消息。

### 根本原因
只保存了 AI 回复，没有保存用户消息：

```python
# ❌ 错误代码 - 只保存了 assistant 消息
messages.append({"role": "user", "content": text})  # 仅添加到内存
self._add_message(session_id, "assistant", response_text)  # 保存到 Redis
```

### 解决方案
在发送给 Qwen 之前，先保存用户消息到 Redis：

```python
# ✅ 正确代码
# Add current message to history (for Qwen)
messages.append({"role": "user", "content": text})

# Save user message to Redis (for web UI)
self._add_message(session_id, "user", text)

# Get response from Qwen
response_text = await self.qwen_client.chat(messages)

# Save assistant response
self._add_message(session_id, "assistant", response_text)
```

### 相关文件
- `dingtalk_bot.py`

---

## 10. 消息布局优化

### 需求
用户消息居左，AI 消息居右，模拟真实聊天体验。

### 解决方案
使用 CSS flexbox 的 `flex-direction`：

```css
/* 用户消息 - 从左到右 */
.message-user {
    flex-direction: row;
}

/* AI 消息 - 从右到左 */
.message-assistant {
    flex-direction: row-reverse;
    justify-content: flex-end;
}

/* 限制消息宽度 */
.message-content {
    max-width: 70%;
}
```

### 效果
```
┌─────────────────────────────────┐
│  👤 Hello!          [User]      │  ← 用户消息居左
│      [AI]            🤖 Hi!     │  ← AI 消息居右
│  👤 How are you?    [User]      │  ← 用户消息居左
└─────────────────────────────────┘
```

### 相关文件
- `static/style.css`

---

## 11. 飞书 WebSocket 模式实现

### 背景
飞书支持两种事件订阅模式：
1. **HTTP Callback** - 需要公网 IP 和开放端口
2. **WebSocket** - 出站连接，无需开放端口

### 最终实现
使用官方 `lark_oapi` SDK 的 WebSocket 模式：

```python
import lark_oapi as lark

# 创建事件处理器
event_handler = lark.EventDispatcherHandler.builder("", "") \
    .register_p2_im_message_receive_v1(handler) \
    .register_p1_customized_event("im.message.receive_v1", handler) \
    .build()

# 创建 WebSocket 客户端
cli = lark.ws.Client(
    app_id, 
    app_secret,
    event_handler=event_handler,
    log_level=lark.LogLevel.INFO
)

# 启动（阻塞调用）
cli.start()
```

### 事件类型
飞书有两种事件格式：
1. **P2ImMessageReceiveV1** - v2.0 schema（推荐）
2. **CustomizedEvent** - v1.0 schema（兼容）

### 消息格式
```json
{
  "schema": "2.0",
  "header": {
    "event_type": "im.message.receive_v1"
  },
  "event": {
    "message": {
      "chat_id": "oc_xxx",
      "content": "{\"text\":\"hello\"}"
    },
    "sender": {
      "sender_id": {
        "user_id": "xxx"
      }
    }
  }
}
```

### 架构对比

| 特性 | HTTP Callback | WebSocket |
|------|--------------|-----------|
| 连接方式 | 入站（需要开放端口） | 出站（无需开放端口） |
| 配置难度 | 中等 | 简单 |
| 可靠性 | 高 | 高（SDK 自动重连） |
| 依赖 | 无 | lark_oapi SDK |
| 推荐场景 | 有公网 IP | 内网/无公网 IP |

### 相关文件
- `feishu_bot.py`
- `demo_feishu_v3.py`（参考实现）
- `.env.example`

### 参考文档
- [飞书事件订阅概览](https://open.feishu.cn/document/server-docs/event-subscription-guide/overview)
- [lark-oapi SDK](https://github.com/larksuite/lark-oapi)

---

## 12. 飞书机器人消息重复处理

### 问题描述
从飞书发送一条消息，机器人收到并回复了两次。

### 日志现象
```
[FeishuBot] [12:02:17,277] Message from bcfe5be4: 帮我整理一份关于动物的冷知识...
[FeishuBot] [12:02:36,937] Message from bcfe5be4: 帮我整理一份关于动物的冷知识...  ← 重复
```

### 根本原因
飞书 WebSocket 有**消息重试机制**：
- 如果 SDK 没有正确确认消息，飞书会在几秒后重新推送
- 同一条消息有相同的 `message_id`
- 我们没有检查重复，导致处理了两次

### 解决方案
添加**消息去重机制**：

```python
class FeishuBotProcess:
    def __init__(self, ...):
        # 使用 set 存储已处理的消息 ID
        self._processed_messages: set = set()
    
    def _do_p2_im_message_receive_v1(self, data):
        message_id = message.message_id
        
        # 检查是否已处理
        if message_id in self._processed_messages:
            self.logger.debug(f"Duplicate message ignored: {message_id}")
            return
        
        # 标记为已处理
        self._processed_messages.add(message_id)
        
        # 处理消息...
```

### 去重机制说明

| 组件 | 说明 |
|------|------|
| `_processed_messages` | `set` 存储已处理的消息 ID |
| 检查重复 | `if message_id in self._processed_messages` |
| 标记处理 | `self._processed_messages.add(message_id)` |
| 清理策略 | 可选：限制最大数量，定期清理 |

### 相关文件
- `feishu_bot.py`

---

## 13. 飞书机器人 API 客户端调用

### 问题描述
发送消息时报错：
```
Error sending message: 'Client' object has no attribute 'im'
Error sending message: 'CreateMessageRequestBuilder' object has no attribute 'receive_id'
```

### 根本原因
1. `lark.ws.Client` 是 WebSocket 客户端，用于**接收事件**
2. 它没有 `im` 属性用于**发送消息**
3. 需要使用 `lark.Client`（API 客户端）来发送消息
4. 飞书 API 需要分两步构建请求

### 解决方案

```python
class FeishuBotProcess:
    def __init__(self, ...):
        self.api_client = None  # API 客户端
        self.qwen_client = None  # Qwen 客户端
    
    def run(self):
        # 1. 创建 API 客户端 - 用于发送消息
        self.api_client = lark.Client.builder() \
            .app_id(self.app_id) \
            .app_secret(self.app_secret) \
            .log_level(self.log_level) \
            .build()
        
        # 2. 创建 WebSocket 客户端 - 用于接收事件
        self.client = lark.ws.Client(
            self.app_id,
            self.app_secret,
            event_handler=event_handler,
            log_level=self.log_level
        )
    
    def _send_message(self, conversation_id: str, text: str):
        # 1. 创建请求体（消息内容）
        request_body = lark.im.v1.CreateMessageRequestBody.builder() \
            .receive_id(conversation_id) \
            .content(content) \
            .msg_type("text") \
            .build()
        
        # 2. 创建请求（包含请求体）
        request = lark.im.v1.CreateMessageRequest.builder() \
            .request_body(request_body) \
            .receive_id_type("chat_id") \
            .build()
        
        # 3. 发送请求
        response = self.api_client.im.v1.message.create(request)
```

### API 调用流程

```
1. 创建 API 客户端
   └─> lark.Client.builder().build()

2. 创建请求体
   └─> CreateMessageRequestBody.builder()
       └─> .receive_id()
       └─> .content()
       └─> .msg_type()

3. 创建请求
   └─> CreateMessageRequest.builder()
       └─> .request_body()
       └─> .receive_id_type()

4. 发送
   └─> api_client.im.v1.message.create(request)
```

### 参数说明

| 参数 | 说明 | 示例 |
|------|------|------|
| `receive_id` | 接收者 ID | `oc_xxx` (chat_id) |
| `content` | 消息内容（JSON） | `{"text":"hello"}` |
| `msg_type` | 消息类型 | `text`, `post`, `interactive` |
| `receive_id_type` | receive_id 类型 | `open_id`, `user_id`, `chat_id` |

### 相关文件
- `feishu_bot.py`

---

## 14. 飞书机器人 Qwen 集成

### 问题描述
飞书机器人回复的是问题本身：
```
用户：帮我整理一份关于植物的冷知识
机器人：Received: 帮我整理一份关于植物的冷知识
```

### 根本原因
飞书机器人在**独立进程**中运行，没有 Qwen 客户端实例。代码中使用了占位符：
```python
response_text = f"Received: {text}"  # ❌ 只是回显
```

### 解决方案
在独立进程中创建 `SyncQwenClient`：

```python
class FeishuBotProcess:
    def __init__(self, ...):
        self.qwen_client = None  # Qwen 客户端
    
    def setup_qwen_client(self):
        """Setup Qwen client for getting responses"""
        from dingtalk_bot import SyncQwenClient
        self.qwen_client = SyncQwenClient(
            mode=self.qwen_mode,
            allowed_mcp_servers=self.allowed_mcp_servers
        )
    
    def run(self):
        self.setup_logging()
        self.setup_qwen_client()  # 初始化 Qwen 客户端
        # ...
    
    def _process_message(self, conversation_id, sender_id, text):
        # 获取对话历史
        messages = self._get_messages(session_id)
        messages.append({"role": "user", "content": text})
        
        # 调用 Qwen
        if self.qwen_client:
            response_text = self.qwen_client.chat(messages)  # ✅ 实际调用
        
        # 发送回复
        self._send_message(conversation_id, response_text)
```

### 架构说明

```
FeishuBotProcess (独立进程)
├── api_client (lark.Client)
│   └── 发送消息到飞书 (HTTP API)
├── client (lark.ws.Client)
│   └── 接收飞书事件 (WebSocket)
└── qwen_client (SyncQwenClient)
    └── 调用 Qwen 获取回复 (subprocess)
```

### 相关文件
- `feishu_bot.py`
- `dingtalk_bot.py` (SyncQwenClient)

---

## 15. 统一日志系统实现

### 需求背景
之前各平台（Web、钉钉、飞书）的日志分散在不同文件和位置，不利于：
- 统一追踪用户行为
- 集中分析错误
- 日志管理和归档

### 解决方案
创建统一的日志模块 `logger.py`，实现：
1. 所有来源的日志集中记录
2. 日志轮转和自动备份
3. 错误日志分离
4. 支持多种格式（文本、JSON）

### 实现架构

```
logger.py (ChatLogger 类)
├── msg_logger (消息日志)
│   ├── messages.log (人类可读格式)
│   └── messages.jsonl (JSON 格式)
├── error_logger (错误日志)
│   └── errors.log
└── general_logger (一般日志)
    └── app.log
```

### 核心代码

```python
# logger.py
from logging.handlers import RotatingFileHandler

class ChatLogger:
    def __init__(self, log_dir: str = "logs", 
                 max_bytes: int = 10*1024*1024,  # 10MB
                 backup_count: int = 30):  # 30 个备份
        
        # 消息日志
        self.msg_logger = logging.getLogger('qwen_chat.messages')
        msg_handler = RotatingFileHandler(
            os.path.join(log_dir, 'messages.log'),
            maxBytes=max_bytes,
            backupCount=backup_count
        )
        
        # JSON 日志
        json_handler = RotatingFileHandler(
            os.path.join(log_dir, 'messages.jsonl'),
            maxBytes=max_bytes,
            backupCount=backup_count
        )
        
        # 错误日志
        self.error_logger = logging.getLogger('qwen_chat.errors')
        error_handler = RotatingFileHandler(
            os.path.join(log_dir, 'errors.log'),
            maxBytes=max_bytes,
            backupCount=backup_count
        )
    
    def log_message(self, source: str, sender_id: str, 
                    question: str, response: str = None, 
                    error: str = None, **extra_data):
        """记录消息"""
        log_data = {
            "timestamp": datetime.now().isoformat(),
            "source": source,  # "web", "dingtalk", "feishu"
            "sender_id": sender_id,
            "question": question,
            "response": response,
            "error": error,
            **extra_data
        }
        
        # 人类可读格式
        msg = f"SOURCE={source.upper()} | SENDER={sender_id} | ..."
        self.msg_logger.info(msg)
        
        # JSON 格式
        self.msg_logger.info(json.dumps(log_data, ensure_ascii=False))
```

### 使用方式

```python
# 在各平台中使用
from logger import ChatLogger

chat_logger = ChatLogger(log_dir="logs")

# 记录成功消息
chat_logger.log_message(
    source="feishu",
    sender_id="bcfe5be4",
    question="帮我整理一份关于植物的冷知识",
    response="以下是关于植物的 10 个冷知识...",
    session_id="xxx",
    elapsed_seconds=12.5
)

# 记录错误
chat_logger.log_message(
    source="web",
    sender_id="user_123",
    question="查询数据",
    error="Database connection timeout"
)
```

### 日志格式

#### 1. messages.log（人类可读）
```
[2026-03-17 14:30:15] SOURCE=FEISHU | SENDER=bcfe5be4 | QUESTION: 帮我整理一份关于植物的冷知识... | RESPONSE: 以下是关于植物的 10 个冷知识...
[2026-03-17 14:31:20] SOURCE=DINGTALK | SENDER=ou_xxx | QUESTION: 查询 secondary-tidb 集群状态 | RESPONSE: 集群状态正常...
[2026-03-17 14:32:05] SOURCE=WEB | SENDER=user_123 | QUESTION: 你好 | RESPONSE: 你好！有什么可以帮你的吗？
```

#### 2. messages.jsonl（JSON 格式）
```json
{"timestamp":"2026-03-17T14:30:15.123456","source":"feishu","sender_id":"bcfe5be4","question":"帮我整理一份关于植物的冷知识...","response":"以下是关于植物的 10 个冷知识...","session_id":"xxx","elapsed_seconds":12.5}
```

#### 3. errors.log
```
[2026-03-17 14:30:15] [ERROR] [feishu_bot.py:123] Message processing error from feishu: {
  "timestamp": "...",
  "source": "feishu",
  "error": "Qwen API timeout"
}
```

### 日志轮转机制

| 参数 | 值 | 说明 |
|------|-----|------|
| `max_bytes` | 10MB | 单个文件最大大小 |
| `backup_count` | 30 | 保留的备份文件数量 |
| 总容量 | ~310MB | 最多占用磁盘空间 |

当 `messages.log` 达到 10MB 时：
1. 重命名为 `messages.log.1`
2. 创建新的 `messages.log`
3. 如果超过 30 个备份，删除最旧的文件

### 日志文件结构

```
logs/
├── messages.log        # 当前消息日志
├── messages.log.1      # 备份 1
├── messages.log.2      # 备份 2
├── ...
├── messages.log.30     # 备份 30
├── messages.jsonl      # JSON 格式消息日志
├── errors.log          # 错误日志
├── errors.log.1        # 错误日志备份
└── app.log             # 应用一般日志
```

### 优势

| 特性 | 之前 | 现在 |
|------|------|------|
| 日志位置 | 分散在各平台 | 统一在 `logs/` 目录 |
| 来源标识 | 无 | `SOURCE=XXX` 标识 |
| 日志轮转 | 无 | 自动轮转（10MB） |
| 备份数量 | 无限制 | 30 个备份 |
| 错误分离 | 混合记录 | 单独 `errors.log` |
| JSON 格式 | 部分支持 | 完整支持 |

### 相关文件
- `logger.py` (新增)
- `feishu_bot.py` (更新使用统一日志)
- `main.py` (配置日志目录)

### 查看日志命令

```bash
# 查看所有消息
tail -f logs/messages.log

# 查看特定来源
grep "SOURCE=FEISHU" logs/messages.log
grep "SOURCE=DINGTALK" logs/messages.log
grep "SOURCE=WEB" logs/messages.log

# 查看错误
tail -f logs/errors.log

# 查看 JSON 日志
cat logs/messages.jsonl | python -m json.tool

# 统计各来源消息数量
grep -c "SOURCE=FEISHU" logs/messages.log
grep -c "SOURCE=DINGTALK" logs/messages.log
grep -c "SOURCE=WEB" logs/messages.log

# 查看日志文件大小
du -sh logs/*
```

### 相关文件
- `logger.py`
- `feishu_bot.py`
- `main.py`

---

## 知识点总结

### 1. 异步编程
- **事件循环冲突**：不同线程的事件循环不能共享 Future/Task
- **解决方案**：使用 `run_in_executor()` 在单独线程运行同步代码

### 2. subprocess 使用
- **Popen vs run**：`run` 更简单稳定，适合一次性命令
- **stdin 处理**：使用 `text=True` 自动处理编码，直接传字符串

### 3. dingtalk_stream SDK
- **process 方法必须是 async**：SDK 内部会 await 它
- **回调处理**：使用 `register_callback_handler` 注册

### 4. 前端 Markdown 渲染
- **markdown-it**：将 Markdown 渲染为 HTML
- **数据存储**：使用 `data-*` 属性存储原始内容
- **复制功能**：从 data 属性获取原始 Markdown

### 5. Redis Session 管理
- **TTL 设置**：根据业务需求设置合理的过期时间
- **自动续期**：每次访问时重置 TTL

---

## 版本历史

| 日期 | 版本 | 主要变更 |
|------|------|---------|
| 2026-03-16 | v1.0 | 初始版本：Web 聊天界面 |
| 2026-03-16 | v1.1 | 添加 Markdown 渲染和复制功能 |
| 2026-03-16 | v1.2 | 添加钉钉机器人（WebSocket Stream） |
| 2026-03-16 | v1.3 | 添加飞书机器人（HTTP Callback） |
| 2026-03-17 | v1.4 | 修复所有已知问题 |
| 2026-03-17 | v1.5 | 新增功能：用户消息保存、消息布局优化 |
| 2026-03-17 | v1.6 | 飞书机器人升级为 WebSocket 模式 |
| 2026-03-17 | v1.7 | 修复飞书消息重复、API 调用、Qwen 集成问题 |

### v1.5 详细变更
- ✅ 修复 DingTalk 用户消息不显示问题
- ✅ 优化消息布局：用户居左，AI 居右
- ✅ 添加飞书 WebSocket 模式说明文档
- ✅ 完善 Hotfix 文档

### v1.6 详细变更
- ✅ 飞书机器人使用官方 `lark_oapi` SDK
- ✅ 支持 WebSocket 长连接模式
- ✅ 同时支持 P2ImMessageReceiveV1 和 CustomizedEvent 两种事件格式
- ✅ 无需开放入站端口，出站连接即可

### v1.7 详细变更
- ✅ 修复飞书消息重复处理问题（添加消息去重机制）
- ✅ 修复飞书 API 客户端调用错误（使用正确的 API 调用方式）
- ✅ 修复飞书 Qwen 集成问题（在独立进程中创建 SyncQwenClient）
- ✅ 完善 Hotfix 文档，新增 3 个飞书相关问题章节

### v1.8 详细变更
- ✅ 实现统一日志系统（Web、钉钉、飞书共用）
- ✅ 日志支持按固定大小轮转（10MB）
- ✅ 自动备份 30 个旧日志文件
- ✅ 错误日志单独记录
- ✅ 支持 JSON 格式日志输出
- ✅ 新增 logger.py 统一日志模块

---

## 参考资源

- [DingTalk Stream SDK](https://github.com/open-dingtalk/dingtalk-stream-sdk-python)
- [Feishu Open Platform](https://open.feishu.cn/document)
- [markdown-it](https://github.com/markdown-it/markdown-it)
- [Redis TTL](https://redis.io/commands/expire/)
