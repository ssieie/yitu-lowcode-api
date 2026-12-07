# yitu-lowcode-api（技能源码仓库）

本目录是「一图 / 数字重庆驾驶舱」低代码平台接口化操作技能的**权威源**，技能安装目录（`~/.claude/skills/yitu-lowcode-api`、`~/.agents/skills/yitu-lowcode-api`）和 `yitu-lowcode-api.zip` 都是它的产物。

## 目录

| 路径 | 说明 |
|---|---|
| `SKILL.md` | 技能主文档（工作流、约束） |
| `references/api_reference.md` | 接口清单、请求/响应样例、踩坑记录 |
| `references/spec_reference.md` | 声明式 `apply` 布局规格与示例 |
| `references/component_catalog.md` | 组件 key/版本/分类映射与核心字段 |
| `scripts/yitu_api.py` | curl 封装的接口客户端与声明式构建 CLI |
| `scripts/extract_schema.js` | 组件 JS 默认 Schema Node 沙箱提取器 |
| `sync-skill.sh` | 同步到用户级技能目录（改完技能后运行） |
| `package-skill.sh` | 重新打包 `yitu-lowcode-api.zip`（分发时运行） |

## 日常流程

1. 直接改 `SKILL.md` / `references/*` / `scripts/yitu_api.py`
2. `./sync-skill.sh` 同步到 `~/.claude/skills` 与 `~/.agents/skills`（Claude Code / Antigravity 等客户端即可使用新版本；也可传额外 skills 目录参数）
3. 需要分发时 `./package-skill.sh` 更新 zip
4. 变更说明记录在 `.workbuddy/memory/<日期>.md`，提交 git 由用户确认后进行

## 约束

- 令牌只由用户提供，不写入本仓库、不提交、不外发
- 破坏性接口操作（删除/覆盖页面）前先确认并备份页面数据
