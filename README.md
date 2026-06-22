<div align="center">

# ZMT-Agent

**AI驱动的自媒体创作全流程智能助手**

[![Python](https://img.shields.io/badge/Python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.109+-green.svg)](https://fastapi.tiangolo.com/)
[![LangGraph](https://img.shields.io/badge/LangGraph-0.0.20+-orange.svg)](https://github.com/langchain-ai/langgraph)
[![License](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**热点追踪 | 爆款拆解 | 内容生成 | 数据分析 | 质量检测 | 半自动发布**

</div>

---

## 为什么选择 ZMT-Agent？

自媒体创作最痛苦的环节是什么？

- 刷了一整天热搜，不知道追哪个热点
- 看了爆款视频，不知道为什么能火
- 写了半天文案，发出去没人看
- 数据很差，不知道怎么改进
- 想多平台分发，每个平台规则都不一样

**ZMT-Agent 用 AI 帮你解决这些问题。**

---

## 核心功能

### 1. 热点追踪

一键拉取 **微博、知乎、百度、抖音、B站** 五大平台实时热搜，AI 自动分析热点趋势，给出追热点建议。

```
输入：你的账号定位（如"科技数码"）
输出：3-5个最值得跟进的热点 + 为什么值得追 + 适合什么内容形式
```

### 2. 爆款拆解

粘贴任意视频/图文链接，AI 自动抓取元数据并深度分析爆款原因。

```
分析维度：
- 选题与话题性：为什么这个话题会火？
- 标题/封面钩子：用了什么技巧吸引点击？
- 内容结构与节奏：有没有起伏设计？
- 情绪与共鸣设计：激发了哪种情绪？
- 互动引导设计：评论区为什么这么活跃？
- 发布时机与平台算法：如何借势推流？

输出：爆款原因分析 + 可借鉴的原创脚本
```

### 3. 内容生成

基于热点背景 + 历史爆款案例（RAG检索），自动生成多平台适配的内容。

```
支持平台：微博、知乎、抖音、小红书、B站
输出内容：标题 + 正文 + 话题标签 + 配图描述
特色功能：内置质量自检，不合格自动重试（最多3次）
```

### 4. 数据分析

上传数据截图，GPT-4o Vision 自动识别所有指标，对比行业基准给出诊断。

```
识别指标：播放量、完播率、点击率、点赞率、评论率、收藏率、分享率、涨粉率...
输出：
- 各指标评级（优秀/良好/一般/较差）
- 综合流量健康评分（0-100）
- 分优先级的改进建议（本周/本月/本季度）
- 赛道专属优化技巧
```

### 5. 质量检测

对文案和封面图进行五维度质量评估，支持一键改稿。

```
评估维度：吸引力、信息密度、情绪价值、结构清晰度、平台适配性
输出：优点、不足、改进建议、综合评分
```

### 6. 半自动发布

预检内容是否符合平台规范，自动适配平台风格，人工确认后发布。

```
预检项目：字数限制、标签数量、违禁词扫描
支持平台：抖音、B站、小红书、微博、知乎
```

---

## 技术架构

```
┌─────────────────────────────────────────────────────────────┐
│                      FastAPI Web 服务                        │
├─────────────────────────────────────────────────────────────┤
│  热点追踪  │  内容生成  │  爆款拆解  │  数据分析  │  质量检测  │  发布适配  │
│   Agent   │   Agent   │   Agent   │   Agent   │   Agent   │   Agent   │
├─────────────────────────────────────────────────────────────┤
│                    LangGraph 工作流编排                       │
├─────────────────────────────────────────────────────────────┤
│  LangChain  │  FAISS + Sentence-Transformers (RAG)  │  yt-dlp  │
├─────────────────────────────────────────────────────────────┤
│              OpenAI 兼容 API（通义/智谱/月之暗面/豆包...）       │
└─────────────────────────────────────────────────────────────┘
```

---

## 快速开始

### 1. 克隆项目

```bash
git clone https://github.com/your-username/ZMT-Agent.git
cd ZMT-Agent
```

### 2. 创建虚拟环境

```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
# Linux/Mac
source .venv/bin/activate
```

### 3. 安装依赖

```bash
pip install -r requirements.txt
```

### 4. 配置环境变量

```bash
cp .env.example .env
```

编辑 `.env` 文件，填入你的 API Key：

```env
# 支持任意 OpenAI 兼容的 API
OPENAI_API_KEY=sk-xxxxxxxx
OPENAI_API_BASE=https://dashscope.aliyuncs.com/compatible-mode/v1
OPENAI_MODEL_TEXT=qwen-plus
OPENAI_MODEL_VISION=qwen-vl-plus
```

> 国内用户推荐使用通义千问、智谱、月之暗面等 API，无需翻墙。

### 5. 启动服务

```bash
python run.py
```

访问 http://localhost:8000 即可使用 Web 界面。

---

## API 文档

启动服务后访问：
- Swagger UI: http://localhost:8000/docs
- ReDoc: http://localhost:8000/redoc

### 主要接口

| 接口 | 方法 | 说明 |
|------|------|------|
| `/api/hotspot` | POST | 热点追踪 |
| `/api/content/generate` | POST | 内容生成 |
| `/api/video/analyze` | POST | 爆款拆解 |
| `/api/analysis` | POST | 数据分析 |
| `/api/quality/check` | POST | 质量检测 |
| `/api/publish` | POST | 发布预检 |

---

## 项目结构

```
ZMT-Agent/
├── app/
│   ├── agents/           # LangGraph Agent 模块
│   │   ├── hotspot/      # 热点追踪
│   │   ├── content_gen/  # 内容生成
│   │   ├── video_analysis/ # 爆款拆解
│   │   ├── data_analysis/  # 数据分析
│   │   ├── quality_check/  # 质量检测
│   │   └── publisher/    # 半自动发布
│   ├── api/routes/       # API 路由
│   ├── core/             # 核心配置
│   ├── db/               # 数据库模型
│   ├── services/         # 业务服务
│   └── static/           # Web 前端
├── requirements.txt
├── run.py
└── .env.example
```

---

## 特色亮点

### LangGraph 工作流编排

每个 Agent 都使用 LangGraph 构建有向图工作流，节点间清晰流转，支持条件分支和反思闭环。

```python
# 内容生成 Agent 工作流
fetch_hot_context → rag_recall → generate_copy → validate_copy
                                                    ↓
                                          (不合格则重试，最多3次)
                                                    ↓
                                        generate_image_prompts → END
```

### RAG 爆款案例库

使用 FAISS + Sentence-Transformers 构建语义检索引擎，召回历史爆款案例作为创作参考。

### 多 LLM 支持

支持任意 OpenAI 兼容 API，包括：
- OpenAI 官方
- 通义千问（阿里云）
- 智谱 ChatGLM
- 月之暗面 Kimi
- 豆包（字节）
- 百川、讯飞星火...

### 规则兜底机制

未配置 API Key 时，所有 Agent 都有规则兜底，保证基本功能可用。

---

## 常见问题

**Q: 不配置 API Key 能用吗？**

A: 可以。所有 Agent 都有规则兜底，但效果会打折扣。建议配置 LLM API 获得最佳体验。

**Q: 支持哪些平台的内容生成？**

A: 目前支持微博、知乎、抖音、小红书、B站，每个平台有专属风格适配。

**Q: 视频链接支持哪些平台？**

A: 基于 yt-dlp，支持 B站、抖音、YouTube 等数十个平台。

**Q: 数据分析支持哪些平台？**

A: 支持抖音、B站、小红书、视频号、微博等主流平台的数据截图识别。

---

## 贡献指南

欢迎提交 Issue 和 Pull Request！

1. Fork 本仓库
2. 创建特性分支 (`git checkout -b feature/AmazingFeature`)
3. 提交更改 (`git commit -m 'Add some AmazingFeature'`)
4. 推送到分支 (`git push origin feature/AmazingFeature`)
5. 创建 Pull Request

---

## License

[MIT License](LICENSE)

---

## Star History

如果这个项目对你有帮助，请给一个 Star ⭐

<div align="center">

**让 AI 成为你的自媒体创作助手**

</div>
