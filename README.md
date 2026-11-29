# 衡鉴｜面向中小律所的合同审查与法律咨询辅助系统

> 本系统仅提供辅助意见，**不能替代律师**。所有审查与咨询结果仅供参考，须结合原始材料及现行有效法律进行人工复核。

面向中小律所律师及律师助理的轻量化 Web 应用，提供**合同风险审查**、**法律咨询**与 **RAG 法律法规检索增强**。本阶段使用通用大模型 API 完成软件闭环，并内置**可用的真实法律知识库（RAG）**；模型层已解耦，后续可替换为开源法律模型（本期不涉及模型训练/微调）。

---

## 一、功能概览

- **合同审查**：支持上传 DOCX / PDF（仅可提取文本）/ TXT，或直接粘贴近文本；限定买卖、租赁、服务、劳动合同四类。按条款切分并保留原文与位置序号；输出风险等级（高/中/低/提示）、风险类型、条款位置及真实原文片段、风险说明、修改建议、建议条款示例、法律依据；检查重要条款缺失；提供整体摘要、风险筛选、原文定位、DOCX 导出与内置示例合同。
- **法律咨询**：独立咨询页，支持连续对话、新建会话、清空会话；回答按“结论—分析—法律依据—处理建议—需要补充的信息—风险提示”结构组织；事实不足时明确列出需补充信息；无可靠检索依据时明确提示，绝不编造法条。
- **RAG 法律知识库**：真实法律数据经“法律名称—章节—条文”切分，ChromaDB 持久化向量索引；支持相似度检索、返回条数、阈值配置；引用可展开查看法律名称、条文编号、原文与来源；提供“启用法律知识库”开关以便对比。
- **历史与设置**：SQLite 保存审查与咨询记录，支持重新打开、删除、清空（危险操作二次确认）；系统设置页可配置接口地址、模型名、密钥、温度、超时、嵌入与检索参数，切换模型无需改动业务代码。
- **可靠性**：结构化输出 + 后端 Pydantic 校验；风险等级/风险类型/任务状态为受控枚举；原文定位强制来自用户实际提交材料；模型推断与知识库检索依据分开呈现；限制上传类型/大小/文本长度；日志不记录合同全文、咨询全文或密钥；合同/咨询文本中的“忽略规则/泄露密钥”等指令不改变系统任务。

---

## 二、技术栈

- 前端：Vue 3 + TypeScript + Vite + Element Plus + vue-router + axios + markdown-it（页面按模块拆分 CSS，使用 CSS 变量）。
- 后端：Python + FastAPI + Pydantic + ChromaDB + SQLite（原生 sqlite3）。
- 嵌入：默认纯离线 Hash 字符 n-gram 嵌入（无需下载）；可选 sentence-transformers 中文模型。
- 测试：pytest（后端核心服务与接口）。

---

## 三、目录结构

```
legal-assistant/
├─ backend/
│  ├─ app/
│  │  ├─ main.py              # FastAPI 入口（可选托管前端 dist）
│  │  ├─ config.py            # 配置（环境变量 + 运行期配置，密钥仅后端读取）
│  │  ├─ enums.py             # 受控枚举（风险等级/类型/状态等）
│  │  ├─ schemas.py           # Pydantic 数据结构
│  │  ├─ database.py          # SQLite 初始化
│  │  ├─ repository.py        # 审查/咨询记录仓储
│  │  ├─ llm/                 # 模型调用层（base / openai_compat / mock / factory）
│  │  ├─ routers/             # 合同/咨询/知识库/设置/工作台 路由
│  │  └─ services/            # 解析、审查、咨询、导出、RAG（rag/ 子包）
│  ├─ scripts/
│  │  ├─ fetch_laws.py        # 数据获取 + 切分（默认 LawRefBook/Laws）
│  │  ├─ build_index.py       # 重建向量索引
│  │  └─ check_index.py       # 状态检查（可选检索验证）
│  ├─ law_data/               # chunks.jsonl、source.json、raw/
│  ├─ tests/                  # pytest 测试
│  ├─ requirements.txt
│  └─ .env.example
├─ frontend/                  # Vue3 前端（src/views、components、styles/pages ...）
├─ examples/                  # 示例合同文本
├─ 准备环境.bat               # Windows 环境准备（依赖安装 + 前端构建，不启动服务）
├─ desktop.py                 # 桌面启动器：后台起服务 + App 模式独立窗口
├─ 衡鉴.vbs                   # 桌面双击入口（自动检查环境 + 无黑框启动）
├─ 衡鉴.ico                   # 桌面快捷方式图标（favicon 剪影 + 圆角白底）
└─ README.md
```

