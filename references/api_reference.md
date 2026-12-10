# Yitu 低代码平台 API 参考

> 来源：2026-11-02 对前端包（index.2d1989a6.js 及异步模块 chartEditStore / useDrag / componentStore / project.api 等）的逆向分析与实测验证。

## 基础信息

- 前端入口：`http://23.210.227.34:23343/yitu/#/chart/home/{projectId}`
- API 前缀：`http://23.210.227.34:23343/api/api`
- 组件资源：`http://23.210.227.34:23343/component/...`（**不带** /api/api 前缀）
- 鉴权头：
  - `Authorization: Bearer <JWT>` —— **令牌一律由用户提供**（用户消息里的 `Bearer eyJ...`，或写入本地 token 文件）。不要自行去浏览器 localStorage / leveldb / 控制台抓取令牌。
  - `X-Request-Source: Axios`
  - `Content-Type: application/json`
- 未授权响应：`{"status":401,"message":"未授权"}`（令牌过期时让用户重新提供，不要尝试绕过）
- 响应统一包 `{code, msg, data}`；成功时 code=200。少数列表接口直接返回数组（见第 0 节）。

**环境注意**：本机网关会拦截 Python urllib 请求（返回非预期响应），一律用 curl（或 requests/浏览器 fetch）发请求。

## 接口清单

### 0. 项目与页面解析（自己获取 projectId / pageId）

不要向用户索要 projectId、pageId，用下面两个接口自行解析。

#### 项目列表

```
GET /api/api/projectManage/project/page?page=1&limit=50
```

可选查询参数（实测有效）：

| 参数 | 含义 |
|---|---|
| `page` | 页码，从 1 开始 |
| `limit` | 每页条数（默认 20） |
| `projectName` | 项目名模糊搜索 |
| `workspaceId` | 限定某个工作空间 |
| `updateUserId` | 限定某用户最近编辑过的项目（**推荐用于"当前项目"判定**） |

响应结构（注意：**不套 `{code,data}`**）：

```json
{"data": [ {"id":"1935881011498414082","projectName":"测试","workspaceId":"...","updateTime":"2026-11-03 09:47:22"} ], "recordsTotal": 27, "recordsFiltered": 27}
```

#### 项目详情（含页面列表）

```
GET /api/api/projectManage/project/{projectId}
```

`data.pageList` 即页面清单，关键字段：

| 字段 | 说明 |
|---|---|
| `id` | pageId |
| `pageName` | 页面名（如「页面1」「页面2」） |
| `pageType` | 1=普通页，2=动态页/弹窗 |
| `masterType` | `PGOD`=普通内容页；`PGFG`=前景页；`PGBG`=背景页 |
| `sort` | 页面排序 |
| `updateTime` | 最后修改时间（用于判定"最近编辑的页面"） |

**解析策略（脚本 `resolve` 命令已实现）**：

1. projectId：用户给了项目名 → 按 `projectName` 搜索，精确名优先、`updateTime` 最新者胜；没给 → 用令牌里的 `id` 作 `updateUserId` 查"我最近编辑的项目"，取 `updateTime` 最大。
2. pageId：取 `project.pageList`，过滤 `pageType==1 && masterType=="PGOD"`（排除前景/背景页）；用户给了页面名 → 匹配；否则取 `updateTime` 最新的普通页。
3. 结果打印 `{projectId, projectName, pageId, pageName, workspaceId}`，后续所有接口直接用这两个 id。

### 1. 组件分类树

```
GET /api/api/manage/menuManageTreeWeb?manageLabel=0
```

`data` 为分类数组，每个分类含 `manageId`、`manageCategory`（分类名）、`childMenu`。五个目标分类：

