---
name: yitu-lowcode-api
description: 通过后端接口（而非 UI 拖拽）在"一图/数字重庆驾驶舱"低代码平台（http://23.210.227.34:23343/yitu）上查询组件库、创建/更新/删除组件实例、生成驾驶舱页面布局。当用户要求在该平台自动搭建大屏、驾驶舱框架、批量放置图表/元素/数据指标/文本/控件类组件，或分析该平台接口时使用。
agent_created: true
---

# Yitu 低代码驾驶舱 · 接口化操作

## 目的

用平台后端接口直接读写驾驶舱页面的组件实例与图层，替代脆弱、不可控的浏览器拖拽。覆盖五类组件：图表类、元素类、数据指标、文本、控件类。

## 使用时机

- 在该平台自动生成/调整驾驶舱页面布局或批量放置组件
- 用户明确说"不走拖拽""用接口实现"
- 需要分析该平台的前后端协议、组件数据结构

## 快速开始

```bash
# 1) 用户给的令牌写入临时文件（不要从浏览器抓）
#    或直接 export YITU_TOKEN="Bearer eyJ..."

# 2) 自动解析目标（不向用户索要 id）
PYTHONIOENCODING=utf-8 python scripts/yitu_api.py --token-file /tmp/yitu_token.txt resolve
#   用户已说明项目/页面时：
PYTHONIOENCODING=utf-8 python scripts/yitu_api.py --token-file /tmp/yitu_token.txt resolve --project 测试 --page 页面2

# 输出示例
# {"projectId":"1935881011498414082","projectName":"测试","pageId":"2117428614684839938","pageName":"页面2", ...}

# 3) 查看当前页面图层树（精简视图，含分组与坐标）
PYTHONIOENCODING=utf-8 python scripts/yitu_api.py --token-file /tmp/yitu_token.txt inspect-layers --page-id <pageId>

# 4) 背景图/素材：先上传到项目素材库，拿到 /api/api/download/<id> 地址
PYTHONIOENCODING=utf-8 python scripts/yitu_api.py --token-file /tmp/yitu_token.txt upload-image --project-id <projectId> --file bg.png

# 5) 推荐：声明式批量生成页面（先 --dry-run 校验，再 --auto-backup 下发）
#    spec 中可直接写 "file": "bg.png" / "bgFile": "card.png"，用 --project-id 自动上传
PYTHONIOENCODING=utf-8 python scripts/yitu_api.py apply --page-id <pageId> --spec layout.json --dry-run
PYTHONIOENCODING=utf-8 python scripts/yitu_api.py --token-file /tmp/yitu_token.txt apply --page-id <pageId> --project-id <projectId> --spec layout.json --auto-backup
```

## 工作流