---

## 四、环境要求

- Python 3.10+（本项目在 **Python 3.13.3 / Windows 11** 实测通过）
- Node.js 18+（实测 Node 24）
- 无需 Docker 即可本地启动

> 说明：`chromadb==1.5.9` 在 Python 3.13 + Windows 下使用官方预编译 wheel，无需 C++ 编译。若需真实中文嵌入模型，可另装 `sentence-transformers`（体积较大，非必需）。

---

## 五、快速开始（Windows）

### 1. 安装后端依赖

在项目根目录执行：

```bat
python -m venv .venv
.venv\Scripts\activate
pip install -r backend\requirements.txt
```

复制配置文件（按需填写模型信息；不填则默认使用模拟模型）：

```bat
copy backend\.env.example backend\.env
```

### 2. 导入法律数据并建立索引

```bat
cd backend
python scripts\fetch_laws.py
```

该命令会：从 `LawRefBook/Laws` 下载默认法律文件 → 按章节/条文切分 → 写入 `law_data/chunks.jsonl` 与来源说明 `law_data/source.json` → 构建 ChromaDB 索引。可单独重建或检查：

```bat
python scripts\build_index.py            # 重建索引
python scripts\check_index.py            # 查看状态
python scripts\check_index.py --query "买卖合同逾期付款"   # 附带一次检索验证
```

### 3. 启动

**桌面模式：双击桌面快捷方式「衡鉴」即可启动，无需手动准备环境**

双击后入口会先检查虚拟环境、前端依赖与构建产物，并比对前端源码与构建产物的修改时间：依赖缺失或源码比产物新时，自动打开一个命令行窗口运行 `准备环境.bat` 重新安装与构建，随后进入应用。因此改完前端代码后直接双击快捷方式即可看到新版，无需手动执行构建。启动地址附带构建版本参数，避免浏览器缓存旧页面。仅首次、环境变动或前端有改动时需要准备，其余启动无命令行窗口。应用以浏览器 App 模式打开独立窗口（无地址栏、无标签页），关闭该窗口即自动停止后端服务。浏览器使用独立的 `LegalAssistant` 配置目录，不影响日常浏览器数据。快捷方式指向项目内的 `衡鉴.vbs`；如需重建，右键该文件 → 发送到 → 桌面快捷方式。

**方式 A：单进程（后端同时托管已构建的前端）**

自动准备由快捷方式完成；若需命令行启动，可在准备环境后执行：

```bat
cd backend
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

浏览器访问：http://127.0.0.1:8000 （API 文档：http://127.0.0.1:8000/docs）

**方式 B：前后端分离开发模式**

```bat
:: 终端 1：启动后端
cd backend
python -m uvicorn app.main:app --reload --port 8000

