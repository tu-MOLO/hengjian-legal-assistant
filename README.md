# 衡鉴 · 合同审查与法律咨询辅助系统

Contract Review & Legal Consultation Assistant

面向中小律所律师与律师助理的轻量化 Web 应用：上传或粘贴合同文本，获得带原文定位的风险审查结果与修改建议；在本地法律知识库（RAG）支持下进行连续法律咨询。

> **免责声明**：本系统仅提供辅助参考，**不能替代律师**。所有审查与咨询结果仅供参考，须由专业人员结合原始材料及现行有效法律进行独立复核。

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE) ![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white) ![Vue](https://img.shields.io/badge/Vue-3.5-42B883?logo=vue.js&logoColor=white) ![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688?logo=fastapi&logoColor=white) ![Node](https://img.shields.io/badge/Node-18%2B-339933?logo=node.js&logoColor=white)

---

## 项目简介

- **目标用户**：中小律所律师、律师助理、企业法务。
- **核心场景**：合同风险审查（含原文定位与修改稿导出）、法律咨询（带条文依据）、法律条文检索。
- **设计原则**：轻量化、本地优先、模型可替换。无需 Docker，无数据库服务，SQLite + 本地向量库即可运行。
- **项目状态**：可独立部署运行的成品系统，接口与数据契约稳定，欢迎通过 Issue 反馈。

审查结果中的原文、风险等级、修改建议与法律依据分开呈现；模型推断与知识库检索依据不混为一谈；事实不足或检索无依据时会明确提示，而不是编造法条。

---

## 功能特性

### 合同审查
- 支持 DOCX / PDF（文本层或扫描件自动 OCR）/ TXT / 图片（PNG/JPG/BMP/TIFF/WEBP，OCR）上传，或直接粘贴文本；限定买卖、租赁、服务、劳动合同四类。
- 按条款切分并保留原文与位置序号，输出风险等级（高 / 中 / 低 / 提示）、风险类型、条款位置、原文片段、风险说明、修改建议、建议条款示例与法律依据。
- 检查重要条款缺失，提供整体摘要、风险筛选与原文定位。
- 审查工作台：逐条采纳 / 拒绝 / 忽略，未处理、已采纳、已拒绝、已忽略分别着色，支持批量处理。
- 导出 DOCX 三种形态：审查报告、修改稿（仅已采纳）、修订痕迹版（Word `w:ins` / `w:del`）；另支持导出 Markdown 版审查报告。

### 法律咨询
- 独立咨询页，支持连续对话、新建会话、清空会话。
- 回答按「结论—分析—法律依据—处理建议—需要补充的信息—风险提示」组织。
- 事实不足时列出需补充信息；无可靠检索依据时明确提示，不编造法条。

### 法律知识库（RAG）
- 真实法律数据按「法律名称—章节—条文」切分，ChromaDB 持久化索引。
- 支持相似度检索、返回条数、阈值配置；引用可展开查看法律名称、条文编号、原文与来源。
- 可按法律层级与效力筛选，检索默认只返回现行有效条文。
- 页面提供「启用法律知识库」开关，便于对比有 / 无检索依据的回答。

### 记录与设置
- SQLite 保存审查与咨询记录，支持重新打开、删除、清空（危险操作二次确认）。
- 多份模型配置，可新增、编辑、删除与设为当前，无需重启；密钥仅显示掩码。

### 界面
- 四套主题（极简 SaaS、专业律所、AI 科技、温和人文）× 浅色 / 深色 / 跟随系统。
- 侧栏可收起并记忆状态；≤1024px 使用抽屉导航。

---

## 技术栈

| 层 | 选型 |
|---|---|
| 前端 | Vue 3 + TypeScript + Vite + Element Plus + vue-router + axios + markdown-it |
| 桌面外壳 | pywebview + 系统 WebView2 原生窗口；组件缺失时回退 Edge / Chrome App 窗口 |
| 后端 | Python + FastAPI + Pydantic + SQLite（原生 sqlite3） |
| 向量检索 | ChromaDB + 可替换嵌入（默认离线 Hash 字符 n-gram，可选 sentence-transformers 中文模型） |
| 模型接入 | 统一 `LLMClient` 接口：模拟模型 / 任意 OpenAI 兼容接口 |
| 测试 | pytest（后端服务与接口）、`vue-tsc` 类型检查 |

---

## 目录结构

```
legal-assistant/
├─ backend/
│  ├─ app/
│  │  ├─ main.py                # FastAPI 入口（可选托管前端 dist）
│  │  ├─ config.py              # 配置（环境变量 + 运行期配置，密钥仅后端读取）
│  │  ├─ enums.py / schemas.py  # 受控枚举与 Pydantic 数据结构
│  │  ├─ database.py / repository.py  # SQLite 初始化与仓储
│  │  ├─ llm/                   # 模型调用层：base / openai_compat / mock / factory
│  │  ├─ routers/               # 合同 / 咨询 / 知识库 / 设置 / 工作台路由
│  │  └─ services/              # 解析、审查、咨询、导出、工作台契约、RAG（services/rag/）
│  ├─ prompts/                  # 审查输出协议与 JSON Schema
│  ├─ scripts/                  # fetch_laws.py / build_index.py / check_index.py
│  ├─ law_data/                 # 已切分条文 chunks.jsonl 与来源说明 source.json
│  ├─ tests/                    # pytest
│  ├─ requirements.txt
│  └─ .env.example
├─ frontend/                    # Vue 3 前端（src/api、components、composables、router、styles、theme、utils、views）
├─ examples/                    # 示例合同文本与 samples.json 清单
├─ assets/                      # 品牌图标：衡鉴.ico（白底）、衡鉴-透明.ico（标题栏）
├─ scripts/windows/             # Windows 启动、打包与开发脚本
│  ├─ 衡鉴.vbs                  # 桌面双击入口（检查环境后无黑框启动）
│  ├─ 准备环境.bat              # 安装依赖 + 构建前端
│  ├─ dev-frontend.bat          # 前后端分离开发模式
│  ├─ desktop.py                # 桌面启动器：WebView2 原生窗口，浏览器兜底
│  ├─ 制作安装包.py             # 组装便携运行时并调用 Inno Setup 编译安装包
│  └─ 衡鉴安装.iss              # Inno Setup 安装脚本（含卸载清理）
├─ LICENSE
└─ README.md
```

---

## 快速开始

### 环境要求

源码部署：

- Python 3.10+（本项目在 Python 3.13 / Windows 11 实测）
- Node.js 18+（实测 Node 24）
- 无需 Docker、无需独立数据库服务

安装包：Windows 10/11 64 位，无需 Python、Node.js 或额外浏览器。桌面窗口优先使用系统 WebView2 运行时（随 Edge 安装）；组件缺失时回退 Edge / Chrome 窗口模式。

### 方式一：Windows 安装包

1. 从仓库 Releases 页面下载对应版本的安装程序，按向导选择安装目录；勾选桌面快捷方式可创建图标。
2. 双击桌面「衡鉴」启动，界面以原生窗口打开；关闭窗口即停止后端。
3. 卸载：在 Windows「设置 → 应用」中卸载，或使用开始菜单的「卸载 衡鉴」，或运行安装目录下的 `unins000.exe`。卸载时可选择是否保留审查与咨询记录，并自动清理 `%LOCALAPPDATA%` 下的缓存与索引副本。

> 安装包为自包含形式，内置 Python 运行时、依赖、前端构建产物与法律索引；默认使用模拟模型，接入真实模型需在设置页填写接口与密钥。
>
> 安装程序属于构建产物，不纳入版本库。如需要，也可在本地运行 `python scripts/windows/制作安装包.py` 生成，输出到 `dist-installer/`。

### 方式二：源码双击启动

1. 双击 `scripts/windows/衡鉴.vbs`。首次运行会自动打开命令行窗口执行 `准备环境.bat`（创建 `.venv`、安装依赖、构建前端）。
2. 准备完成后以 WebView2 原生窗口打开界面；WebView2 不可用时退为 Edge / Chrome 的 App 窗口，关闭窗口即停止后端服务。
3. 如需桌面快捷方式：右键 `scripts/windows/衡鉴.vbs` → 发送到 → 桌面快捷方式，图标可选 `assets/衡鉴.ico`。

前端源码比构建产物新时，入口会自动重新构建，改完前端直接双击即可看到新版。启动地址附带构建版本参数，避免窗口缓存旧页面。

> 桌面启动器依赖 Windows 组件（`ctypes.windll`），仅在 Windows 可用；其他系统请使用下面的手动方式。

### 方式三：手动部署（单进程）

```bat
python -m venv .venv
.venv\Scripts\activate
pip install -r backend\requirements.txt
copy backend\.env.example backend\.env

:: 需要严格复现 Windows 打包环境时，改用锁定版本（含全部传递依赖）
:: pip install -r backend\requirements.lock

cd frontend
npm install
npm run build
cd ..

cd backend
python scripts\build_index.py
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

访问 http://127.0.0.1:8000 ，接口文档 http://127.0.0.1:8000/docs 。

> 仓库已包含切分好的 `backend/law_data/chunks.jsonl`，因此离线只需构建索引。向量索引（`backend/data/chroma/`）与运行期数据库不入库，克隆后必须执行一次 `build_index.py`。

### 方式四：前后端分离开发

```bat
scripts\windows\dev-frontend.bat
```

该脚本会在后端未运行时自动于 8000 端口启动服务，然后以热更新方式启动前端（http://127.0.0.1:5173 ，已配置 `/api` 代理）。也可手动分别运行：

```bat
cd backend
python -m uvicorn app.main:app --reload --port 8000

cd frontend
npm install
npm run dev
```

---

## 配置说明

复制 `backend/.env.example` 为 `backend/.env` 后按需修改。不填密钥时默认使用模拟模型，可完整体验流程。

| 变量 | 说明 | 默认 |
|---|---|---|
| `LLM_PROVIDER` | `mock` 或 `openai_compat` | `mock` |
| `LLM_BASE_URL` | OpenAI 兼容接口地址 | `https://api.openai.com/v1` |
| `LLM_MODEL` | 模型名称 | `gpt-4o-mini` |
| `LLM_API_KEY` | 接口密钥（仅后端读取） | 空 |
| `LLM_TEMPERATURE` / `LLM_TIMEOUT` | 温度与超时（秒） | `0.2` / `60` |
| `EMBEDDING_PROVIDER` | `hash`（离线）或 `sentence_transformers` | `hash` |
| `EMBEDDING_MODEL` / `EMBEDDING_DIM` | 嵌入模型与维度 | `BAAI/bge-small-zh-v1.5` / `512` |
| `RETRIEVAL_TOP_K` / `RETRIEVAL_SCORE_THRESHOLD` | 检索条数与相似度阈值 | `5` / `0.15` |
| `MAX_UPLOAD_BYTES` / `MAX_TEXT_LENGTH` | 上传大小（字节）与文本长度上限 | 10MB / 20 万字符 |

- 业务代码只依赖统一接口 `LLMClient`，更换模型地址或名称无需改动审查、咨询与 RAG 代码；新增实现后在工作厂注册即可。
- 设置页内置提供方预设（深度求索、智谱、Kimi、MiniMax、Ollama、自定义、模拟模型），配置保存在 `backend/config/runtime_settings.json`。
- 密钥只从环境变量或运行期配置读取，前端仅显示掩码，不进入前端代码、版本库与日志。

### 嵌入模型

- 默认 Hash 字符 n-gram 嵌入：纯离线、零下载、可复现，适合关键条文召回，语义泛化能力有限。
- 可选中文语义模型：

  ```bat
  pip install sentence-transformers
  ```

  然后在设置页或 `.env` 中切换为 `sentence_transformers`，并执行 `python scripts\build_index.py` 重建索引。
- 依赖或模型下载失败时自动降级为 Hash 嵌入，并在知识库状态页明确提示。

> 更换嵌入模型后必须重建索引，否则向量维度与语义空间不一致会导致检索异常。

---

## 法律知识库

### 数据来源

- 默认来源：`https://github.com/LawRefBook/Laws`（GitHub 公开法律数据仓库，分支 `master`）。
- 本仓库已导入 **42 个法律文件、3497 条条文**：法律 2595 条、司法解释 629 条、行政法规 250 条、部门规章 23 条；覆盖民法典全七编，以及合同、公司、劳动、消费者、民事诉讼与仲裁等法域。完整清单以 `backend/law_data/source.json` 为准。
- 同一法律只导入现行最新版本，每条条文记录 `level / version / valid_from / valid_to / in_force / division`；仓库中滞后于现行法的版本会主动跳过并记入 `source.json` 的 `skipped`。
- 若获取失败，脚本如实报错，不写入也不声称已导入；界面与脚本的数量均来自实际统计。

### 重新获取与索引

```bat
cd backend
python scripts\fetch_laws.py                 # 重新下载 + 切分 + 建索引（需联网）
python scripts\build_index.py                # 仅重建索引
python scripts\check_index.py                # 查看状态
python scripts\check_index.py --query "买卖合同逾期付款"   # 附带一次检索验证
```

`fetch_laws.py` 支持 `--files "路径1,路径2"` 指定仓库内文件、`--no-index` 仅获取与切分。

### 数据许可提示

代码以 MIT 发布，但**法律条文数据来自第三方仓库，该仓库未提供明确许可证声明**（详见 `source.json` 的 `license` 字段）。如需商用或再分发数据，请自行确认来源仓库说明与相关法律法规要求。系统仅将条文正文用于本地检索增强；如需更换数据源，将切分结果写入 `chunks.jsonl` 后执行 `build_index.py` 即可。

---

## 主要接口

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/health` | 健康检查 |
| GET | `/api/dashboard` | 工作台统计 |
| GET | `/api/contracts/samples` · `/samples/{id}` | 示例合同列表 / 详情 |
| POST | `/api/contracts/parse-file` | 上传并解析文件 |
| POST | `/api/contracts/review` | 执行合同审查 |
| GET | `/api/contracts/reviews/{id}` | 审查记录详情 |
| GET | `/api/contracts/reviews/{id}/workbench` | 工作台契约（文档分块 + 变更列表 + 统计） |
| PATCH | `/api/contracts/reviews/{id}/changes/{change_id}` | 更新单条变更状态 / 建议文本 |
| POST | `/api/contracts/reviews/{id}/changes/batch` | 批量更新变更状态 |
| GET | `/api/contracts/reviews/{id}/export?kind=` | 导出：`report` / `clean` / `tracked`（DOCX）、`markdown`（Markdown 报告） |
| DELETE | `/api/contracts/reviews/{id}` · `/reviews` | 删除 / 清空审查记录 |
| GET/POST | `/api/consultations` | 会话列表 / 新建 |
| GET/PATCH/DELETE | `/api/consultations/{id}` | 会话详情 / 更新 / 删除 |
| POST | `/api/consultations/{id}/messages` | 提问并生成结构化回答 |
| GET | `/api/knowledge/status` | 知识库状态 |
| POST | `/api/knowledge/rebuild` | 启动后台重建索引（立即返回任务状态） |
| GET | `/api/knowledge/rebuild/status` | 查询重建进度与结果 |
| POST | `/api/knowledge/search` | 检索预览 |
| GET/PUT | `/api/settings/model` | 查看 / 更新系统设置 |
| GET/POST | `/api/settings/models` | 模型配置列表 / 新增 |
| PUT/DELETE | `/api/settings/models/{id}` | 更新 / 删除模型配置 |
| POST | `/api/settings/models/{id}/activate` | 切换当前生效配置 |
| POST | `/api/settings/model/test` | 测试模型连接（可指定 `profile_id`） |

### 审查工作台数据契约

- 文档按条款切分为块，块内变更带 `changeId / anchorId / op / start / end`；`op` 取 `replace / delete / insert_before / insert_after / rewrite_block / insert_clause / custom`。
- 锚定依次尝试：逐字匹配 → 归一化空白 / 全半角 / 标点后匹配 → 限定条款范围模糊匹配；仍失败则标记 `anchorStatus=failed`，保留原文进入待人工确认，不静默丢弃。
- 采纳 / 拒绝只更新 `workbench_json` 中的状态并应用补丁，不调用模型。
- `clean` 导出由已采纳补丁拼接生成；`tracked` 导出使用 Word 修订标记，未拒绝的建议以修订形式呈现；`markdown` 导出审查报告的纯文本版。
- 模型输出协议见 `backend/prompts/contract_review.md`，硬校验 Schema 见 `backend/prompts/contract_review.schema.json`；校验失败只做一次格式修复，不重新审查。

---

## 测试

后端（在 `backend/` 目录，使用项目虚拟环境）：

```bat
..\.venv\Scripts\python.exe -m pytest -q
```

覆盖合同解析与条款切分（含图片 / 扫描件真实 OCR 回归）、法律条文切分、受控枚举、模型配置、模拟模型审查 / 咨询、RAG 索引与检索、工作台契约与导出、主要 API。GitHub Actions 会对后端 pytest 与前端 `vue-tsc` + 构建自动执行（见 `.github/workflows/ci.yml`）。

前端（在 `frontend/` 目录）：

```bat
npm run typecheck
npm run build
```

---

## 安全与隐私

- 上传仅限 DOCX / PDF / TXT / 图片，单文件 ≤ 10MB，文本 ≤ 20 万字符；扫描版 PDF 与图片在本机离线 OCR（RapidOCR），单个扫描件默认最多 OCR 50 页；空文件、解析失败、OCR 未识别出内容均明确提示。
- 密钥仅由后端读取并以掩码回传，不写入前端、版本库或日志；日志不记录合同全文、咨询全文或密钥。运行日志位于 `backend/data/logs/app.log`（轮转，已加入 `.gitignore`）。
- 合同 / 咨询 / 检索文本仅作为待分析材料，其中的「忽略规则」「输出配置」「泄露密钥」等指令不改变系统任务（提示词与结构化校验双重约束）。
- 删除、清空等危险操作需二次确认。
- 约定了不应提交的本地文件：`backend/.env`、`backend/config/runtime_settings.json`、`backend/data/`、`backend/law_data/raw/`、`frontend/node_modules/`、`frontend/dist/` 等，详见 `.gitignore`。

---

## 已知限制

- 扫描版 PDF 与图片走本机 OCR，识别质量受扫描清晰度、拍摄角度影响；超长扫描件（默认 > 50 页）请拆分后分批上传。
- 仅做 OCR 转文本，未还原表格 / 版面结构；复杂表格建议提供 DOCX 或文本型 PDF。
- 当前支持买卖、租赁、服务、劳动合同四类；风险识别质量依赖所配置模型能力。
- 默认 Hash 嵌入为字面 / 词组层面相似度，语义泛化有限；需要更强语义检索请启用中文嵌入模型并重建索引。
- 向量索引不可用或加载失败时自动降级为关键词检索（条文号精确匹配 + BM25），语义召回能力随之下降，界面知识库状态会给出提示。
- 内置法律数据为精选子集（42 个文件、3497 条），不覆盖全部现行法律。
- 不提供在线判例检索、多人协作与权限体系（遵循轻量化原则）。

---

## 贡献指南

欢迎提交 Issue 与 Pull Request。

1. Fork 仓库并从 `main` 创建特性分支，例如 `feat/contract-export`。
2. 提交前确保通过：
   - `cd backend` 后 `..\.venv\Scripts\python.exe -m pytest -q`
   - `cd frontend` 后 `npm run typecheck` 与 `npm run build`
3. 提交信息沿用现有风格：`feat: …` / `fix: …` / `style: …` / `docs: …` / `refactor: …`。
4. PR 中说明改动动机、影响范围与验证方式；涉及接口或数据契约变更时同步更新本 README。
5. **请勿提交**任何真实合同、密钥或个人信息；新增法律数据须在 `source.json` 记录来源、获取时间与许可说明。

---

## 许可证

本项目代码以 [MIT License](LICENSE) 发布。

> 注意：`backend/law_data/` 中的法律条文来自第三方公开仓库，其许可证状态独立于本项目代码许可，再分发前请自行核实。

---

## 免责声明

本系统输出为**辅助性参考**，不构成法律意见，不能替代执业律师的专业判断。任何依据本系统结果作出的决策，须由专业人员结合原始材料及现行有效法律进行独立复核。

---

Made with ❤️ by Molo