1. **取令牌（用户提供）**：只使用用户给的令牌（消息里的 `Bearer eyJ...`，或用户指定的 token 文件）。**不要**自行去浏览器 localStorage / leveldb / 控制台抓取令牌。未提供或已过期（401）时向用户索要，不要尝试绕过。
2. **自动解析目标（不询问用户）**：`python scripts/yitu_api.py resolve` 自动定位 projectId / pageId。用户提到项目或页面名时带上 `--project <名称> --page <名称>`。解析规则：项目 = 令牌用户最近编辑的项目（或按名称精确匹配）；页面 = 该项目 `pageList` 中 `masterType=PGOD` 且 `updateTime` 最新的普通页。详见 references/api_reference.md 第 0 节。**不要向用户索要 projectId / pageId。**
3. **巡检与备份**：先用 `inspect-layers --page-id <pageId>` 了解现有图层与坐标；做删除、覆盖或大批量写入前，用 `backup --page-id <pageId>` 保存快照（出问题可用 `restore --page-id <pageId> --file <快照>` 一键回滚，支持 `--dry-run` 预览差异）。
4. **提取组件默认配置（自动）**：用 `fetch-schema --key <manageKey> --summary`（或 `--common` 批量预热 8 个核心组件）自动下载组件静态脚本并在 Node 沙箱中提取真实默认 `attr / chartConfig / option / styles / newAttr / seriesItem` 并本地缓存，无需手拼或人工翻 JS。如需确认未知组件最新 key/版本，再走 `menu` + `list`。
5. **上传背景图/素材（需要真实图片时）**：背景图、地图底图、缩略图先走 `upload-image --project-id <projectId> --file <本地图片>`，接口为 `POST /api/api/uploadProject/{projectId}`（multipart 字段名固定 `object`），返回 `data.id` 与 `/api/api/download/<id>` 地址，把它写进 `DefaultImage` 的 `option.dataset.source[0].url` 即可。详见 references/api_reference.md 第 15 节。小图标仍可用 base64 data URI，整屏大图不要硬塞。
6. **声明式生成布局（推荐）**：按 1920×1080 画布编写简短 `layout.json`（格式见 `references/spec_reference.md`，支持 `metric_card` / `panel` / `chart` / `component`），先跑 `apply --dry-run` 校验坐标越界、背景置底顺序和分组结构，确认无误后带 `--auto-backup` 执行。`apply` 会自动注入 `阿里巴巴普惠体-Bold`、把图表数据写入 `option.dataset` 并补齐 `series`、在内存维护全量 `layers` 并自动完成语义编组；spec 中的 `file` / `bgFile` 会在下发前自动上传（需 `--project-id`）。
7. **精细微调与图层管理**：
   - 修改已有组件数据/样式/坐标：`PUT /tComponentIns/batchUpdate`（CLI `update`）；图表数据必须写进 `option.dataset`（dimensions/source）。
   - 单独编组/解组：`group --page-id <pid> --name <语义名> --ids ...` / `ungroup --page-id <pid> --group-id <gid>`（按同一语义块组合，避免按类型编组或嵌套过深）。
   - 删除组件：`delete --page-id <pid> --ids ...`（已支持递归清理分组 `children` 内的图层并移除空分组）。
8. **弹窗与交互（可选）**：弹窗使用"状态面板组件 + 动态页"模型：先 `dynamic-create` 创建弹窗页，再在状态面板 `option.statusList` 中登记；点击交互用 `event-add`（`Show` 显示面板、`StatusChange` 切换弹窗）。结构与顺序见 references/api_reference.md 第 12-14 节。
9. **交付（不截图）**：操作完成后**不要**打开浏览器截图验证。用文字汇报改动摘要——目标项目/页面、备份路径（如有）、新增或修改的组件（名称、类型、坐标尺寸）、事件与分组、接口返回码——然后请用户自己在编辑器里确认。

## 资源

- `references/api_reference.md` — 全部接口端点、请求/响应样例、实例字段结构、踩坑记录。**底层操作前先读它。**
- `references/spec_reference.md` — 声明式 `apply` 布局规格说明与完整示例（`metric_card` / `panel` / `chart` / `component`）。
- `references/component_catalog.md` — 已探明的组件 key/版本/分类映射与常用组件实测字段（会过期，先用 `fetch-schema` 或接口复核）。
- `scripts/yitu_api.py` — 接口客户端与声明式构建 CLI（`resolve` / `projects` / `pages` / `inspect-layers` / `fetch-schema` / `upload-image` / `apply` / `backup` / `restore` / `group` / `ungroup` / `sync-layers` / `menu` / `list` / `get-page` / `create` / `update` / `delete` / `dynamic-create` / `dynamic-copy` / `rename-page` / `events` / `event-add`）。通过 `YITU_TOKEN` 或 `--token-file` 提供令牌，用 curl 发请求（本环境网关拦截 Python urllib）。Windows shell 下建议加 `PYTHONIOENCODING=utf-8`。
- `scripts/extract_schema.js` — Node 沙箱提取器，由 `yitu_api.py fetch-schema` 自动调用，从组件静态 JS 还原真实默认配置。