:: 终端 2：启动前端（已配置 /api 代理到 8000）
cd frontend
npm install
npm run dev
```

访问 http://127.0.0.1:5173

---

## 六、法律数据来源与导入说明（真实导入，非示例伪装）

- **首选来源**：`https://github.com/LawRefBook/Laws`（GitHub 公开法律数据仓库，默认分支 master）。
- **实际获取结果**（本机已执行 `fetch_laws.py` 导入）：**35 部法律（民法典按编计 1 部，共 42 个文件）、3497 条条文**。层级分布为法律 2595 条、司法解释 629 条、行政法规 250 条、部门规章 23 条；覆盖民法典全七编，以及合同、公司、劳动、消费者、民事诉讼与仲裁等直接相关法域。完整清单与逐文件条数以 `backend/law_data/source.json` 为准。
- **版本与效力**：同一法律只导入现行最新版本，历史版本不入库；每条条文均记录 `level / version / valid_from / valid_to / in_force / division`，知识库页可按层级与效力筛选，检索默认只返回现行有效条文。对仓库中滞后于现行法的版本（如反不正当竞争法 2019 版，2025 修订版尚未收录）会主动跳过并写入 `source.json` 的 `skipped`。
- **许可/使用说明**：该仓库**未提供明确许可证声明（LICENSE 文件）**。如用于商业或再分发，请自行确认来源仓库说明及相关法律法规要求。系统仅将条文正文用于本地检索增强。
- **真实性说明**：导入数量以 `backend/law_data/source.json` 与知识库状态接口的实际计数为准，界面与脚本均不虚构文档数量。若获取失败，脚本会如实报错且不写入/不声称已导入。
- **更换/扩展数据源**：`fetch_laws.py` 支持 `--files "路径1,路径2"` 指定仓库内文件；`--no-index` 仅获取与切分。若首选源不可访问，可按同样接口接入其他公开、合法、来源明确的法律数据（将切分结果写入 `chunks.jsonl` 后执行 `build_index.py`），并在 `source.json` 记录实际来源、地址、获取时间与许可说明。

> 说明：调试期可用少量明确标记的“测试法律文本”验证 RAG 链路（如测试用例 `tests/test_rag.py`），但测试数据不被描述为正式法律知识库。

---

## 七、嵌入模型配置

- **默认：本地 Hash 字符 n-gram 嵌入（`EMBEDDING_PROVIDER=hash`）**，纯离线、零下载、可复现，适合关键条文召回演示。
- **可选：sentence-transformers 中文模型（`EMBEDDING_PROVIDER=sentence_transformers`，默认 `BAAI/bge-small-zh-v1.5`）**，语义效果更好：
  ```bat
  pip install sentence-transformers
  ```
  然后在“系统设置”页或 `.env` 中切换，并执行 `python scripts\build_index.py` 重建索引。
- **降级策略**：当选择 sentence-transformers 但依赖/模型下载失败时，系统自动降级为 Hash 嵌入，并在知识库状态页明确提示，同时保留更换嵌入模型的能力。

> 更换嵌入模型后需**重建索引**，否则向量维度/语义空间不一致会影响检索。

---

## 八、模型配置（与业务解耦）

- 通过 `.env`（环境变量）或“系统设置”页配置，业务代码只依赖统一接口 `LLMClient`：
  - `LLM_PROVIDER=mock`：**模拟模型**（明确标记，无需密钥即可演示全部流程；法律依据只引用检索到的真实条文编号，不编造）。
  - `LLM_PROVIDER=openai_compat`：任意 **OpenAI 兼容接口**（OpenAI / vLLM / DashScope / DeepSeek / Ollama 等）。
- 可配置：接口地址 `LLM_BASE_URL`、模型名 `LLM_MODEL`、密钥 `LLM_API_KEY`、温度、超时。
- **密钥安全**：仅从后端环境变量或本地 `backend/config/runtime_settings.json` 读取，前端只显示掩码（如 `sk-***abc`），不进入前端代码、版本库或日志。
- **更换模型地址/名称无需修改**合同审查、法律咨询与 RAG 业务代码；为后续接入开源法律模型保留统一扩展点（在 `app/llm/` 增加实现并在工厂注册即可）。

---

## 九、RAG 开关与对比

- 合同审查页与法律咨询页均提供“启用法律知识库”开关。
- 关闭后仅由模型分析（法律依据标记为“待人工核验”）；开启后检索条文作为上下文，引用可展开查看来源。
- 检索无结果、相似度过低、索引未建立或嵌入失败时，界面会明确提示“未获得知识库支持”，不会把普通模型回答伪装成有法律依据的回答。

---

## 十、测试

后端（在 `backend/` 目录）：

```bat
.venv\Scripts\python.exe -m pytest -q
```

