# 声明式布局规格（`yitu_api.py apply`）

用简短的 JSON 描述页面布局块，由 `scripts/yitu_api.py apply` 自动拉取各组件真实默认 Schema、注入规范字体（`阿里巴巴普惠体-Bold`）、保证背景置底、填充图表 `option.dataset` 与多系列 `series`、并按语义自动编组。

## 用法

```bash
# 1) 干跑校验（不写入服务端，检查坐标越界、层级顺序、分组结构）
PYTHONIOENCODING=utf-8 python scripts/yitu_api.py apply --page-id <pageId> --spec layout.json --dry-run

# 2) 实际下发（推荐开启 --auto-backup 先自动备份当前页面）
PYTHONIOENCODING=utf-8 python scripts/yitu_api.py --token-file /tmp/yitu_token.txt apply --page-id <pageId> --spec layout.json --auto-backup

# 3) spec 含本地图片（file / bgFile）时，加 --project-id，apply 会先上传到项目素材库
PYTHONIOENCODING=utf-8 python scripts/yitu_api.py --token-file /tmp/yitu_token.txt apply --page-id <pageId> --project-id <projectId> --spec layout.json --auto-backup
```

> 本地图片字段：`component` / `chart` 块用 `"file": "./bg.png"` 映射到 `url`；`metric_card` / `panel` 用 `"bgFile": "./card.png"` 映射到 `bgUrl`。相对路径以 spec 文件所在目录为基准；上传后统一变成 `/api/api/download/<id>`。dry-run 不会真正上传，只提示。

## 顶层字段

| 字段 | 说明 |
|---|---|
| `defaultFont` | 全局默认字体，缺省为 `阿里巴巴普惠体-Bold` |
| `blocks` | 布局块数组，支持 4 种 `type`：`metric_card` / `panel` / `chart` / `component` |
| `groups` | 可选，额外手动编组列表 `[{"name": "...", "memberIds": ["...", "..."]}]` |

## 4 种块类型

### 1. `metric_card`（常用三件套指标块）

自动生成 `DefaultImage`（背景，底层）+ `TextCommon`（标题）+ `Number`（数值），并自动编成一个语义分组。

| 字段 | 默认值 | 说明 |
|---|---|---|
| `x`, `y`, `w`, `h` | `w=300, h=120` | 卡片外框坐标与尺寸 |
| `title` / `value` | `"指标名称"` / `0` | 指标标题与数值 |
| `group` | `"指标块-<title>"` | 分组名；设 `false` 可不编组 |
| `bgKey` | `"DefaultImage"` | 背景组件 key；设 `null` 或 `noBg: true` 不生成背景 |
| `bgUrl` / `bgFit` / `bgOpacity` | `fit="fill"` | `DefaultImage` 图片地址与适配方式 |
| `bgFile` | — | 本地背景图路径，自动上传后写入 `bgUrl`（需 `--project-id`） |
| `titleSize` / `titleColor` | `18` / `"#CFE8FF"` | 标题字号与颜色 |
| `valueSize` / `valueColor` | `34` / `"#00F0FF"` | 数值字号与颜色 |
| `precision` / `showSeparator` / `prefix` / `suffix` | — | `Number` 精度、千分位、前后缀 |
| `align` | `"left"` | 标题与数值对齐方式（`left`/`center`/`right`） |

### 2. `panel`（语义面板块）

自动生成面板底框（默认 `Border08`，也可改为 `DefaultImage`）+ 可选面板标题 + 内部 `items`，并自动编成一个语义分组。

- 面板内 `items` 默认使用**相对面板左上角的坐标**（`relative: true`）；如需画布绝对坐标，显式传 `"relative": false`。
- 面板内如果混有背景与内容，编译器会自动把背景排在前面。

### 3. `chart`（图表快建）

支持 `BarCommon` / `LineCommon` / `PieCommon` 等 ECharts 图表，自动把 `data` 写入 `option.dataset` 并按系列数克隆 `seriesItem`：

- **柱/折线友好格式**：`{"categories": ["1月","2月"], "series": [{"name": "完成数", "values": [120, 200]}]}`
- **饼图友好格式**：`{"items": [{"name": "制造", "value": 45}, {"name": "服务", "value": 55}]}`（保留 `["product","value"]` 维度名，兼容 `PieCommon` 默认 `{@value}` 标签）
- **原生 dataset 格式**：`{"dimensions": [...], "source": [...]}`

### 4. `component`（任意组件）

支持平台任意 `manageKey`，提供常用简写（`text`、`value`、`url`、`file`、`fit`、`opacity`、`fontSize`、`fontColor`、`fontFamily`、`fontWeight`、`textAlign`、`chartTitle`、`data`）及深度合并补丁（`optionPatch`、`stylesPatch`、`newAttrPatch`）。

## 完整示例

```json
{
  "defaultFont": "阿里巴巴普惠体-Bold",
  "blocks": [
    {
      "type": "component",
      "key": "DefaultImage",
      "name": "整页底图",
      "x": 0, "y": 0, "w": 1920, "h": 1080,
      "file": "./assets/page-bg.png"
    },
    {
      "type": "component",
      "key": "TextCommon",
      "name": "顶部主标题",
      "x": 560, "y": 16, "w": 800, "h": 64,
      "text": "数字重庆运行监测驾驶舱",
      "fontSize": 36, "fontColor": "#FFFFFF", "textAlign": "center"
    },
    {
      "type": "metric_card",
      "group": "指标-年度总营收",
      "x": 40, "y": 110, "w": 340, "h": 130,
      "title": "年度总营收",
      "value": 1286.5,
      "precision": 1,
      "suffix": "亿元"
    },
    {
      "type": "panel",
      "group": "面板-月度趋势",
      "x": 40, "y": 260, "w": 600, "h": 360,
      "bgKey": "Border08",
      "title": "月度业务趋势",
      "items": [
        {
          "type": "chart",
          "key": "BarCommon",
          "name": "月度柱状图",
          "x": 20, "y": 54, "w": 560, "h": 286,
          "data": {
            "categories": ["1月", "2月", "3月"],
            "series": [
              {"name": "完成数", "values": [120, 200, 150]},
              {"name": "目标数", "values": [150, 180, 180]}
            ]
          }
        }
      ]
    }
  ]
}
```