| 分类 | manageId | 子类（menuKey → 名称） |
|---|---|---|
| 图表类 | D001014 | D001014001 柱状图 / ...002 条形图 / ...003 折线图 / ...004 气泡图 / ...005 雷达图 / ...006 散点图 / ...007 水球图 / ...008 表格 / ...009 塔状图 / ...010 饼状图 / ...011 词云图 / ...012 漏斗图 |
| 元素类 | D001016 | ...001 边框 / ...002 背景 / ...003 基本形状 / ...004 通用元素 / ...005 元素 |
| 数据指标 | D001017 | ...001 占比指标 / ...002 仪表盘 / ...004 翻盘 |
| 文本 | D001018 | ...001 通用文本 |
| 控件类 | D001019 | ...001 控件 |

（另有地图类 D001015、数字重庆 D001020、定制类 D001021，本技能暂不覆盖。）

### 2. 组件版本列表

```
POST /api/api/manageVersion/list
{"manageId": "<子分类 manageId>", "manageStatus": 1, "manageName": "", "orderByClause": "manage_sort desc"}
```

`data` 数组每项关键字段：
- `id` — manage 记录 id
- `manageKey` — 组件 key（如 `BarCommon`、`TextCommon`）
- `manageName` — 显示名
- `manageIcon` — 图标资源 id
- `manageVersion` 嵌套对象：`versionNumber`（如 `2.5.2`）、`id`（manageVersionId）

### 3. 组件脚本资源

```
GET /component/{manageKey}/{versionNumber}/{manageKey}@{versionNumber}.js
GET /component/{manageKey}/{versionNumber}/{manageKey}@{versionNumber}.css
```

无需鉴权。脚本内包含默认配置：查找 `JSON.parse('...')` 常量即可提取默认 `option` / `chartConfig`。这是生成新实例 option 的模板来源。

### 4. 页面数据

```
GET /api/api/projectManage/pageManage/page/{pageId}
```

`data` 含 `layers`（图层数组）、`componentList`（实例数组，对象字段已反序列化）、`settings` 等。

### 5. 创建组件实例（核心）

```
POST /api/api/tComponentIns
```

载荷（注意对象字段全部为 JSON 字符串）：

```json
{
  "id": "<14位小写字母数字>",
  "key": "<manageKey>",
  "version": "<versionNumber>",
  "pageId": "<pageId>",
  "attr": "{\"x\":100,\"y\":100,\"w\":400,\"h\":260,\"offsetX\":0,\"offsetY\":0,\"zIndex\":-1}",
  "chartConfig": "{\"key\":\"...\",\"chartKey\":\"V<key>\",\"conKey\":\"VC<key>\",\"title\":\"<显示名>\",\"category\":\"...\",\"categoryName\":\"...\",\"package\":\"...\",\"image\":\"/api/api/download/<manageIcon>\"}",
  "option": "{...组件默认 option 或修改后 option...}",
  "styles": "{\"filterShow\":true,\"hueRotate\":0,\"saturate\":1,\"contrast\":1,\"brightness\":1,\"opacity\":1,\"rotateZ\":0,\"rotateX\":0,\"rotateY\":0,\"skewX\":0,\"skewY\":0,\"blendMode\":\"normal\",\"animations\":[],\"perspective\":1000}",
  "newAttr": "{...}",
  "event": null,
  "sourceId": "<manage 记录 id>",
  "sourceType": 1,
  "componentSource": "null",
  "isGroup": 0,
  "apiConfig": "null",
  "commonDataConfig": "null",
  "dataConnecteConfig": "null",
  "refreshInterval": "0",
  "layers": "<完整图层数组 JSON 字符串，含本组件新图层>"
}
```

图层元素结构：`{"name","id","hide":false,"lock":false,"lockSize":false,"freeze":false,"key","isGroup":false,"defaultHidden":false,"pageId","hideUninstall":true}`

字段校验：缺 `key`/`version` 会返回 400 并指明缺失字段。

### 6. 批量更新实例

```
PUT /api/api/tComponentIns/batchUpdate
[{"id": "...", "pageId": "...", "attr": "...", "option": "...", ...}]
```

