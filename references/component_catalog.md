# 组件目录（已探明，2026-11-02）

> 版本可能更新；使用前用 `manageVersion/list` 复核 versionNumber 与 sourceId。

## 常用三件套（用户经验：搭驾驶舱主要就靠这几个）

| manageKey | 版本 | 名称 | 分类 | 用途 |
|---|---|---|---|---|
| DefaultImage | 2.8.0 | 默认图片 | 元素类/通用元素 D001016004 | 做单块或整块背景（铺底） |
| Number | 2.3.1 | 数字计数 | 数据指标/翻盘 D001017004 | 数字展示（优先于 FlipperNumber） |
| TextCommon | 2.3.0 | 单行文本 | 文本/通用文本 D001018001 | 基础文字展示 |

**字体约定**：常用字体 `阿里巴巴普惠体-Bold`（生成文本/数字类组件时把 fontFamily 设为该值）。

## 图表类（D001014）

| manageKey | 版本 | 名称 | 子类 |
|---|---|---|---|
| BarCommon | 2.5.2 | 柱状图 | D001014001 |
| LineCommon | 2.3.2 | 折线图 | D001014003 |
| PieCommon | 2.2.1 | 饼状图 | D001014010 |

数据格式：`option.dataset = {dimensions: [...], source: [[...],...]}`。

- BarCommon/LineCommon：dimensions 首列为类目轴，后续列为系列名；series.type 分别为 bar/line。
- PieCommon：dimensions 如 `["name","value"]`，series[0].type="pie"，标签可配 `{show:true,formatter:"{b} {d}%"}`。

## 元素类（D001016）

| manageKey | 版本 | 名称 | 子类 | 说明 |
|---|---|---|---|---|
| DefaultImage | 2.8.0 | 默认图片 | 通用元素 D001016004 | **常用**：单块/整块背景 |
| CustomBackground | 1.0.1 | 超级背景 | 背景 D001016002 | 整页背景 |
| Border03 | 0.2.53 | 边框组件01 | 边框 D001016001 | 标题栏装饰 |
| Border08 | 0.2.53 | 边框组件02 | 边框 D001016001 | 面板外框 |
| BorderSVG01~07 | 0.2.53 | svg边框01~06 | 边框 D001016001 | SVG 边框系列 |
| Images | 2.9.0 | 图片 | 通用元素 D001016004 | 普通图片 |
| CarouselImages | 2.8.2 | 轮播图片 | 通用元素 D001016004 | |
| Svg | 0.2.53 | 图标 | 通用元素 D001016004 | |
| CommonShape | 3.1.0 | 基本形状 | 基本形状 D001016003 | |
| ArrowMovement | 0.2.55 | 箭头动效 | 元素 D001016005 | |

## 数据指标（D001017）

| manageKey | 版本 | 名称 | 说明 |
|---|---|---|---|
| Number | 2.3.1 | 数字计数 | **常用**：数字展示 |
| FlipperNumber | 0.2.54 | 数字翻牌器 | option 含数值与 `flipperWidth`/`flipperHeight` 尺寸字段，需按布局调大 |
| NumberInterval | 2.1.0 | 数字定时翻牌器 | |

## 文本（D001018）

| manageKey | 版本 | 名称 | 说明 |
|---|---|---|---|
| TextCommon | 2.3.0 | 单行文本 | **常用**：基础文字；option 含 fontSize/fontColor/fontWeight/textAlign/fontFamily 等 |
| MultilineText | 2.3.0 | 多行文本 | |
| TextBarrage | 0.2.55 | 滚动文本 | |
| RichTextDisplay | 3.0.0 | 富文本 | |
| MarqueeCard | 2.9.0 | 跑马灯卡片 | |
| SwiperCard | 2.9.6 | 轮播卡片 | |
| CardList | 2.9.0 | 卡片列表 | |
| SwiperTable | 3.0.2 | 滚动表格 | |
| StaticTable | 3.0.0 | 分页表格 | |
| ImageTextSwiper | 0.2.54 | 图文轮播 | |
| ImageTextList | 2.3.2 | 图文列表 | |
| LinkUpDetails | 2.8.0 | 贯通看板状态灯 | |
| YygtPannel | 2.2.5 | 应用贯通面板 | |
| TimeRecord | 2.1.0 | 时间记录 | |
| getSetParams | 3.1.0 | 监听公共参数 | |

## 控件类（D001019）

| manageKey | 版本 | 名称 | 说明 |
|---|---|---|---|
| TimeCommon | 0.2.54 | 通用时间 | option 含 timeSize/timeColor/format 等 |

## 特殊组件

| manageKey | 版本 | 名称 | 说明 |
|---|---|---|---|
| statusManage | 1.0 | 状态面板 | 弹窗容器；sourceId="0"，option.statusList 管理动态页；不可参与编组 |

## 待补充

- [ ] 条形图 / 雷达图 / 水球图 / 散点图 / 气泡图 / 塔状图 / 词云图 / 漏斗图 / 表格的 key 与默认 dataset 结构
- [ ] 占比指标、仪表盘的 key 与 option 结构
- [ ] 控件类其余组件（下拉、按钮、日期等）
