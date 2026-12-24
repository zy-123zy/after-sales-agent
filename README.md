# After-sales Agent · 电商智能售后系统

After-sales Agent 为电商用户提供订单查询、物流跟踪、退换货咨询和售后工单服务。用户可以在同一段对话里查询订单、核对退货政策，再选择要处理的商品订单，确认工单内容。运营人员可以通过管理页面维护知识库、审核待补充的问答，并查看检索效果和模型调用成本。

## 技术栈

### 后端与 Agent

- **接口服务**　Python 3.12+、FastAPI、Uvicorn
- **对话编排**　LangGraph 管理会话状态、意图路由和中断恢复，LangChain 对接模型与工具
- **业务工具**　通过 MCP 接入物流和售后服务，统一执行本地工具与远程工具
- **数据存储**　MySQL 8、SQLAlchemy、asyncmy，保存订单、会话和知识片段
- **知识检索**　Milvus、关键词检索、RRF 排名融合和重排模型
- **运行观测**　Langfuse 记录调用链和模型用量，可按需启用
- **离线分类**　PyTorch、Transformers、ONNX Runtime，用于客服问题的主题分类

### 前端与部署

- **页面开发**　HTML、CSS、JavaScript，静态页面由 FastAPI 提供
- **实时交互**　SSE 推送回复、工具调用状态、引用来源和操作选项
- **开发环境**　uv 管理 Python 依赖，Make 组织启动、建库和测试命令
- **容器服务**　Docker Compose 管理 MySQL、Milvus、etcd 和 MinIO

## 项目结构

```text
after-sales-agent/
├── app/
│   ├── main.py                   # 应用入口与页面路由
│   ├── api/                      # 对话、工单操作、知识库与评估接口
│   ├── graph/                    # 对话状态、执行节点与路由
│   ├── core/                     # 模型调用、意图识别、检索与重排
│   ├── tools/                    # 工具注册、调用引擎与 MCP 客户端
│   ├── skills/                   # 技能手册加载器
│   ├── kb/                       # 文档切分、去重与索引写入
│   ├── db/                       # 数据模型与数据库访问
│   ├── schemas/                  # 接口请求与响应结构
│   └── static/                   # 聊天页与运营管理页面
├── mcp_servers/
│   ├── logistics_server.py       # 物流服务
│   └── aftersales_server.py      # 售后服务
├── skills/                       # 按需读取的技能手册
├── data/kb/                      # 退货政策、商品资料与售后手册
├── scripts/                      # 知识库构建、检索评估与模型训练
├── sql/                          # 数据库初始化脚本和示例数据
├── tests/                        # 自动化测试与评估样例
├── docker-compose.yml            # 本地依赖服务
├── docker-compose.langfuse.yml   # 可选的观测服务
└── Makefile                      # 开发与测试命令
```

## 核心功能

### 订单与售后

- **订单查询**　根据订单号查询订单信息，支持从候选订单中选择处理对象。
- **物流跟踪**　根据订单关联的物流信息调用物流服务，展示查询结果。
- **退款与工单**　支持查询退款进度。创建售后工单前，用户可以预览并确认提交内容。

### 多轮对话

- **上下文管理**　结合历史消息和会话摘要，识别“上一单”“它什么时候到”等追问中的指代。
- **操作确认**　需要选订单或确认工单时暂停流程，收到用户选择后从原会话继续。
- **停止生成**　服务端检测到断开后取消本轮任务，补齐未完成的工具调用记录，避免影响下一轮对话。

### 知识库与检索

- **文档入库**　按章节切分售后手册和政策文档，将正文与来源写入 MySQL，向量写入 Milvus。
- **混合检索**　合并关键词与向量查询的候选结果，重排后向回答提供参考条款。
- **知识审核**　从历史会话中提取候选问答，去重后交由运营人员复核。

### 评估与运营

- **检索评估**　按问题类型统计 Recall@5 和 MRR，定位未命中或排名靠后的政策条款。
- **主题分析**　查看客服问题的主题分布，按主题回查具体问题。
- **成本分析**　按用户意图汇总模型用量，查看不同业务场景的调用成本。

