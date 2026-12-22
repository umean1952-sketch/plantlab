# PlantLab

开源、免费的植物分子生物学研究工作台，集成 **每日文献推荐**、**高校机构访问引导与 6 槽精读卡**、以及 **实验步骤规划与仪器周排班**。支持 **本地单机自托管** 与 **在线多用户工作区隔离** 混合架构。

Free, open-source plant molecular biology workbench combining **daily literature discovery**, **institutional-access-guided deep reading (6-slot cards)**, and **experiment planning & weekly instrument scheduling** — architected for both **self-hosted Docker deployment** and **multi-user online workspaces**.

---

## 核心原则 / Core Principles

- **版权与隐私优先 / Copyright & Privacy First**
  - 不绕过出版商付费墙，不集中抓取或托管受版权保护的非 OA PDF。
  - 绝不收集或存储任何高校统一身份认证账号密码。
  - 仅存储公开元数据、摘要、OA/预印本链接与用户结构化笔记；上传的非 OA PDF 默认 `retain_pdf=false`（仅内存解析后丢弃原文）。
- **零成本可持续 / Zero-Cost Sustainable**
  - 使用免费开放接口：Europe PMC、OpenAlex、PubMed E-utilities、bioRxiv（可选 Unpaywall `UNPAYWALL_EMAIL`）。
  - AI 功能支持 BYOK（OpenAI 兼容接口）或本地 Ollama，同时内置确定性规则回退，**零 API Key 即可完整运行**。
- **不伪造数据 / Zero Fake Data**
  - 不编造论文、引用数、影响因子、试剂批号或评价；无实时数据时展示清晰空状态。

---

## 仓库结构 / Repository Layout

```text
plantlab/
├─ packages/schema/plantlab.schema.json   # Shared JSON Schema
├─ pipelines/daily-digest/                # Europe PMC + OpenAlex + PubMed + bioRxiv fetcher & unit tests
├─ apps/api/                              # FastAPI + SQLAlchemy 2 (SQLite default, Postgres-ready)
├─ apps/web/                              # Next.js App Router + Tailwind CSS + Lucide Icons + PWA
├─ data/papers-index.json                 # Real digest snapshot (or empty index)
├─ docker-compose.yml                     # Self-host stack (api + web + optional postgres profile)
└─ .github/workflows/                     # CI + scheduled daily digest workflow
```

---

## 快速启动 / Quickstart

### 1. Docker 自托管 / Self-Host with Docker

```bash
cp .env.example .env
docker compose up --build
```

- Web UI: `http://localhost:3000`
- FastAPI Docs: `http://localhost:8000/docs`

启用 PostgreSQL 多用户在线模式 / Enable PostgreSQL + Multi-user mode:

```bash
AUTH_MODE=multi \
DATABASE_URL=postgresql+psycopg://plantlab:plantlab@postgres:5432/plantlab \
SECRET_KEY=$(openssl rand -hex 32) \
docker compose --profile postgres up --build
```

### 2. 本地开发 / Local Development

**抓取每日文献 / Fetch Daily Digest:**

```bash
pip install -r pipelines/daily-digest/requirements.txt
python3 pipelines/daily-digest/fetch_digest.py --days 14 --limit 50 --output data/papers-index.json
```

**启动后端 / Run Backend API:**

```bash
cd apps/api
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

**启动前端 / Run Web Frontend:**

```bash
cd apps/web
npm install
npm run dev
```

---

## 高校机构访问指南 / Institutional Access Guide

在 Web 界面「设置 / Settings」中可配置 5 种访问模式：

1. **CARSI 联合认证（推荐中国高校师生）**：跳转出版商页面后点击 Institutional Login / Shibboleth 选择本校。**注意：使用 CARSI 时请关闭校园 VPN 与 EZproxy，避免双重代理导致认证失败或触发风控。**
2. **高校 EZproxy**：填写图书馆代理模板（必须包含 `{url}` 占位符，且仅允许 `http://` 或 `https://`，例如 `https://ezproxy.example.edu/login?url={url}`）。
3. **校园 VPN**：提示先连接本地校园 VPN 再打开出版商原文页。
4. **Zotero Connector**：配合浏览器 Zotero 插件按 DOI 定位与保存条目。
5. **仅出版商直链**：OA 与预印本论文始终直接跳转开放获取地址。

---

## BYOK 与本地 Ollama / AI Engine Configuration

- **无 Key 零配置**：不填任何 Key 时自动使用内置确定性植物分子生物学提取器，完整输出 6 槽精读卡与基因号外链（TAIR / Ensembl Plants / PlantCARE）。
- **BYOK**：在 `.env` 或浏览器「设置」中填入任意 OpenAI 兼容 `LLM_BASE_URL`、`LLM_API_KEY`、`LLM_MODEL`。
- **本地 Ollama**：填入 `OLLAMA_BASE_URL=http://localhost:11434` 与 `OLLAMA_MODEL=qwen2.5:7b`。

---

## 测试与验证 / Testing

```bash
# Daily digest pipeline unit tests (offline mocked HTTP)
pytest pipelines/daily-digest/test_fetch_digest.py -v

# Backend API tests (auth isolation, institution URL validation, digest, 6-slot reader, planning & clashes)
cd apps/api && pytest tests/test_api.py -v

# Frontend typecheck & production build
cd apps/web && npm run typecheck && npm run build
```

---

## V2 预留扩展点 / V2 Roadmap Hooks

- **视觉 OCR 引擎**：在 `/api/planning/ocr/preview` 接入 PaddleOCR-VL / Qwen2.5-VL，沿用现有「预览编辑 -> 用户确认 -> 写入台账」安全契约。
- **Zotero 本地 API 桥接 & 浏览器扩展**：双向同步文献标签、6 槽精读卡与机构跳转状态。
- **OR-Tools 约束排程器**：基于步骤依赖、细胞/植株培养周期与共享仪器约束自动优化周排班。
- **Watch Folder 本地守护进程**：监听本地下载目录，自动内存提取新下载 PDF 的 6 槽精读卡。

## License

MIT — see [LICENSE](./LICENSE).