数组，元素为完整或部分实例字段（对象字段同样为 JSON 字符串）。用于改坐标、改数据、改样式。

### 7. 读取单个实例

```
GET /api/api/tComponentIns/{componentId}/{pageId}
```

### 8. 批量删除

```
DELETE /api/api/tComponentIns/batchDelete
{"ids": ["<实例id>", ...], "pageId": "<pageId>", "layers": "<删除后剩余的完整图层数组 JSON 字符串>"}
```

### 9. 复制实例

```
POST /api/api/tComponentIns/copy
```

### 10. 图层同步

```
PUT /api/api/projectManage/pageManage/page
{"id": "<pageId>", "layers": "<完整图层数组 JSON 字符串>"}
```

### 11. 分组（组合图层）——无独立接口，纯 layers 树操作

已实测验证（2026-11-02）：组合 = 重构 layers 树后调用第 10 节接口整体提交。分组本身**不产生 tComponentIns 记录**（分组实例是前端运行时根据 layers 树即时构造的）。

**分组节点结构**（成员图层移入 `children`）：

```json
{
  "id": "<14位小写字母数字>",
  "name": "分组名，建议语义化如 指标区",
  "hide": false, "lock": false, "lockSize": false, "freeze": false,
  "key": "group",
  "isGroup": true,
  "defaultHidden": false,
  "collapsed": true,
  "children": ["<成员图层对象，保持原结构>"]
}
```

**组合算法**（对照前端 setGroup 实现）：

1. 校验：成员必须在**同一层级**、均未锁定、不含状态面板组件（statusManage）
2. 从 layers 中移除成员图层
3. 在成员的**最小下标**处插入分组节点（保持原位层级）
4. `PUT pageManage/page {id, layers}` 整体提交

**解除分组**：把分组节点的 `children`  splice 回分组原位置，再提交。

**注意**：

- **分组标准是语义/内容块，不是组件类型**：一个指标块（背景+文本+数值）、一个面板（边框+标题+图表）是一组；不要把"所有图表"或"所有数字"按类型编成一组
- **避免过度组合**：分组嵌套过深、单组过大都会增加前端渲染和选中计算的负担，保持粒度适可而止
- 编辑器右侧属性面板中分组的坐标（x/y/w/h）是子组件包围盒，由前端自动计算，不存储在 layers 里
- 编辑器内分组显示 id 形如 `group_<id>`（带前缀），layers 里存的是无前缀 id
- 分组支持嵌套（children 里可以再含 isGroup 节点），但应控制层级深度
- 成员图层的 name/id/key 等字段保持不变

### 12. 动态页 / 弹窗（pageType=2）

弹窗不是普通组件的隐藏/显示，而是"状态面板 + 动态页"组合。2026-11-03 从 HAR 实测还原：

#### 创建动态页

```
POST /api/api/projectManage/pageManage/dynamicPage
{"componentInsId":"<状态面板实例id>","parentId":"<主页面pageId>","pageName":"状态1"}
```

返回动态页 id（如 `2117189932499963906`）。关键字段：

- `pageType: 2`（动态页；普通页面不是这个类型）
- `parentId`: 主页面 id
- `componentInsId`: 所属状态面板组件实例 id
- `settings.width/height`: 弹窗画布尺寸，默认 800×600
- `layers: null`、`componentList: []`：新建时是空弹窗

动态页内的组件用普通 `POST /tComponentIns` 创建，只是 `pageId` 填动态页 id；图层也用 `PUT pageManage/page {id: 动态页id, layers}` 保存。

#### 创建/更新状态面板组件

状态面板是普通组件实例，`key: "statusManage"`，`version: "1.0"`，`sourceId: "0"`。其 `option` 记录所有弹窗状态：