## 系统架构

```text
                 用户聊天页 / 运营管理页
                           │
                      HTTP / SSE
                           │
                    FastAPI 接口层
                           │
              LangGraph 对话状态与路由
                           │
        ┌──────────────────┼──────────────────┐
        ▼                  ▼                  ▼
    订单与售后           政策问答            多轮对话
        │                  │                  │
   本地工具 / MCP      混合检索与重排       上下文与摘要
        │                  │                  │
   物流、售后服务       MySQL / Milvus      聊天模型
```

以“订单 1001 的物流到哪了”为例，系统先通过 `query_order` 获取订单信息，再调用 `query_logistics` 查询物流。聊天页会显示这两次工具调用，随后逐步展示回答。

## 快速开始

### 1. 准备环境

需要 Git、uv、Docker Compose、Bash 和 Make。项目要求 Python 3.12 或更高版本，可由 uv 安装。Windows 用户可在 WSL 中执行以下命令。

```bash
git clone https://github.com/zy-123zy/after-sales-agent.git
cd after-sales-agent
uv sync
cp .env.example .env
```

### 2. 配置模型服务

编辑 `.env`，按所用服务填写以下配置。完整配置见 [.env.example](.env.example)。

| 配置项 | 用途 |
| --- | --- |
| `CHAT_BASE_URL`、`CHAT_MODEL` | 聊天服务地址与模型名称 |
| `CHAT_API_KEY` | 对话生成与工具调用 |
| `EMBED_API_KEY` | 文档和查询向量化 |
| `RERANK_API_KEY` | 对候选知识片段重排 |

### 3. 初始化数据与知识库

```bash
docker compose up -d
docker compose ps
```

等待 MySQL 和 Milvus 就绪，首次运行时导入示例数据并构建索引。

```bash
make seed
make kb-build
make kb-vectorize
```

### 4. 启动服务

```bash
make dev
```

该命令启动物流服务（8101）、售后服务（8102）和 Web 应用（8000）。打开[聊天页](http://localhost:8000/)，输入“订单 1001 的物流到哪了”，检查回答上方是否出现订单和物流两次工具调用。详细部署步骤见 [DEPLOY.md](DEPLOY.md)。

## 页面与 API 文档

| 入口 | 用途 |
| --- | --- |
| [用户对话](http://localhost:8000/) | 查询订单、咨询政策、处理售后 |
| [管理后台](http://localhost:8000/admin) | 访问运营管理功能 |
| [知识库](http://localhost:8000/kb) | 录入文档和管理索引 |
| [知识审核](http://localhost:8000/review) | 复核候选问答 |
| [检索评估](http://localhost:8000/rag-eval) | 查看检索评估结果 |
| [运行观测](http://localhost:8000/observability) | 查看调用和成本数据 |
| [主题分布](http://localhost:8000/topics) | 分析客服问题类型 |
| [Swagger UI](http://localhost:8000/docs) | 查看和调试 API |

## 关键设计

1. **慢查询期间保持连接**　图执行任务将事件写入队列，SSE 接口在队列空闲时发送心跳。等待超时只影响本次读取，后台查询可以继续执行。[流式响应实现](app/api/sse.py)
2. **按需加载技能手册**　系统提示中只列出技能名称和用途。模型选中技能后再读取正文，单份手册最多加载 8,000 个字符。[技能加载器](app/skills/loader.py)
3. **按目标条款评估检索结果**　用户问“怎么申请退款”时，评估脚本检查结果是否包含申请步骤。只找到退货条件时，这条样例仍记为漏召回。[评估样例](tests/data/eval_mine.jsonl)

## 开发与测试

日常开发使用 `dev` 分支，主线版本合入 `main`。在仓库根目录运行以下命令。

```bash
# 运行自动化测试
make test

# 评估政策检索，需要已建好的索引和可用的嵌入、重排服务
uv run python scripts/run_eval_mine.py
```

新增政策检索用例时，在样例中记录用户原话和预期命中的章节。调整检索策略后，可通过[评估脚本](scripts/run_eval_mine.py)对照各类问题的召回率和排名变化。
