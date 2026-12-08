# Fiverr MCP 实测市场报告 — 2026-12-08

> 方法：直连 Fiverr 官方 MCP（`https://mcp.fiverr.com/mcp`，无鉴权，服务器可通），
> 用它自己的 `find_freelancers` 跑 5 组 brief + 5 组 filters，再对 9 个命中卖家拉
> `list_seller_gigs` 取 113 个真实报价。所有数字来自 MCP 返回，非网页观察。
>
> 复现：`/root/.hermes/cache/scratch/fiverr_mcp_probe.py`、`fiverr_market_scan.py`、`fiverr_price_scan.py`

---

## 一、Fiverr MCP 是什么（实测确认，不是文档转述）

| 项 | 实测值 |
|---|---|
| endpoint | `https://mcp.fiverr.com/mcp` |
| transport | Streamable HTTP（`GET` 返回 405，`POST initialize` 返回 200） |
| 鉴权 | **无**。无 API key、无登录、无需 Fiverr 账号 |
| serverInfo | `Fiverr-MCP v1.0.0`，protocolVersion `2025-06-18` |
| 工具数 | **23 个**（文档页写 7 个，已过时——文档比实现落后一个版本） |
| 从服务器访问 | ✅ 直连可通；经香港 socks 也通。**注意：`www.fiverr.com` 直连 403，`mcp.fiverr.com` 不 403** |

### 23 个工具分三组

**买家搜索与审查（7）**
`find_freelancers` / `get_freelancer_overview` / `get_seller_profile` / `get_seller_reviews_summary` / `list_seller_reviews` / `list_seller_gigs` / `submit_feedback`

**买家沟通（5）**
`send_message` / `list_conversations` / `get_conversation` / `manage_conversation` / 附件三件套（`get_attachment_upload_policy` / `open_attachment_upload` / `finalize_attachment_upload`）

**买家下单与订单管理（11）**
`create_checkout` / `get_checkout_status` / `list_orders` / `get_order` / `get_order_requirements` / `submit_order_requirements` / `get_order_activity` / `list_deliveries` / `accept_delivery` / `request_revision`

**关键结构事实：全部 23 个工具都是买家视角。** 卖家侧零工具——不能上架 gig、不能接单、不能交付。
server instructions 明确写着：*"You cannot message, hire, order or pay here"*（该句是旧版残留，实测 message/order 工具已在）。

### `find_freelancers` 的真实参数（文档没写全）

```json
{
  "brief": "自由文本（必填）",
  "client_id": "可选，调用方标识",
  "filters": {
    "seller_level": "level_one_seller | level_two_seller | top_rated_seller",
    "seller_language": ["en", "es"],
    "seller_location": ["US", "GB"],
    "delivery_time": 2,          // 天数，整数
    "budget": [20, 150]          // ⚠️ 是数组 [min,max]，写成 {"max":100} 会返回 0 条
  }
}
```
每次最多返回 **5 个卖家**。

---

## 二、市场实测：这个位到底有没有人

### A. 宽泛「KDP book formatting」

| 卖家 | 国家 | 评分 | 完成单 | 评价 |
|---|---|---|---|---|
| lyubomyr | 乌克兰 | 4.9 | **10501** | 7307 |
| cebooker | 斯里兰卡 | 4.9 | **18680** | 14096 |
| noman0103 | 巴基斯坦 | 4.8 | 474 | 263 |
| maria_latif1 | 巴基斯坦 | 5.0 | 47 | 41 |
| pacoandzoe | 美国 | 5.0 | 16 | 10 |

→ 头部卖家完成单 **1–1.9 万**。这是极度成熟的饱和类目。

### B. 我们原本的定位（"检查 PDF 是否符合 KDP 印刷规范"）

| 卖家 | 国家 | 评分 | 完成单 | 评价 |
|---|---|---|---|---|
| olat_value | 尼日利亚 | 5.0 | 10 | 11 |
| robin_zone | 法国 | **3.5** | 2 | 2 |
| sriramindesign | 印度 | 5.0 | 13 | 8 |
| ns_creative | 孟加拉 | 4.9 | 1020 | 695 |
| annajonestu | 菲律宾 | 4.9 | 239 | 176 |

→ 返回的是「低单量新卖家 + 排版老卖家」混合。**没有一个是专做"合规检查"的**——AI 语义匹配不到这类人，只能退到相近技能。

### C. 纯技术词（preflight / compliance / print specifications）
同样那 5 个人，外加 `belovedmide`（尼日利亚，2024 单）。**语义上被归一到"KDP 排版"**。

### D. filters 实测（证明过滤真的生效）