```json
{
  "id":"<状态面板实例id>",
  "name":"状态面板",
  "statusList":[{"id":"<动态页id>","name":"弹窗一","editFlag":false}],
  "currentStatusId":"<动态页id>",
  "chosenStatusId":"<动态页id>",
  "parentId":"<主页面pageId>",
  "width":800,"height":600,"x":0,"y":0,
  "useAnimation":true,"animationName":"move","animationTime":1000,
  "autoChange":false,"autoChangeTime":60000,
  "showCloseBtn":false,"useScroll":false
}
```

新增/删除/重命名弹窗后，要用 `PUT /tComponentIns/batchUpdate` 同步这个 `option.statusList` 和动态页 `pageName`；二者必须一致。

状态面板 attr 可先设为 `{x:0,y:0,w:800,h:600}`，编辑时平台可能改为整页尺寸（HAR 中出现 w=1920,h=1080）；弹窗实际尺寸主要由动态页 settings 决定。

#### 复制动态页

```
POST /api/api/projectManage/pageManage/dynamicPage/copy?id=<源动态页id>
```

返回新动态页（名称自动为"原名-副本"）。复制后同样要更新状态面板 `option.statusList`。

#### 重命名动态页

```
PUT /api/api/projectManage/pageManage/page
{"id":"<动态页id>","pageName":"弹窗二"}
```

### 13. 页面事件 pageEvent

#### 查询某组件事件

```
POST /api/api/pageEvent/getByQuery
{"pageId":"<pageId>","componentId":"<组件实例id>"}
```

#### 新增事件

```
POST /api/api/pageEvent/add
{
  "pageId":"<pageId>",
  "componentId":"<触发组件实例id>",
  "eventType":"0",
  "belongId":"",
  "event":"<事件对象 JSON 字符串>"
}
```

`event` 内层结构（对象必须 JSON 字符串化）：

```json
{
  "currentComponent":{"componentId":"gfp1cwoqhh1vyu","chartFrame":"common"},
  "eventName":"事件1",
  "eventType":"click",
  "actionType":"Show",
  "eventCondition":[],
  "conditionEffectType":0,
  "relateComponents":[{"componentId":"qyg9gha41xc00"}],
  "delay":0,
  "mapLayerId":"",
  "hideUninstall":true
}
```

**弹窗常用两种 actionType：**

- `Show`：点击触发组件，显示状态面板。`relateComponents` 填状态面板实例 id。
- `StatusChange`：点击触发组件，切换状态面板到某个动态页。字段：
  - `statusManageId`: 状态面板实例 id
  - `toggleStatusId`: 目标动态页 id

实测事件配置顺序：先 `getByQuery` 查空 → `pageEvent/add` → 再 `getByQuery` 验证。一个组件可添加多个事件（如事件1 Show，事件2 StatusChange）。

### 14. 组件事件辅助接口

```
GET /api/api/module/event/getByModuleId?moduleId=<组件实例id>
```

HAR 中该接口在配置事件前后调用，用于查询组件支持的事件/模块信息；空结果返回 `data: []`。

### 15. 图片上传（背景图 / 素材）——2026-12-07 HAR 实测

背景图不是用 base64 硬塞 option 的，编辑器的真实做法是**先把图片上传到项目素材库，再用下载地址引用**：

```
POST /api/api/uploadProject/{projectId}
Content-Type: multipart/form-data
form field: object      （字段名固定为 object）
```

curl 示例：

```bash
curl -sS -X POST \
  -H "Authorization: Bearer <JWT>" \
  -H "X-Request-Source: Axios" \
  -F "object=@./bg.png;filename=2062464478093561858_index_image.png" \
  "http://23.210.227.34:23343/api/api/uploadProject/2062464478093561858"
```

响应 `data` 关键字段：

```json
{
  "code": 200,
  "msg": "上传成功!",
  "data": {
    "id": "2129853437687984129",
    "fileName": "2062464478093561858_index_image.png",
    "fileNewName": "/1854507430997676034/project/2062464478093561858/5b4c5a08-....png",
    "fileType": "image/png",
    "fileSize": 12607,
    "fileUrl": "2129853437687984129",
    "createDate": "2026-12-07 16:20:04",
    "status": 1
  }
}
```