## 布局经验（用户实践约定）

- **常用三件套**：搭驾驶舱主要靠三个组件——`DefaultImage`（默认图片，做单块或整块背景铺底）、`Number`（数字计数，数字展示）、`TextCommon`（单行文本，基础文字）。详见 references/component_catalog.md 的"常用三件套"。
- **背景图/图片**：不要写本地路径，也不建议用 base64 塞大图。先 `upload-image` 上传（`POST /api/api/uploadProject/{projectId}`，multipart 字段 `object`），拿 `/api/api/download/<id>` 写进 `DefaultImage` 的 `option.dataset.source[0].url`。详见 references/api_reference.md 第 15 节。
- **字体**：统一使用 `阿里巴巴普惠体-Bold`（fontFamily）。
- **层级防覆盖**：背景类组件（DefaultImage/边框）必须先创建，使其位于 layers 数组**靠前（底层）**；内容与文字组件后创建，位于**靠后（顶层）**。生成后检查 layers 顺序与 attr.zIndex，避免背景盖住内容。
- **语义成组（纠正：不是按组件类型）**：按**同一语义/同一内容块**组合。典型模式：一个指标块 = 背景（DefaultImage）+ 描述（TextCommon）+ 数值（Number），三者为一组。之前把 4 个翻牌器按类型编成一组是错误示范。
- **避免过度组合**：不要嵌套过深或把整屏塞进一棵分组树，过深的分组树会给前端渲染/选中计算带来性能负担。粒度控制在"一个可独立维护的内容块"。

## 关键约束

- **令牌只来自用户**：用户消息里给，或写进 token 文件；不从浏览器存储/控制台自行提取，不打印完整令牌，不外发。
- **ID 自己解析**：projectId / pageId 一律用 `resolve` 得到，不向用户索要；解析失败时把候选列表报给用户，让其确认项目名。
- **不做截图验证**：操作完成后直接文字汇报，由用户在编辑器里确认。只有用户明确要求"截图看看"时才开浏览器。
- 所有对象型字段（attr、chartConfig、option、styles、event、apiConfig 等）在提交时都是 **JSON 字符串**，不是嵌套对象。
- layers 是**全量**而非增量：每次变更都要提交完整图层数组，漏掉会导致图层丢失。
- 组件实例 id 为 14 位小写字母数字随机串。
- 删除用 `DELETE /tComponentIns/batchDelete`，同样要带完整剩余 layers。
- 任何破坏性操作（删除、覆盖、发布）前先确认并备份现有页面数据。

## 迭代方向（TODO，逐步完善）

- [x] 弹窗/动态页（dynamicPage + statusManage，2026-11-03 HAR 还原）
- [x] 页面事件基础（pageEvent/add：Show、StatusChange，2026-11-03 HAR 还原）
- [x] 项目/页面自动解析（project/page 列表 + resolve，2026-11-03）
- [x] 工程化构建与防呆（`fetch-schema` 自动提取缓存、`apply` 声明式批量构建、`backup`/`restore`、`group`/`ungroup`/`inspect-layers`、递归删分组内图层，2026-12-07）
- [x] 图片/背景图上传（`uploadProject` + `DefaultImage` dataset.url，2026-12-07 HAR 还原；`upload-image` 命令与 spec `file`/`bgFile` 自动上传）
- [ ] 数据源绑定（apiConfig/commonDataConfig/共享数据源 relationByPage）
- [ ] 其余事件类型（JumpPage、UpdateData、Hide 等）与事件更新/删除接口
- [ ] 弹窗内组件的完整生成示例与关闭按钮配置
- [ ] 页面设置修改（背景、主题、缩放）接口
- [ ] 预览/发布接口与版本管理（projectVersion）
- [ ] 从已有页面反向导出布局为可复用模板