| 过滤条件 | 结果 |
|---|---|
| `budget:[20,150]` | 5 家，含 expert_tanvin（48 单） |
| `budget:[20,40]` | 5 家，含 annajonestu（239 单） |
| `delivery_time:2` | 5 家，含 publishingflare（8 单） |
| `top_rated_seller` | **完全换一批**：ebook_experts(2464) / arkonna(2094) / uniktexpert(935) / ansaritechs(713) / roger_solutions(370) |
| `seller_location:US/GB/CA/AU` | 换一批：smarttkeys(1950) / vivienreis(971) / dadal123(373) / edithdoraty(37) / miahay00(26) |

---

## 三、最要紧的发现：头部卖家已经在卖"KDP 被拒修复"

`ns_creative`（1020 单 / 4.9 分 / 695 评价）的 gig 原文摘要：

> "**Is your book being rejected by Amazon KDP because of cover or interior formatting errors?** I can help you fix the issues and prepare corrected, publication-ready files quickly."
>
> INTERIOR FIXES: **Bleed, trim size, margins and gutter** / Images extended past the trim line / **Low-resolution image check (300 dpi)** / **Fonts embedded**, transparency flattened / **PDF/X-1a:2001 export, correct color profile** / Section breaks, page order, pagination / Blank text boxes and hidden characters removed / Title page, copyright page and TOC checked

**这正是我们打算卖的每一项断言，他已经全写了，而且做了 1020 单。**

### 定价现实（113 个真实报价，9 个卖家）

| 口径 | 数值 |
|---|---|
| 全档 min / 中位 / max | $5 / **$45** / $1000 |
| p25 / p75 | $25 / $75 |
| **BASIC 入门档（41 个）** | $5–$150，**中位 $20** |

`ns_creative` 的三档：BASIC **$20**「Cover Errors」/ STANDARD **$30**「Interior Errors」/ PREMIUM（更高）——**都带 approval guarantee**。

---

## 四、结论（三条，都改变原计划）

1. **需求是真的，位子不是空的。** "KDP 拒绝"是真痛点（`ns_creative` 靠这一条做了 1020 单），但他已经把「检查 + 修复 + 通过保证」打包到 $20–30。

2. **我们的 $45/$95/$185 定价站不住。** 入门档比市场 BASIC 中位高三倍，而我们是 0 单 0 评价。**纯检查**在这个市场没有价格空间——因为检查是修复的免费前置步骤。

3. **真正的差异化不是"能检查"，是"不需要 InDesign 也能查，且给出可复核的断言报告"。** 他的修复依赖十年 InDesign 手工经验；我们能在分钟级给出逐页、逐条、带官方阈值来源的报告。这个价值对**自助排版的作者**（用 Word / Vellum / Canva，不会 InDesign）成立——他们付钱买的是"我哪里错了、按什么改"，不是"你帮我改"。

---

## 五、MCP 本身对我们的两个用途

### 用途 1：竞品与价格监控（已可自动化）

MCP 免费、无鉴权、服务器可通 → 可以做定时快照：某 brief 下前 5 名是谁、评分/单量/价格变化。
这是**真实的、零成本的竞争情报**，比人工刷网页强。

### 用途 2：新曝光入口的理解（不是我们能操作的）

Fiverr 官方把 AI 入口做成了"买家搜索层"：ChatGPT / Claude / Cursor / Codex 里说一句话就搜。
- 卖家的收益是"多一个被发现的方式"，**不需要任何配置**
- 我们能影响的是：gig 的 **skills 标签、标题、描述里的词**——因为它们决定 `find_freelancers` 的语义匹配
- 实测证据：`ns_creative` 的 24 个 skills 标签（KDP / Book formatting / EPUB / Typesetting / Adobe InDesign…）几乎覆盖了我们 brief 里的每个词，所以他一搜就在

### llms.txt 里的两条额外线索

- **WebMCP**：Fiverr 页面在支持的浏览器里会直接暴露工具给 AI Agent（省去读页面点按钮）。对我们无关（不控制浏览器）。
- **Fiverr Public REST API**：OAuth 2.0 + PKCE，需申请批准（`fiverr.com/docs/get-access`）。这是卖家侧自动化的唯一正规路径——MCP 不提供卖家工具。

---

## 六、建议的下一步（需要你拍板定价这一项）

| 动作 | 内容 |
|---|---|
| 定价改法 | BASIC 从 $45 降到 **$19**（对齐市场 BASIC 中位偏下，作为 0 单破局价），Standard **$49**，Premium **$99**。放弃"纯检查"独立档，改成"检查 + 逐条修复指令 + 复检" |
| 定位改写 | 从"我会检查"改成"**你用 Word/Vellum/Canva 排的书，不用会 InDesign 也能一次过审**"——这才是我们和他的真实差异 |
| 竞品监控 | 建 cron，每周快照这个 brief 下的前 5 名与价格（MCP 免费无鉴权，服务器可直连） |
| 上架 | 仍需你在本机操作（`www.fiverr.com` 对服务器 IP 403，只有 mcp 子域例外） |