拿到 `data.id` 后，把它写进组件的 `option.dataset`（以 `DefaultImage` 为例）：

```json
{
  "id": "<组件实例id>",
  "pageId": "<pageId>",
  "option": "{\"dataset\":{\"dimensions\":[\"url\"],\"source\":[{\"url\":\"/api/api/download/2129853437687984129\"}]},\"fit\":\"contain\",\"borderRadius\":0,\"opacity\":1}"
}
```

`PUT /tComponentIns/batchUpdate` 提交即可。素材的公开访问地址是 `/api/api/download/{data.id}`，可直接用于 `DefaultImage` / `Images` / `CarouselImages` 等组件的 url。

**CLI**：`python scripts/yitu_api.py --token-file <t> upload-image --project-id <proj> --file bg.png`
输出包含 `id` 与 `url`；`apply` 的 spec 里也可以直接写 `"file"`（图片组件）或 `"bgFile"`（metric_card/panel 背景），加 `--project-id` 后会自动上传并回填 url。

> 小块图标/纹理仍可用 base64 data URI（`option.dataset.source[0].url = "data:image/png;base64,..."`，组件默认配置本身就是 data URI），但整屏背景、地图底图建议走 `uploadProject`，避免页面 JSON 过大。

### 16. 表格组件配置与数据映射（`SwiperTable` / `dataMap/save`）——2026-12-10 HAR 实测

来自 `har/table.har`（`SwiperTable@3.0.2` 滚动表格）：

1. **创建与尺寸**：`POST /api/api/tComponentIns` 创建时 `attr.h` 初始为 `0`，随后由 `PUT /api/api/tComponentIns/batchUpdate` 写入实际 `w`/`h`。
2. **`option` 结构差异（关键）**：
   - `SwiperTable@3.0.2`：列定义与样式都在 **`option.newOptions`** 下：
     - `option.dataset = {"dimensions": ["createTime", "eventOrigin", ...], "source": [{...}]}`
     - `option.newOptions.dataMap`：列数组（`field`、`name`、`width`、`textAlign`、`overflow`、`fontFamily`、`fontSize`、`color` 等）
     - `option.newOptions.tableHeaderConfig`（`show`、`height`、`lineHeight`、`bgColor`、`fontFamily`、`fontSize`、`color`）
     - `option.newOptions.tableBodyConfig`（`height`、`useStripe`、`oddBgColor`、`evenBgColor`、`fontFamily`、`fontSize`、`color`）
     - `option.newOptions.indexColumnConfig`（`show`、`width`、`columnName`、`textAlign`、`fontFamily`、`fontSize`、`color`）
   - `StaticTable@3.0.0`：`dataMap`、`tableHeaderConfig`、`tableBodyConfig`、`indexColumnConfig` 在 **`option` 顶层**，不在 `newOptions` 下。
3. **数据字段映射保存接口**：编辑器在配置表格数据映射时会调用：
   - 查询：`GET /api/api/dataMap/fetchByComponentId?id={componentId}&pageId={pageId}`
   - 保存：`POST /api/api/dataMap/save`

```json
{
  "pageId": "2128782231090065409",
  "componentId": "3w8vde1ghhe000",
  "mapData": "[{\"name\":\"通用标识\",\"typeName\":\"createTime\",\"displayName\":\"createTime\",\"displayStatus\":1},{\"name\":\"数据1\",\"typeName\":\"eventOrigin\",\"displayName\":\"eventOrigin\",\"displayStatus\":1}]",
  "originData": "[{\"name\":\"通用标识\",\"typeName\":\"createTime\",\"displayName\":\"createTime\",\"displayStatus\":1},{\"name\":\"数据1\",\"typeName\":\"eventOrigin\",\"displayName\":\"eventOrigin\",\"displayStatus\":1}]"
}
```