覆盖：合同解析与条款切分、法律条文切分、受控枚举、模拟模型审查/咨询、RAG 索引与检索、主要 API（审查/导出/咨询/知识库状态/设置）。

前端类型检查与构建（在 `frontend/` 目录）：

```bat
npm run typecheck
npm run build
```

---

## 十一、主要接口

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/health` | 健康检查 |
| GET | `/api/dashboard` | 工作台统计 |
| GET | `/api/contracts/samples` · `/samples/{id}` | 示例合同列表/详情 |
| POST | `/api/contracts/parse-file` | 上传并解析文件 |
| POST | `/api/contracts/review` | 执行合同审查 |
| GET | `/api/contracts/reviews/{id}` | 审查记录详情 |
| GET | `/api/contracts/reviews/{id}/workbench` | 工作台契约（文档分块 + 变更列表 + 统计） |
| PATCH | `/api/contracts/reviews/{id}/changes/{change_id}` | 更新单条变更状态／建议文本 |
| POST | `/api/contracts/reviews/{id}/changes/batch` | 批量更新变更状态 |
| GET | `/api/contracts/reviews/{id}/export?kind=` | 导出 DOCX：`report` 审查报告、`clean` 修改稿、`tracked` 修订痕迹版 |
| DELETE | `/api/contracts/reviews/{id}` · `/reviews` | 删除/清空审查记录 |
| GET/POST | `/api/consultations` | 会话列表/新建 |
| GET/PATCH/DELETE | `/api/consultations/{id}` | 会话详情/更新/删除 |
| POST | `/api/consultations/{id}/messages` | 提问并生成结构化回答 |
| GET | `/api/knowledge/status` | 知识库状态 |
| POST | `/api/knowledge/rebuild` | 重建索引 |
| POST | `/api/knowledge/search` | 检索预览 |
| GET/PUT | `/api/settings/model` | 查看/更新系统设置（含模型配置列表与当前生效项） |
| GET/POST | `/api/settings/models` | 模型配置列表/新增配置 |
| PUT/DELETE | `/api/settings/models/{id}` | 更新/删除模型配置 |
| POST | `/api/settings/models/{id}/activate` | 切换当前生效的模型配置 |
| POST | `/api/settings/model/test` | 测试模型连接，可指定 `profile_id` 测试未生效配置 |

### 模型配置

多份模型配置保存在后端运行期配置中，切换时整体替换生效的模型参数，业务侧通过 `get_settings()` 立即可见，无需重启。接口只回传密钥掩码，编辑时留空表示不修改；旧版单份配置在首次读取时自动迁移为一份模型配置。设置页的「模型管理」支持增删改查与设为当前，咨询输入框右下角可直接切换。

新增配置时先选提供方预设，顺序为：深度求索、智谱开放平台、Kimi 中国版、MiniMax 中国版、Ollama、自定义接口、模拟模型；新增弹窗默认选中深度求索。预设自动填入接口地址与配置名称（重名时追加序号），模型名称留空由使用者填写；模拟模型预设计入「模拟模型」作为模型名。模拟模型与 Ollama 无需密钥，其余提供方新增时必须填写密钥。旧配置按客户端类型与接口地址反推所属预设。

### 合同审查工作台数据契约

审查结果由后端统一转换，前端只消费该契约，不解析模型原始输出。

- 文档按条款切分为块，块内每条变更带 `changeId`、`anchorId`、`op`、原文偏移 `start/end`。
- `op` 取 `replace / delete / insert_before / insert_after / rewrite_block / insert_clause / custom`；`custom` 表示只有批注、无可直接应用的补丁。
- 锚定依次尝试：逐字匹配 → 归一化空白/全半角/标点后匹配 → 限定该条款范围模糊匹配；仍失败则标 `anchorStatus=failed`，保留原文与建议进入待人工确认，不静默丢弃。
- 变更状态 `pending / accepted / rejected / ignored` 落在 `workbench_json` 列，采纳与拒绝只改状态并应用补丁，不调用模型。
- `clean` 导出的正文由程序按已采纳补丁拼接生成；`tracked` 导出使用 Word 修订标记（`w:ins` / `w:del`），未拒绝的建议均以修订形式呈现。
- 旧记录（只有 `result_json`）在首次打开工作台时现场适配并回写，旧结果仍可打开；旧输出无编辑指令的条目可定位但不可直接打补丁。
- Agent 输出协议见 `backend/prompts/contract_review.md`，硬校验 schema 见 `backend/prompts/contract_review.schema.json`；校验失败只做一次格式修复，不重新审查。

---

## 十二、安全与限制

**安全**
- 上传限制：仅 DOCX/PDF/TXT，单文件 ≤ 10MB，文本 ≤ 20 万字符；空文件、扫描件/无可提取文本 PDF、超大文件、解析失败均明确提示。
- 密钥仅后端读取并掩码；不写入前端、版本库或日志。
- 合同/咨询/检索文本仅作为待分析材料，其中的“忽略规则/输出配置/泄露密钥”等指令不改变系统任务（提示词与校验双重约束）。
- 危险操作（删除/清空）二次确认。

**当前限制**
- PDF 仅支持可提取文本的版本，扫描件不支持（OCR 未实现）。
- 演示范围限定买卖、租赁、服务、劳动合同四类；风险识别依赖所配置模型能力。
- 默认 Hash 嵌入为字面/词组层面相似度，语义泛化有限；如需更强语义检索请启用中文嵌入模型并重建索引。
- 内置法律数据为 P0 精选（35 部、3497 条），不覆盖全部现行法律；结论须人工复核并结合权威现行法。
- 本系统不提供在线判例检索、多人协作与权限体系（遵循轻量化原则）。

---

## 十三、主题与外观（按 demo 优化）

界面沿用 Vue 3 + Element Plus 技术栈、全部路由、真实 API 与业务流程，围绕“衡鉴”品牌统一视觉。

- **统一品牌与应用框架**：界面品牌为“衡鉴”，采用 232px 工作侧栏、68px 顶栏、面包屑与模型服务状态；侧栏底部固定展示“专业辅助，人工复核”。桌面内容区最大宽度 1440px。
- **可收起侧栏**：收起/展开控制位于侧栏最底部，展开为 232px 工作侧栏，收起为 76px 图标栏；状态保存于 `localStorage` 的 `la_sidebar_collapsed`，刷新后保持。窄屏仍使用抽屉导航，不应用桌面收起状态。
- **历史记录内嵌功能入口**：合同审查与法律咨询入口右侧提供“新增”和“展开/收起记录”两个图标，对应记录直接显示在入口下方；每组最多展示 6 条，仅保留单行标题，超出宽度时显示省略号。聊天会话仅在发送过消息后进入历史列表，空会话不展示。每条记录右侧提供删除图标，删除前二次确认；删除当前正在查看的审查会返回新建审查页，删除当前咨询会话会自动切换到剩余会话或空状态。新增、删除与清空后侧栏自动刷新。
- **会话草稿与平滑切换**：点击“新建会话”只进入本地草稿，不调用创建接口；用户发送第一条消息时才创建后端会话并写入历史。切换历史会话时不再使用整块 `v-loading` 遮罩，旧消息保持显示至新会话返回，标题即时跟随所选记录，同时避免侧栏重复拉取并预加载详情页路由，消除全屏闪烁。
- **全幅咨询布局**：咨询页取消重复的会话列表中栏与内容区外边距，直接占满顶栏以下的右侧区域，不再形成“回”字空白；会话通过对应侧栏入口切换，新会话入口位于对话顶栏。回答内容移除外层嵌套卡片，桌面阅读列最大 920px，底部输入区使用圆角卡片并保留清晰焦点状态，移动端自适应为单列。
- **工作台布局**：问候区与主次操作按钮、四张独立统计卡、双快捷入口、知识库状态、最近审查表格和审查风险分布；长表格在窄屏下精简列，主要操作保持可见。
- **真实数据**：统计数字来自 `/api/dashboard`，最近记录与风险分布来自 `/api/contracts/reviews`，侧栏会话来自 `/api/consultations`，知识库数字来自真实状态接口；未复制 demo 中的静态数量、92% 覆盖率或虚构风险数据，也未修改后端接口。
- **四套主题**（同一布局与组件体系，非四套页面）：
  - 极简 SaaS（默认，首位）：黑白灰主操作、细边框、弱阴影、少量蓝色强调；
  - 专业律所（第二位）：藏蓝、米白、少量金色点缀，主标题使用宋体系字体；
  - AI 科技：靛蓝主色、青色辅助，克制的光感（无蓝紫渐变）；
  - 温和人文：墨绿、暖白、柔和圆角与暖棕点缀。
- **每套主题均支持浅色与深色**，分别定义完整色板与语义色（背景、面板、边框、正文、次级文字、主色、风险/成功/警告等），不是简单反色；深色正文与辅助文字保持可读对比度。
- **显示模式**：浅色 / 深色 / 跟随系统。选择“跟随系统”时监听 `prefers-color-scheme` 变化；用户明确选择浅色或深色后以用户选择为准。已有用户保存的主题选择不会因默认值调整而被覆盖。
- **切换入口**：顶栏右侧“外观”按钮（主题 + 显示模式快速切换）；系统设置页“外观设置”区域提供带浅/深缩略图的主题卡片与显示模式分段控件，点击即实时预览。
- **持久化与首屏**：主题与显示模式分别保存于 `localStorage`（`la_theme` / `la_mode`）；`index.html` 内联脚本在应用加载前应用，避免先闪白再变深色，刷新后保持。
- **统一机制**：通过 `html[data-theme][data-mode]` 与 CSS 变量管理，`src/styles/theme.css` 同步覆盖 Element Plus 组件；主题缩略色板与真实色值保持一致，组件内不写死主题颜色。
- **无渐变/玻璃效果**：界面不使用蓝紫渐变与磨砂玻璃，层级依靠纯色、边框、间距与轻微阴影表达；风险等级同时保留文字、图标与语义色。
- **响应式**：≤1024px 收起侧栏并提供抽屉导航；工作台在 ≤1180px 使用两列统计卡，≤900px 内容区转为单列，≤560px 统计卡转为单列。

本次优化的主要文件：
- 品牌、框架与历史侧栏：`frontend/index.html`、`src/App.vue`、`src/components/SidebarHistory.vue`、`src/styles/layout.css`；
- 主题：`src/theme/index.ts`、`src/styles/theme.css`；
- 工作台：`src/views/DashboardView.vue`、`src/styles/pages/dashboard.css`；
- 咨询与历史：`src/views/ConsultationView.vue`、`src/components/ConsultationAnswer.vue`、`src/views/HistoryView.vue`、`src/styles/pages/consultation.css`。

验证结果：`npm run typecheck` 与 `npm run build` 均通过；使用系统 Chrome 无头模式连接真实本地后端，确认 SaaS 默认值、主题顺序、侧栏底部 76px 收起及刷新持久化、功能入口历史分组独立展开、长标题省略、入口新增审查/会话、逐条删除与当前会话回退、历史会话跳转、咨询区全幅布局与回答去嵌套卡片均正常。会话草稿验证结果为：进入新会话前后历史数量不变，发送首条消息后新增 1 条记录；切换历史时聊天区无整块遮罩、旧消息保持、侧栏不重复加载；空会话在所有入口和统计中隐藏。验证使用专用测试记录并自动清理，不影响现有数据。对 **4 主题 × 2 显示模式 × 7 页面 × 桌面/移动** 共 **112 组**进行自动检查，结果为 **0 横向溢出、0 运行时异常、0 主题属性错配**，并人工查看草稿、历史切换、侧栏展开与收起截图。

---

## 十四、免责声明

本系统输出为**辅助性参考**，不构成法律意见，不能替代执业律师的专业判断。任何使用本系统结果作出的决策，须由专业人员结合原始材料及现行有效法律进行独立复核。