> `mapData` 与 `originData` 均为 **JSON 字符串**，首列 `name` 为 `"通用标识"`，其余列依次为 `"数据1"`、`"数据2"`...，`typeName` / `displayName` 对应 `dataset.dimensions` 字段名，`displayStatus: 1` 表示启用。

## 踩坑记录（重要）

1. **图表数据必须放 `option.dataset`**。组件运行时从 dataset（`{dimensions: [...], source: [...]}`）重建 series；只写 `xAxis.data` / `series.data` 会被忽略，画布上仍显示默认示例数据。
2. **数字翻牌器尺寸**：`flipperWidth` / `flipperHeight` 等字段控制显示大小，默认配置可能过小，需要按布局调整。
3. **layers 全量提交**：创建/删除/排序时都要带完整数组，否则图层列表会缺项。
4. **坐标系**：画布 1920×1080，attr 中 x/y/w/h 为画布像素；编辑器按 zoom 显示，与接口数据无关。
5. **id 规则**：实例 id 为 14 位小写字母数字随机串（如 `3s5um77mnv1pbo`）。
6. **newAttr 字段**：边框类组件含 sortStyle/borderPosition/themeColor 等；不填可能导致组件属性面板异常，建议从脚本默认配置提取。
7. **Python urllib 被网关拦截**：必须 curl。Node fetch、浏览器内 fetch 均可。
8. **chartConfig.image**：`/api/api/download/<manageIcon id>`，影响组件列表缩略图，不影响渲染。
9. **项目列表不套 `{code,data}`**：直接返回 `{data:[...], recordsTotal, recordsFiltered}`；分页参数是 `page` + `limit`，但服务端每页**实际固定返回 20 条**，判断翻页要看 `len(batch) < 20` 或 `recordsTotal`，不能按 limit 判断。
10. **同名项目大量存在**（"测试""test1"等）：仅按 `projectName` 搜索会命中他人项目且它们的 `pageList` 可能为空。定位时必须叠加 `updateUserId=<令牌里的 id>` 优先，并跳过没有 `PGOD` 页面的候选。
11. **动态页/弹窗不出现在 `project.pageList` 中**：弹窗页要靠状态面板 `option.statusList` 获取，`pageList` 只能用来找普通页面。
12. **中文参数编码**：curl 的 query 需 URL-encode；Windows shell 下运行脚本建议 `PYTHONIOENCODING=utf-8`。
13. **背景图/图片走素材上传，不要写本地路径**：`POST /api/api/uploadProject/{projectId}` 的 multipart 字段名必须是 `object`；上传成功后用返回的 `data.id` 拼 `/api/api/download/{id}` 写进 `option.dataset`。直接写本地文件路径（如 `D:\...\bg.png`）不会渲染。
14. **表格组件配置位置与字段映射**：`SwiperTable@3.0.2` 的 `dataMap` / `tableHeaderConfig` / `tableBodyConfig` / `indexColumnConfig` 在 `option.newOptions` 下（而 `StaticTable@3.0.0` 在 `option` 顶层），且编辑器会调用 `POST /api/api/dataMap/save` 保存 `mapData` / `originData` 字段映射。
15. **`TextCommon` 与 `Number` 纵坐标与高度修正（y-6, h+10）**：yitu 上的单行文本与数字计数器渲染时存在垂直偏移与内边距；按设计稿坐标还原时，`attr.y` 应设为 **`设计稿 y - 6`**，`attr.h` 应设为 **`设计稿 h + 10`**。

## 前端存储参考（调试时可对照）

localStorage 键：`yt-token`、`GO_SYSTEM`（userInfo.userToken）、`GO_PROJECT_STORE`（projectId/workspaceInfo）、`PROJECT_PAGE`（pages/currentPage/componentList/layers/settings 的完整快照——最快的实例结构参考）、`COMPONENT_STORE`（componentMenu）、`ACTION_EDIT_STORE`（操作历史，可见 layers 变更格式）。
