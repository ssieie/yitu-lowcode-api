#!/usr/bin/env python3
"""Yitu 低代码平台接口客户端 CLI（含组件 Schema 提取、图层树编组、备份回滚、声明式布局构建）。

常用命令:
  set YITU_TOKEN="Bearer eyJ..."  (或 --token-file <path>)
  python yitu_api.py resolve                          # 自动解析 projectId / pageId
  python yitu_api.py resolve --project 测试 --page 页面2
  python yitu_api.py inspect-layers --page-id <pid>   # 树形查看页面图层与坐标
  python yitu_api.py fetch-schema --key Number --version 2.3.1 --summary
  python yitu_api.py backup --page-id <pid> --out backup.json
  python yitu_api.py restore --page-id <pid> --file backup.json --dry-run
  python yitu_api.py group --page-id <pid> --name "指标卡1" --ids id1 id2 id3
  python yitu_api.py ungroup --page-id <pid> --group-id <gid>
  python yitu_api.py upload-image --project-id <proj> --file bg.png   # 上传背景图/素材，返回 download 地址
  python yitu_api.py apply --page-id <pid> --spec layout.json --dry-run
  python yitu_api.py apply --page-id <pid> --project-id <proj> --spec layout.json --auto-backup

基础原子命令（保持向后兼容）:
  projects / pages / menu / list / get-page / create / update / delete /
  sync-layers / dynamic-create / dynamic-copy / rename-page / events / event-add

注意: 本环境网关拦截 Python urllib，统一走 curl；令牌由用户提供，不要自行抓取。
"""
import argparse
import base64
import copy
import datetime
import json
import os
import random
import shutil
import string
import subprocess
import sys
import tempfile
from urllib.parse import quote

BASE = 'http://23.210.227.34:23343'
API = BASE + '/api/api'
CANVAS_W = 1920
CANVAS_H = 1080
DEFAULT_FONT = '阿里巴巴普惠体-Bold'

# 已知常用组件的分类与默认版本索引（免扫描整棵目录；有令牌时仍优先用 manageVersion/list 复核最新元数据）
KNOWN_COMPONENTS = {
    'DefaultImage': {'manageId': 'D001016004', 'version': '2.8.0'},
    'Number': {'manageId': 'D001017004', 'version': '2.3.1'},
    'TextCommon': {'manageId': 'D001018001', 'version': '2.3.0'},
    'BarCommon': {'manageId': 'D001014001', 'version': '2.5.2'},
    'LineCommon': {'manageId': 'D001014003', 'version': '2.3.2'},
    'PieCommon': {'manageId': 'D001014010', 'version': '2.2.1'},
    'Border03': {'manageId': 'D001016001', 'version': '0.2.53'},
    'Border08': {'manageId': 'D001016001', 'version': '0.2.53'},
    'CustomBackground': {'manageId': 'D001016002', 'version': '1.0.1'},
    'CommonShape': {'manageId': 'D001016003', 'version': '3.1.0'},
    'Images': {'manageId': 'D001016004', 'version': '2.9.0'},
    'FlipperNumber': {'manageId': 'D001017004', 'version': '0.2.54'},
    'MultilineText': {'manageId': 'D001018001', 'version': '2.3.0'},
    'SwiperTable': {'manageId': 'D001018001', 'version': '3.0.2'},
    'StaticTable': {'manageId': 'D001018001', 'version': '3.0.0'},
    'TimeCommon': {'manageId': 'D001019001', 'version': '0.2.54'},
}

CORE_SCHEMA_KEYS = [
    'DefaultImage', 'Number', 'TextCommon',
    'BarCommon', 'LineCommon', 'PieCommon',
    'Border08', 'TimeCommon',
]

BG_COMPONENT_KEYS = {'DefaultImage', 'CustomBackground', 'CommonShape'}

# 实例提交时需要转为 JSON 字符串的字段
JSON_STRING_FIELDS = (
    'attr', 'chartConfig', 'option', 'styles', 'newAttr',
    'apiConfig', 'commonDataConfig', 'dataConnecteConfig', 'componentSource',
)


# ---------------------------------------------------------------------------
# 基础工具：令牌、HTTP(curl)、缓存、深合并
# ---------------------------------------------------------------------------

def get_token(args, required=True):
    tok = os.environ.get('YITU_TOKEN')
    if getattr(args, 'token_file', None):
        tok = open(args.token_file, encoding='utf-8').read().strip()
    if not tok:
        if not required:
            return None
        sys.exit('缺少令牌: 设置 YITU_TOKEN 环境变量或传 --token-file')
    if not tok.startswith('Bearer '):
        tok = 'Bearer ' + tok
    return tok


def check_auth_error(resp):
    if isinstance(resp, dict):
        if resp.get('status') == 401 or resp.get('code') == 401:
            sys.exit('接口返回 401 未授权：令牌无效或已过期，请向用户索要新令牌')
    return resp


def req(token, method, path, body=None, timeout=60):
    cmd = ['curl', '-sS', '--max-time', str(timeout), '-X', method,
           '-H', 'Authorization: ' + token,
           '-H', 'X-Request-Source: Axios',
           '-H', 'Content-Type: application/json']
    tmp = None
    if body is not None:
        tmp = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8')
        json.dump(body, tmp, ensure_ascii=False)
        tmp.close()
        cmd += ['-d', '@' + tmp.name]
    cmd.append(API + path)
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True,
                              encoding='utf-8', errors='replace')
    finally:
        if tmp and os.path.exists(tmp.name):
            os.unlink(tmp.name)
    if proc.returncode != 0:
        return {'error': 'curl_failed', 'returncode': proc.returncode,
                'stderr': proc.stderr.strip(), 'raw': proc.stdout}
    try:
        return check_auth_error(json.loads(proc.stdout))
    except json.JSONDecodeError:
        return {'raw': proc.stdout, 'stderr': proc.stderr.strip()}


def download_static(url, out_path, timeout=30):
    cmd = ['curl', '-sS', '-f', '--max-time', str(timeout), '-o', out_path, url]
    proc = subprocess.run(cmd, capture_output=True, text=True,
                          encoding='utf-8', errors='replace')
    if proc.returncode != 0:
        raise RuntimeError(f'下载失败 ({url}): {proc.stderr.strip() or f"exit {proc.returncode}"}')


def upload_project_image(token, file_path, project_id, filename=None, timeout=120):
    """上传图片到项目素材库（multipart 字段名固定为 object），返回 {id, url, ...}。

    背景图/素材的实现方式（2026-12-07 HAR 实测）：
      1) POST /api/api/uploadProject/{projectId}  multipart/form-data, field=object
      2) 服务端返回 data.id
      3) DefaultImage option.dataset.source[0].url = /api/api/download/{data.id}
    """
    if not os.path.isfile(file_path):
        raise FileNotFoundError(f'图片不存在: {file_path}')
    filename = filename or os.path.basename(file_path)
    form = '@{};filename={}'.format(os.path.abspath(file_path).replace('\\', '/'), filename)
    cmd = ['curl', '-sS', '--max-time', str(timeout), '-X', 'POST',
           '-H', 'Authorization: ' + token,
           '-H', 'X-Request-Source: Axios',
           '-F', 'object=' + form,
           f'{API}/uploadProject/{project_id}']
    proc = subprocess.run(cmd, capture_output=True, text=True,
                          encoding='utf-8', errors='replace')
    if proc.returncode != 0:
        raise RuntimeError(f'上传失败: {proc.stderr.strip() or f"exit {proc.returncode}"}')
    try:
        resp = check_auth_error(json.loads(proc.stdout))
    except json.JSONDecodeError:
        raise RuntimeError(f'上传返回非 JSON: {proc.stdout[:300]}')
    if not isinstance(resp, dict) or resp.get('code') != 200 or not resp.get('data'):
        raise RuntimeError(f'上传失败: {json.dumps(resp, ensure_ascii=False)[:400]}')
    data = resp['data']
    data['url'] = f"/api/api/download/{data['id']}"
    return data


def _upload_spec_files(spec, token, project_id, base_dir=None):
    """递归展开 spec 中的 file / bgFile 本地图片字段为已上传的 url / bgUrl。

    用法：
      component 块：{"key":"DefaultImage","file":"bg.png"}       -> url
      metric_card  ：{"bgFile":"card.png"}                      -> bgUrl
      panel        ：{"bgFile":"panel.png"}                      -> bgUrl
    返回上传记录列表。
    """
    uploaded = []
    cache = {}

    def resolve(path):
        if not os.path.isabs(path) and base_dir:
            path = os.path.join(base_dir, path)
        return path

    def upload_once(path):
        key = os.path.abspath(path)
        if key not in cache:
            cache[key] = upload_project_image(token, path, project_id)
            uploaded.append({'from': path, 'id': cache[key]['id'], 'url': cache[key]['url']})
        return cache[key]

    def walk(node):
        if isinstance(node, list):
            for x in node:
                walk(x)
            return
        if not isinstance(node, dict):
            return
        if node.get('file') and not node.get('url'):
            node['url'] = upload_once(resolve(node['file']))['url']
        if node.get('bgFile') and not node.get('bgUrl'):
            node['bgUrl'] = upload_once(resolve(node['bgFile']))['url']
        for v in node.values():
            if isinstance(v, (dict, list)):
                walk(v)

    walk(spec.get('blocks') or spec.get('items') or [])
    return uploaded


def spec_has_local_files(spec):
    found = []

    def walk(node):
        if isinstance(node, list):
            for x in node:
                walk(x)
        elif isinstance(node, dict):
            if node.get('file') and not node.get('url'):
                found.append(node['file'])
            if node.get('bgFile') and not node.get('bgUrl'):
                found.append(node['bgFile'])
            for v in node.values():
                if isinstance(v, (dict, list)):
                    walk(v)

    walk(spec.get('blocks') or spec.get('items') or [])
    return found


def gen_id(n=14):
    return ''.join(random.choices(string.ascii_lowercase + string.digits, k=n))


def deep_merge(base, patch):
    """递归合并 dict，不修改入参；列表和标量直接覆盖。"""
    if not isinstance(base, dict) or not isinstance(patch, dict):
        return copy.deepcopy(patch)
    res = copy.deepcopy(base)
    for k, v in patch.items():
        if isinstance(v, dict) and isinstance(res.get(k), dict):
            res[k] = deep_merge(res[k], v)
        else:
            res[k] = copy.deepcopy(v)
    return res


def ensure_json_str(val, default='null'):
    if val is None:
        return default
    if isinstance(val, str):
        return val
    return json.dumps(val, ensure_ascii=False)


def get_cache_dir(override=None):
    if override:
        d = override
    elif os.environ.get('YITU_CACHE_DIR'):
        d = os.environ['YITU_CACHE_DIR']
    elif os.name == 'nt' and os.environ.get('LOCALAPPDATA'):
        d = os.path.join(os.environ['LOCALAPPDATA'], 'yitu-lowcode-api', 'schema_cache')
    else:
        d = os.path.join(os.path.expanduser('~'), '.cache', 'yitu-lowcode-api', 'schema_cache')
    os.makedirs(d, exist_ok=True)
    return d


def token_claims(token):
    """解出 JWT payload（不校验签名），用于拿 userId。"""
    try:
        payload = token.split()[1].split('.')[1]
        payload += '=' * (-len(payload) % 4)
        return json.loads(base64.urlsafe_b64decode(payload))
    except Exception:
        return {}


# ---------------------------------------------------------------------------
# 项目 / 页面解析
# ---------------------------------------------------------------------------

def list_projects(token, name=None, workspace_id=None, user_id=None, max_pages=5, page_size=20):
    """项目列表；分页抓取（服务端每次固定返回 20 条），按 updateTime 倒序返回。"""
    rows = []
    for page in range(1, max_pages + 1):
        q = [f'page={page}', f'limit={page_size}']
        if name:
            q.append('projectName=' + quote(name))
        if workspace_id:
            q.append('workspaceId=' + str(workspace_id))
        if user_id:
            q.append('updateUserId=' + str(user_id))
        d = req(token, 'GET', '/projectManage/project/page?' + '&'.join(q))
        batch = d if isinstance(d, list) else (d.get('data') or [])
        if not batch:
            break
        rows.extend(batch)
        total = d.get('recordsTotal') if isinstance(d, dict) else None
        if len(batch) < page_size:
            break
        if isinstance(total, int) and len(rows) >= total:
            break
    rows.sort(key=lambda r: r.get('updateTime') or '', reverse=True)
    return rows


def get_pages(token, project_id):
    d = req(token, 'GET', f'/projectManage/project/{project_id}')
    return (d.get('data') or {}).get('pageList') or []


def resolve_target(token, project_name=None, page_name=None, workspace_id=None):
    """自行解析 projectId / pageId，不向用户索要。"""
    claims = token_claims(token)
    uid = claims.get('id')

    if project_name:
        pools = []
        if uid:
            pools.append(list_projects(token, name=project_name, workspace_id=workspace_id,
                                       user_id=uid, max_pages=2))
        pools.append(list_projects(token, name=project_name, workspace_id=workspace_id, max_pages=3))
        cands, seen = [], set()
        for pool in pools:
            for p in pool:
                if p['id'] not in seen:
                    seen.add(p['id'])
                    cands.append(p)
        exact = [p for p in cands if p.get('projectName') == project_name]
        cands = exact or cands
    else:
        cands = list_projects(token, user_id=uid, workspace_id=workspace_id, max_pages=2)
        if not cands:
            cands = list_projects(token, max_pages=1)

    if not cands:
        sys.exit('未能解析到项目：请确认令牌有效，或用 --project 指定项目名')

    project = chosen = None
    pages_of_project = []
    tried = []
    for p in cands[:8]:
        pages = get_pages(token, p['id'])
        normal = [x for x in pages if x.get('pageType') == 1 and x.get('masterType') == 'PGOD']
        tried.append({'id': p['id'], 'name': p.get('projectName'),
                      'updateTime': p.get('updateTime'), 'normalPages': len(normal)})
        if not normal:
            continue
        cand_page = None
        if page_name:
            cand_page = next((x for x in normal if x.get('pageName') == page_name), None) \
                or next((x for x in normal if page_name in (x.get('pageName') or '')), None)
        if page_name and cand_page is None:
            continue
        project, pages_of_project, chosen = (
            p, pages, (cand_page or max(normal, key=lambda x: x.get('updateTime') or ''))
        )
        break

    if project is None:
        sys.exit('未找到可用项目/页面（候选：%s）' % json.dumps(tried, ensure_ascii=False))

    return {
        'projectId': project['id'],
        'projectName': project.get('projectName'),
        'workspaceId': project.get('workspaceId'),
        'pageId': chosen['id'],
        'pageName': chosen.get('pageName'),
        'projectUpdatedAt': project.get('updateTime'),
        'pageUpdatedAt': chosen.get('updateTime'),
        'projectCandidates': tried,
        'pageList': [
            {'id': x['id'], 'name': x.get('pageName'), 'masterType': x.get('masterType'),
             'updateTime': x.get('updateTime')}
            for x in pages_of_project],
    }


def get_page_data(token, page_id):
    d = req(token, 'GET', f'/projectManage/pageManage/page/{page_id}')
    if not isinstance(d, dict) or d.get('code') != 200 or not d.get('data'):
        sys.exit(f'读取页面 {page_id} 失败: {json.dumps(d, ensure_ascii=False)[:400]}')
    return d['data']


def get_layers(token, page_id):
    return get_page_data(token, page_id).get('layers') or []


# ---------------------------------------------------------------------------
# 图层树操作（支持嵌套分组递归清理、语义成组、解除分组、树形巡检）
# ---------------------------------------------------------------------------

def make_layer_item(comp_id, key, name, page_id):
    return {
        'name': name or key,
        'id': comp_id,
        'hide': False,
        'lock': False,
        'lockSize': False,
        'freeze': False,
        'key': key,
        'isGroup': False,
        'defaultHidden': False,
        'pageId': page_id,
        'hideUninstall': True,
    }


def make_group_node(name, children, group_id=None, collapsed=True):
    return {
        'id': group_id or gen_id(),
        'name': name,
        'hide': False,
        'lock': False,
        'lockSize': False,
        'freeze': False,
        'key': 'group',
        'isGroup': True,
        'defaultHidden': False,
        'collapsed': collapsed,
        'children': children,
    }


def remove_layer_ids(layers, ids_set, prune_empty_groups=True):
    """递归从图层树中移除指定 id（含分组 children 内节点），返回 (新图层列表, 实际移除的 id 列表)。"""
    removed = []

    def _walk(nodes):
        out = []
        for node in nodes or []:
            nid = node.get('id')
            if nid in ids_set:
                removed.append(nid)
                continue
            if node.get('isGroup') and isinstance(node.get('children'), list):
                new_children = _walk(node['children'])
                if prune_empty_groups and len(new_children) == 0:
                    continue
                cloned = copy.deepcopy(node)
                cloned['children'] = new_children
                out.append(cloned)
            else:
                out.append(copy.deepcopy(node))
        return out

    return _walk(layers), removed


def _find_parent_and_indices(layers, target_ids):
    """查找每个 target_id 所在的父容器路径与下标。"""
    found = {}

    def _walk(nodes, path):
        for idx, node in enumerate(nodes or []):
            nid = node.get('id')
            if nid in target_ids:
                found[nid] = (path, idx, node)
            if node.get('isGroup') and isinstance(node.get('children'), list):
                _walk(node['children'], path + (nid,))

    _walk(layers, ())
    return found


def group_layers(layers, member_ids, group_name, group_id=None, collapsed=True):
    """按前端 setGroup 规则组合图层：校验同层/未锁/不含 statusManage，在最小下标处插入分组节点。"""
    unique_ids = list(dict.fromkeys(member_ids))
    if len(unique_ids) < 2:
        raise ValueError('分组至少需要 2 个成员图层')

    new_layers = copy.deepcopy(layers or [])
    found = _find_parent_and_indices(new_layers, set(unique_ids))

    missing = [i for i in unique_ids if i not in found]
    if missing:
        raise ValueError(f'以下图层 id 不存在，无法编组: {missing}')

    parent_paths = {found[i][0] for i in unique_ids}
    if len(parent_paths) != 1:
        raise ValueError('成员图层必须位于同一层级（不可跨分组编组）')

    for i in unique_ids:
        node = found[i][2]
        if node.get('lock'):
            raise ValueError(f'成员图层 {i} ({node.get("name")}) 已锁定，无法编组')
        if node.get('key') == 'statusManage':
            raise ValueError(f'状态面板 {i} (statusManage) 不可参与编组')

    parent_path = next(iter(parent_paths))
    container = new_layers
    for pid in parent_path:
        parent_node = next(n for n in container if n.get('id') == pid)
        container = parent_node['children']

    id_set = set(unique_ids)
    matched = [(idx, n) for idx, n in enumerate(container) if n.get('id') in id_set]
    min_idx = min(idx for idx, _ in matched)
    # 保持成员在原图层中的相对顺序（背景仍在前、内容仍在后）
    children = [n for _, n in matched]
    remaining = [n for n in container if n.get('id') not in id_set]
    gnode = make_group_node(group_name, children, group_id=group_id, collapsed=collapsed)
    remaining.insert(min_idx, gnode)

    if not parent_path:
        return remaining, gnode
    parent_ref = new_layers
    for pid in parent_path[:-1]:
        parent_ref = next(n for n in parent_ref if n.get('id') == pid)['children']
    target_parent = next(n for n in parent_ref if n.get('id') == parent_path[-1])
    target_parent['children'] = remaining
    return new_layers, gnode


def ungroup_layer(layers, group_id):
    """递归查找指定分组并将其 children 还原回原下标。"""
    clean_gid = group_id[6:] if group_id.startswith('group_') else group_id
    found = [False]

    def _walk(nodes):
        out = []
        for node in nodes or []:
            if node.get('isGroup') and node.get('id') in (group_id, clean_gid):
                found[0] = True
                out.extend(copy.deepcopy(node.get('children') or []))
            elif node.get('isGroup') and isinstance(node.get('children'), list):
                cloned = copy.deepcopy(node)
                cloned['children'] = _walk(node['children'])
                out.append(cloned)
            else:
                out.append(copy.deepcopy(node))
        return out

    result = _walk(layers)
    if not found[0]:
        raise ValueError(f'未找到分组 id: {group_id}')
    return result


def count_layers(layers):
    total = 0
    for node in layers or []:
        total += 1
        if node.get('isGroup') and isinstance(node.get('children'), list):
            total += count_layers(node['children'])
    return total


def format_layer_tree(layers, comp_map=None):
    """把 layers 树格式化为带坐标/状态的可读文本。"""
    comp_map = comp_map or {}
    lines = []

    def _walk(nodes, depth):
        indent = '  ' * depth
        for idx, node in enumerate(nodes or []):
            nid = node.get('id', '')
            name = node.get('name', '')
            key = node.get('key', '')
            flags = []
            if node.get('hide'):
                flags.append('hidden')
            if node.get('lock'):
                flags.append('locked')
            if node.get('defaultHidden'):
                flags.append('defaultHidden')
            flag_str = (' [' + ','.join(flags) + ']') if flags else ''
            if node.get('isGroup'):
                children = node.get('children') or []
                lines.append(f'{indent}[{idx}] [G] {name} (id={nid}, children={len(children)}){flag_str}')
                _walk(children, depth + 1)
            else:
                comp = comp_map.get(nid) or {}
                attr = comp.get('attr')
                if isinstance(attr, str):
                    try:
                        attr = json.loads(attr)
                    except Exception:
                        attr = {}
                coord = ''
                if isinstance(attr, dict) and 'x' in attr:
                    coord = f" ({attr.get('x')},{attr.get('y')} {attr.get('w')}x{attr.get('h')})"
                lines.append(f'{indent}[{idx}] [C] {name} <{key}> id={nid}{coord}{flag_str}')

    _walk(layers, 0)
    return '\n'.join(lines) if lines else '(空图层)'


# ---------------------------------------------------------------------------
# 组件元数据查询 & JS 默认 Schema 自动提取（带本地缓存）
# ---------------------------------------------------------------------------

def resolve_component_meta(token, key, manage_id=None, _list_cache=None):
    """通过 manageVersion/list 解析组件的最新 versionNumber / sourceId / manageIcon / manageName。"""
    _list_cache = _list_cache if _list_cache is not None else {}

    def _query_mid(mid):
        if mid not in _list_cache:
            d = req(token, 'POST', '/manageVersion/list', {
                'manageId': mid, 'manageStatus': 1,
                'manageName': '', 'orderByClause': 'manage_sort desc',
            })
            _list_cache[mid] = d.get('data') or []
        for r in _list_cache[mid]:
            if r.get('manageKey') == key:
                v = r.get('manageVersion') or {}
                return {
                    'key': key,
                    'sourceId': str(r.get('id', '0')),
                    'version': v.get('versionNumber'),
                    'versionId': v.get('id'),
                    'manageName': r.get('manageName'),
                    'manageIcon': r.get('manageIcon'),
                    'manageId': mid,
                }
        return None

    # 1) 优先查显式 manage_id 或 KNOWN_COMPONENTS 索引（仅 1 次请求）
    hint_mid = manage_id or (KNOWN_COMPONENTS.get(key) or {}).get('manageId')
    if hint_mid:
        hit = _query_mid(hint_mid)
        if hit:
            return hit

    # 2) 回退：扫描五类组件目录
    menu = req(token, 'GET', '/manage/menuManageTreeWeb?manageLabel=0').get('data') or []
    for cat in menu:
        for child in cat.get('childMenu') or []:
            mid = child.get('manageId')
            if not mid or mid == hint_mid:
                continue
            hit = _query_mid(mid)
            if hit:
                return hit
    return None


def fetch_component_schema(key, version=None, token=None, refresh=False,
                           cache_dir=None, _list_cache=None):
    """下载组件静态 JS 并用 Node 沙箱提取真实默认 attr/chartConfig/option/styles/newAttr/seriesItem。"""
    meta = None
    if token and (not version or refresh):
        meta = resolve_component_meta(token, key, _list_cache=_list_cache)
        if meta and not version:
            version = meta.get('version')
    elif token and key in KNOWN_COMPONENTS:
        # 有令牌时顺便补齐 sourceId/manageIcon（一次轻量列表查询，结果复用 _list_cache）
        meta = resolve_component_meta(token, key, _list_cache=_list_cache)

    if not version:
        version = (KNOWN_COMPONENTS.get(key) or {}).get('version')
    if not version:
        raise ValueError(f'无法确定组件 {key} 的版本号：请传 --version 或提供令牌以自动查询')

    cdir = get_cache_dir(cache_dir)
    cache_file = os.path.join(cdir, f'{key}@{version}.json')

    schema = None
    if not refresh and os.path.exists(cache_file):
        schema = json.load(open(cache_file, encoding='utf-8'))
        if meta and not schema.get('meta'):
            schema['meta'] = meta
            with open(cache_file, 'w', encoding='utf-8') as f:
                json.dump(schema, f, ensure_ascii=False, indent=2)
        return schema

    extractor = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'extract_schema.js')
    if not os.path.exists(extractor):
        raise RuntimeError(f'缺少提取脚本: {extractor}')
    if not shutil.which('node'):
        raise RuntimeError('fetch-schema 需要本机安装 Node.js（未找到 node 命令）')

    url = f'{BASE}/component/{key}/{version}/{key}@{version}.js'
    tmp_js = tempfile.NamedTemporaryFile('wb', suffix=f'_{key}.js', delete=False)
    tmp_js.close()
    try:
        download_static(url, tmp_js.name)
        proc = subprocess.run(['node', extractor, tmp_js.name],
                              capture_output=True, text=True, encoding='utf-8', errors='replace')
        if proc.returncode != 0:
            raise RuntimeError(f'解析组件脚本失败 ({key}@{version}): {proc.stderr.strip()}')
        extracted = json.loads(proc.stdout)
    finally:
        if os.path.exists(tmp_js.name):
            os.unlink(tmp_js.name)

    schema = {
        'key': extracted.get('key') or key,
        'version': version,
        'sourceUrl': url,
        'extractedAt': datetime.datetime.now().isoformat(timespec='seconds'),
        'meta': meta,
        'attr': extracted.get('attr') or {'x': 50, 'y': 50, 'w': 400, 'h': 260, 'offsetX': 0, 'offsetY': 0, 'zIndex': -1},
        'chartConfig': extracted.get('chartConfig') or {'key': key, 'chartKey': 'V' + key, 'conKey': 'VC' + key, 'title': key},
        'option': extracted.get('option') or {},
        'styles': extracted.get('styles') or {
            'filterShow': False, 'hueRotate': 0, 'saturate': 1, 'contrast': 1, 'brightness': 1,
            'opacity': 100, 'rotateZ': 0, 'rotateX': 0, 'rotateY': 0, 'skewX': 0, 'skewY': 0,
            'blendMode': 'normal', 'animations': [], 'perspective': 1000,
        },
        'newAttr': extracted.get('newAttr') or {},
        'seriesItem': extracted.get('seriesItem'),
    }
    with open(cache_file, 'w', encoding='utf-8') as f:
        json.dump(schema, f, ensure_ascii=False, indent=2)
    return schema


def summarize_schema(schema):
    opt = schema.get('option') or {}
    ds = opt.get('dataset')
    ds_preview = None
    if isinstance(ds, dict):
        src = ds.get('source') or []
        first_row = copy.deepcopy(src[0]) if src else None
        if isinstance(first_row, dict):
            for k, v in first_row.items():
                if isinstance(v, str) and len(v) > 80:
                    first_row[k] = v[:60] + f'...(len={len(v)})'
        ds_preview = {'dimensions': ds.get('dimensions'), 'sampleRow': first_row, 'rowCount': len(src)}
    return {
        'key': schema.get('key'),
        'version': schema.get('version'),
        'meta': schema.get('meta'),
        'attr': schema.get('attr'),
        'chartConfig': schema.get('chartConfig'),
        'hasSeriesItem': bool(schema.get('seriesItem')),
        'datasetPreview': ds_preview,
        'optionKeys': list(opt.keys()),
    }


# ---------------------------------------------------------------------------
# 备份与回滚
# ---------------------------------------------------------------------------

def backup_page(token, page_id, out_path=None):
    data = get_page_data(token, page_id)
    ts = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
    out_path = out_path or f'yitu_backup_{page_id}_{ts}.json'
    snapshot = {
        'backupVersion': 1,
        'savedAt': datetime.datetime.now().isoformat(timespec='seconds'),
        'pageId': page_id,
        'pageName': data.get('pageName'),
        'componentCount': len(data.get('componentList') or []),
        'layerCount': count_layers(data.get('layers') or []),
        'data': data,
    }
    parent = os.path.dirname(os.path.abspath(out_path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(snapshot, f, ensure_ascii=False, indent=2)
    return {
        'path': os.path.abspath(out_path),
        'pageId': page_id,
        'pageName': data.get('pageName'),
        'componentCount': snapshot['componentCount'],
        'layerCount': snapshot['layerCount'],
    }


def _serialize_component_for_api(comp, page_id):
    """把 get-page 返回的反序列化组件对象重新序列化成 tComponentIns 接口载荷。"""
    payload = {
        'id': comp['id'],
        'key': comp['key'],
        'version': comp.get('version', '1.0'),
        'pageId': page_id,
        'sourceId': str(comp.get('sourceId', '0')),
        'sourceType': comp.get('sourceType', 1),
        'isGroup': comp.get('isGroup', 0),
        'refreshInterval': str(comp.get('refreshInterval', '0')),
        'event': comp.get('event') if isinstance(comp.get('event'), (str, type(None))) else json.dumps(comp['event'], ensure_ascii=False),
    }
    for field in JSON_STRING_FIELDS:
        if field in comp:
            payload[field] = ensure_json_str(comp[field], 'null')
        else:
            payload[field] = 'null' if field in ('apiConfig', 'commonDataConfig', 'dataConnecteConfig', 'componentSource') else '{}'
    return payload


def restore_page(token, page_id, backup_file, dry_run=False):
    raw = json.load(open(backup_file, encoding='utf-8'))
    bdata = raw.get('data') if isinstance(raw, dict) and isinstance(raw.get('data'), dict) else raw
    if not isinstance(bdata, dict) or 'componentList' not in bdata:
        sys.exit('无效的备份文件：缺少 data.componentList')

    target_comps = {c['id']: c for c in (bdata.get('componentList') or [])}
    target_layers = bdata.get('layers') or []

    cur_data = get_page_data(token, page_id)
    cur_comps = {c['id']: c for c in (cur_data.get('componentList') or [])}
    cur_layers = cur_data.get('layers') or []

    to_delete = [cid for cid in cur_comps if cid not in target_comps]
    to_create = [cid for cid in target_comps if cid not in cur_comps]
    to_update = [cid for cid in target_comps if cid in cur_comps]

    plan = {
        'pageId': page_id,
        'dryRun': dry_run,
        'toDelete': to_delete,
        'toCreate': to_create,
        'toUpdate': to_update,
        'targetLayerCount': count_layers(target_layers),
    }
    if dry_run:
        return plan

    results = {'delete': None, 'create': [], 'update': None, 'syncLayers': None}
    working_layers = copy.deepcopy(cur_layers)

    if to_delete:
        working_layers, _ = remove_layer_ids(working_layers, set(to_delete), prune_empty_groups=True)
        results['delete'] = req(token, 'DELETE', '/tComponentIns/batchDelete', {
            'ids': to_delete,
            'pageId': page_id,
            'layers': json.dumps(working_layers, ensure_ascii=False),
        })

    for cid in to_create:
        comp = target_comps[cid]
        payload = _serialize_component_for_api(comp, page_id)
        cc = comp.get('chartConfig')
        if isinstance(cc, str):
            try:
                cc = json.loads(cc)
            except Exception:
                cc = {}
        title = (cc or {}).get('title') or comp['key']
        working_layers.append(make_layer_item(cid, comp['key'], title, page_id))
        payload['layers'] = json.dumps(working_layers, ensure_ascii=False)
        res = req(token, 'POST', '/tComponentIns', payload)
        results['create'].append({'id': cid, 'key': comp['key'], 'code': res.get('code'), 'msg': res.get('msg')})

    if to_update:
        batch = [_serialize_component_for_api(target_comps[cid], page_id) for cid in to_update]
        results['update'] = req(token, 'PUT', '/tComponentIns/batchUpdate', batch)

    results['syncLayers'] = req(token, 'PUT', '/projectManage/pageManage/page', {
        'id': page_id,
        'layers': json.dumps(target_layers, ensure_ascii=False),
    })
    plan['results'] = results
    return plan


# ---------------------------------------------------------------------------
# 声明式布局编译器与批量执行（apply）
# ---------------------------------------------------------------------------

def _is_bg_key(key, role=None):
    if role == 'bg':
        return True
    if role == 'fg':
        return False
    return key in BG_COMPONENT_KEYS or (key or '').startswith('Border')


def _normalize_chart_data(key, data):
    """把友好数据格式统一转换为 ECharts option.dataset = {dimensions, source}。"""
    if not data:
        return None
    if 'dimensions' in data and 'source' in data:
        return {'dimensions': list(data['dimensions']), 'source': copy.deepcopy(data['source'])}
    if 'items' in data:
        # 饼图等 name/value 列表，保留 product/value 维度名以兼容 PieCommon 默认 {@value} 标签模板
        rows = [{'product': item['name'], 'value': item['value']} for item in data['items']]
        return {'dimensions': ['product', 'value'], 'source': rows}
    if 'categories' in data and 'series' in data:
        cats = data['categories']
        series_list = data['series']
        dims = ['product'] + [s['name'] for s in series_list]
        rows = []
        for idx, cat in enumerate(cats):
            row = {'product': cat}
            for s in series_list:
                vals = s.get('values') or []
                row[s['name']] = vals[idx] if idx < len(vals) else 0
            rows.append(row)
        return {'dimensions': dims, 'source': rows}
    raise ValueError(f'图表 {key} 的 data 格式无法识别，需提供 dimensions+source、categories+series 或 items')


def _expand_spec_to_plan(spec):
    """将高层声明式 spec（含 metric_card / panel / chart / component）展开为有序组件列表与语义分组清单。"""
    default_font = spec.get('defaultFont', DEFAULT_FONT)
    raw_blocks = spec.get('blocks') or spec.get('items') or []
    components = []  # 每项: dict(id, key, version, name, x, y, w, h, role, ...)
    groups = []      # 每项: dict(name, memberIds)

    def _expand_single_item(item, offset_x=0, offset_y=0, inside_panel=False):
        itype = item.get('type', 'component')
        rel = item.get('relative', inside_panel)
        ox = offset_x if rel else 0
        oy = offset_y if rel else 0

        if itype == 'metric_card':
            bx = item['x'] + ox
            by = item['y'] + oy
            bw = item.get('w', 300)
            bh = item.get('h', 120)
            title = item.get('title', '指标名称')
            value = item.get('value', 0)
            gname = item.get('group') or f'指标块-{title}'
            bg_key = item.get('bgKey', 'DefaultImage')
            members = []

            # 1) 背景最先创建（确保位于 layers 底层）
            if bg_key and not item.get('noBg'):
                bg_id = item.get('bgId') or gen_id()
                bg_comp = {
                    'id': bg_id,
                    'key': bg_key,
                    'version': item.get('bgVersion'),
                    'name': item.get('bgName') or f'{title}-背景',
                    'x': bx, 'y': by, 'w': bw, 'h': bh,
                    'role': 'bg',
                    'url': item.get('bgUrl'),
                    'fit': item.get('bgFit', 'fill'),
                    'opacity': item.get('bgOpacity'),
                    'optionPatch': item.get('bgOptionPatch'),
                    'stylesPatch': item.get('bgStylesPatch'),
                }
                members.append(bg_comp)

            # 2) 描述文字（TextCommon）
            pad_x = item.get('paddingX', 20)
            pad_y = item.get('paddingY', 14)
            title_h = item.get('titleHeight', max(28, int(bh * 0.34)))
            title_id = item.get('titleId') or gen_id()
            members.append({
                'id': title_id,
                'key': 'TextCommon',
                'version': item.get('titleVersion'),
                'name': item.get('titleName') or f'{title}-标题',
                'x': bx + pad_x,
                'y': by + pad_y,
                'w': max(40, bw - pad_x * 2),
                'h': title_h,
                'role': 'fg',
                'text': title,
                'fontSize': item.get('titleSize', 18),
                'fontColor': item.get('titleColor', '#CFE8FF'),
                'fontFamily': item.get('titleFont', default_font),
                'fontWeight': item.get('titleWeight', 'normal'),
                'textAlign': item.get('align', 'left'),
                'optionPatch': item.get('titleOptionPatch'),
            })

            # 3) 核心数值（Number）
            val_y = by + pad_y + title_h + item.get('gap', 6)
            val_h = max(36, bh - (val_y - by) - pad_y)
            val_id = item.get('valueId') or gen_id()
            num_patch = copy.deepcopy(item.get('valueOptionPatch') or {})
            if 'precision' in item:
                num_patch['precision'] = item['precision']
            if 'showSeparator' in item:
                num_patch['showSeparator'] = item['showSeparator']
            if 'prefix' in item:
                num_patch['prefixText'] = item['prefix']
            if 'suffix' in item:
                num_patch['suffixText'] = item['suffix']
            if 'suffixColor' in item:
                num_patch['suffixColor'] = item['suffixColor']
            members.append({
                'id': val_id,
                'key': 'Number',
                'version': item.get('valueVersion'),
                'name': item.get('valueName') or f'{title}-数值',
                'x': bx + pad_x,
                'y': val_y,
                'w': max(40, bw - pad_x * 2),
                'h': val_h,
                'role': 'fg',
                'value': value,
                'fontSize': item.get('valueSize', 34),
                'fontColor': item.get('valueColor', '#00F0FF'),
                'fontFamily': item.get('valueFont', default_font),
                'fontWeight': item.get('valueWeight', 'bold'),
                'textAlign': item.get('align', 'left'),
                'optionPatch': num_patch or None,
            })

            components.extend(members)
            if item.get('group', True) is not False and len(members) >= 2:
                groups.append({'name': gname, 'memberIds': [m['id'] for m in members]})
            return [m['id'] for m in members]

        if itype == 'panel':
            px = item['x'] + ox
            py = item['y'] + oy
            pw = item['w']
            ph = item['h']
            title = item.get('title')
            gname = item.get('group') if isinstance(item.get('group'), str) else (f'面板-{title}' if title else None)
            bg_key = item.get('bgKey', 'Border08')
            panel_member_ids = []

            # 1) 面板底框/背景最先创建
            if bg_key and not item.get('noBg'):
                bg_id = item.get('bgId') or gen_id()
                components.append({
                    'id': bg_id,
                    'key': bg_key,
                    'version': item.get('bgVersion'),
                    'name': item.get('bgName') or (f'{title}-背景' if title else '面板背景'),
                    'x': px, 'y': py, 'w': pw, 'h': ph,
                    'role': 'bg',
                    'url': item.get('bgUrl'),
                    'fit': item.get('bgFit', 'fill'),
                    'opacity': item.get('bgOpacity'),
                    'optionPatch': item.get('bgOptionPatch'),
                    'stylesPatch': item.get('bgStylesPatch'),
                })
                panel_member_ids.append(bg_id)

            # 2) 可选面板标题
            if title:
                tid = item.get('titleId') or gen_id()
                components.append({
                    'id': tid,
                    'key': 'TextCommon',
                    'version': item.get('titleVersion'),
                    'name': f'{title}-标题',
                    'x': px + item.get('titleOffsetX', 20),
                    'y': py + item.get('titleOffsetY', 12),
                    'w': item.get('titleWidth', max(80, pw - 40)),
                    'h': item.get('titleHeight', 36),
                    'role': 'fg',
                    'text': title,
                    'fontSize': item.get('titleSize', 20),
                    'fontColor': item.get('titleColor', '#FFFFFF'),
                    'fontFamily': item.get('titleFont', default_font),
                    'fontWeight': item.get('titleWeight', 'bold'),
                    'textAlign': item.get('titleAlign', 'left'),
                    'optionPatch': item.get('titleOptionPatch'),
                })
                panel_member_ids.append(tid)

            # 3) 面板内子项（背景优先于前景排序）
            sub_items = item.get('items') or []
            sub_bgs = [s for s in sub_items if _is_bg_key(s.get('key'), s.get('role'))]
            sub_fgs = [s for s in sub_items if not _is_bg_key(s.get('key'), s.get('role'))]
            for sub in sub_bgs + sub_fgs:
                sub_ids = _expand_single_item(sub, offset_x=px, offset_y=py, inside_panel=True)
                # 若子项本身是独立语义块（已建组），不再强行拉平；单组件归入当前面板组
                if sub.get('type', 'component') not in ('metric_card', 'panel'):
                    panel_member_ids.extend(sub_ids)

            if item.get('group') is not False and gname and len(panel_member_ids) >= 2:
                groups.append({'name': gname, 'memberIds': panel_member_ids})
            return panel_member_ids

        if itype in ('chart', 'component'):
            cid = item.get('id') or gen_id()
            key = item['key']
            comp = {
                'id': cid,
                'key': key,
                'version': item.get('version'),
                'name': item.get('name') or item.get('title') or key,
                'x': item['x'] + ox,
                'y': item['y'] + oy,
                'w': item['w'],
                'h': item['h'],
                'zIndex': item.get('zIndex', -1),
                'role': item.get('role') or ('bg' if _is_bg_key(key) else 'fg'),
                'text': item.get('text'),
                'value': item.get('value'),
                'url': item.get('url'),
                'fit': item.get('fit'),
                'opacity': item.get('opacity'),
                'fontSize': item.get('fontSize'),
                'fontColor': item.get('fontColor'),
                'fontFamily': item.get('fontFamily', default_font),
                'fontWeight': item.get('fontWeight'),
                'textAlign': item.get('textAlign'),
                'chartTitle': item.get('chartTitle'),
                'data': item.get('data') or item.get('dataset'),
                'optionPatch': item.get('optionPatch'),
                'stylesPatch': item.get('stylesPatch'),
                'newAttrPatch': item.get('newAttrPatch'),
            }
            components.append(comp)
            return [cid]

        raise ValueError(f'未知的声明块类型: {itype}')

    # 顶层独立背景组件自动排在最前，防止盖住后续内容
    top_bgs = [b for b in raw_blocks if b.get('type', 'component') == 'component' and _is_bg_key(b.get('key'), b.get('role'))]
    top_rest = [b for b in raw_blocks if not (b.get('type', 'component') == 'component' and _is_bg_key(b.get('key'), b.get('role')))]
    for blk in top_bgs + top_rest:
        _expand_single_item(blk)

    # 支持 spec 顶层额外手动声明 groups
    for g in spec.get('groups') or []:
        groups.append({'name': g['name'], 'memberIds': list(g['memberIds'])})

    return components, groups


def _hydrate_component_payload(comp, schema, page_id):
    """用组件默认 schema + 声明式简写 + patch 拼出完整的 POST /tComponentIns 载荷（未含 layers）。"""
    key = comp['key']
    version = schema['version']
    meta = schema.get('meta') or {}

    attr = copy.deepcopy(schema['attr'])
    attr.update({
        'x': comp['x'],
        'y': comp['y'],
        'w': comp['w'],
        'h': comp['h'],
        'zIndex': comp.get('zIndex', attr.get('zIndex', -1)),
    })

    chart_config = copy.deepcopy(schema['chartConfig'])
    chart_config['title'] = comp['name']
    if meta.get('manageIcon'):
        chart_config['image'] = f"/api/api/download/{meta['manageIcon']}"

    option = copy.deepcopy(schema['option'])
    font_family = comp.get('fontFamily', DEFAULT_FONT)

    # 1) 常用三件套与时间组件的简写映射 + 字体规范自动注入
    if key in ('TextCommon', 'MultilineText'):
        if comp.get('text') is not None:
            option['dataset'] = {'dimensions': ['label'], 'source': [{'label': str(comp['text'])}]}
        if font_family:
            option['fontFamily'] = font_family
        if comp.get('fontSize') is not None:
            option['fontSize'] = comp['fontSize']
        if comp.get('fontColor') is not None:
            option['fontColor'] = comp['fontColor']
        if comp.get('fontWeight') is not None:
            option['fontWeight'] = comp['fontWeight']
        if comp.get('textAlign') is not None:
            option['textAlign'] = comp['textAlign']

    elif key == 'Number':
        if comp.get('value') is not None:
            option['dataset'] = {'dimensions': ['label'], 'source': [{'label': comp['value']}]}
        if font_family:
            option['numberFamily'] = font_family
        if comp.get('fontSize') is not None:
            option['numberSize'] = comp['fontSize']
        if comp.get('fontColor') is not None:
            option['fontColor'] = comp['fontColor']
        if comp.get('fontWeight') is not None:
            option['numberWeight'] = comp['fontWeight']
        if comp.get('textAlign') is not None:
            option['textAlign'] = comp['textAlign']

    elif key == 'DefaultImage':
        if comp.get('url'):
            option['dataset'] = {'dimensions': ['url'], 'source': [{'url': comp['url']}]}
        if comp.get('fit'):
            option['fit'] = comp['fit']
        if comp.get('opacity') is not None:
            option['opacity'] = comp['opacity']

    elif key == 'TimeCommon':
        if font_family:
            for sub_k in ('yearMonthDayOption', 'weekOption', 'dateOption'):
                if isinstance(option.get(sub_k), dict):
                    option[sub_k]['fontFamily'] = font_family
        if comp.get('fontSize') is not None:
            option['timeSize'] = comp['fontSize']
            for sub_k in ('yearMonthDayOption', 'weekOption', 'dateOption'):
                if isinstance(option.get(sub_k), dict):
                    option[sub_k]['fontSize'] = comp['fontSize']
        if comp.get('fontColor') is not None:
            option['timeColor'] = comp['fontColor']
            for sub_k in ('yearMonthDayOption', 'weekOption', 'dateOption'):
                if isinstance(option.get(sub_k), dict):
                    option[sub_k]['textColor'] = comp['fontColor']

    # 2) 图表数据自动写入 option.dataset 并按系列数补齐 option.series
    if comp.get('data'):
        ds = _normalize_chart_data(key, comp['data'])
        option['dataset'] = ds
        dims = ds.get('dimensions') or []
        series_names = dims[1:] if len(dims) > 1 else []
        if key != 'PieCommon' and series_names and isinstance(option.get('series'), list):
            tpl = schema.get('seriesItem') or (option['series'][0] if option['series'] else {'type': 'bar'})
            new_series = []
            for idx, sname in enumerate(series_names):
                s_item = copy.deepcopy(option['series'][idx] if idx < len(option['series']) else tpl)
                s_item['name'] = sname
                new_series.append(s_item)
            option['series'] = new_series
        elif key == 'PieCommon' and isinstance(option.get('series'), list) and option['series']:
            if comp.get('name'):
                option['series'][0]['name'] = comp['name']

    if comp.get('chartTitle') and isinstance(option.get('title'), dict):
        option['title']['show'] = True
        option['title']['text'] = comp['chartTitle']
        if font_family and isinstance(option['title'].get('textStyle'), dict):
            option['title']['textStyle']['fontFamily'] = font_family

    # 3) 用户显式 patch（最高优先级）
    if comp.get('optionPatch'):
        option = deep_merge(option, comp['optionPatch'])

    styles = copy.deepcopy(schema['styles'])
    if comp.get('stylesPatch'):
        styles = deep_merge(styles, comp['stylesPatch'])

    new_attr = copy.deepcopy(schema['newAttr'])
    if comp.get('newAttrPatch'):
        new_attr = deep_merge(new_attr, comp['newAttrPatch'])

    return {
        'id': comp['id'],
        'key': key,
        'version': version,
        'pageId': page_id,
        'attr': json.dumps(attr, ensure_ascii=False),
        'chartConfig': json.dumps(chart_config, ensure_ascii=False),
        'option': json.dumps(option, ensure_ascii=False),
        'styles': json.dumps(styles, ensure_ascii=False),
        'newAttr': json.dumps(new_attr, ensure_ascii=False),
        'event': None,
        'sourceId': str(meta.get('sourceId', '0')),
        'sourceType': 1,
        'componentSource': 'null',
        'isGroup': 0,
        'apiConfig': 'null',
        'commonDataConfig': 'null',
        'dataConnecteConfig': 'null',
        'refreshInterval': '0',
    }


def apply_spec(spec, page_id, token=None, dry_run=False, auto_backup=False,
               backup_out=None, cache_dir=None, refresh_schema=False,
               project_id=None, base_dir=None):
    uploads = []
    local_files = spec_has_local_files(spec)
    if local_files:
        if dry_run:
            print(f'[dry-run] 检测到 {len(local_files)} 个本地图片，实际执行时会先上传到项目素材库', file=sys.stderr)
        elif not project_id:
            sys.exit('spec 中含有 file/bgFile 本地图片，请通过 --project-id 指定项目以完成上传')
        else:
            uploads = _upload_spec_files(spec, token, project_id, base_dir=base_dir)

    components, groups = _expand_spec_to_plan(spec)
    warnings = []

    # 1) 坐标越界与分组粒度校验
    for c in components:
        if c['x'] < 0 or c['y'] < 0 or c['x'] + c['w'] > CANVAS_W or c['y'] + c['h'] > CANVAS_H:
            warnings.append(
                f"组件 {c['name']} ({c['key']}) 坐标 ({c['x']},{c['y']} {c['w']}x{c['h']}) 超出 {CANVAS_W}x{CANVAS_H} 画布范围"
            )
    for g in groups:
        if len(g['memberIds']) > 15:
            warnings.append(f"分组 {g['name']} 成员较多 ({len(g['memberIds'])} 个)，建议拆分避免前端性能负担")

    # 2) 拉取并缓存每个用到的组件默认 schema
    schemas = {}
    list_cache = {}
    for c in components:
        skey = (c['key'], c.get('version'))
        if skey not in schemas:
            schemas[skey] = fetch_component_schema(
                c['key'], version=c.get('version'), token=token,
                refresh=refresh_schema, cache_dir=cache_dir, _list_cache=list_cache,
            )

    # 3) 生成全部载荷
    built = []
    for c in components:
        schema = schemas[(c['key'], c.get('version'))]
        payload = _hydrate_component_payload(c, schema, page_id)
        built.append((c, payload))

    # 4) 演练图层树（在 dry-run 下也验证分组规则）
    base_layers = get_layers(token, page_id) if (token and not dry_run) else []
    sim_layers = copy.deepcopy(base_layers)
    for c, _ in built:
        sim_layers.append(make_layer_item(c['id'], c['key'], c['name'], page_id))
    sim_groups = []
    for g in groups:
        sim_layers, gnode = group_layers(sim_layers, g['memberIds'], g['name'])
        sim_groups.append({'id': gnode['id'], 'name': g['name'], 'memberIds': g['memberIds']})

    manifest = {
        'pageId': page_id,
        'dryRun': dry_run,
        'componentCount': len(built),
        'groupCount': len(sim_groups),
        'uploads': uploads,
        'warnings': warnings,
        'components': [
            {
                'id': c['id'], 'key': c['key'], 'version': payload['version'],
                'name': c['name'], 'role': c['role'],
                'x': c['x'], 'y': c['y'], 'w': c['w'], 'h': c['h'],
            }
            for c, payload in built
        ],
        'groups': sim_groups,
    }

    if dry_run:
        return manifest

    if not token:
        sys.exit('非 --dry-run 执行需要提供令牌（YITU_TOKEN 或 --token-file）')

    # 5) 可选自动备份
    if auto_backup or backup_out:
        manifest['backup'] = backup_page(token, page_id, out_path=backup_out)

    # 6) 逐组件创建，在内存中同步维护 layers（避免每次 GET）
    working_layers = copy.deepcopy(base_layers)
    created_results = []
    for c, payload in built:
        working_layers.append(make_layer_item(c['id'], c['key'], c['name'], page_id))
        payload['layers'] = json.dumps(working_layers, ensure_ascii=False)
        res = req(token, 'POST', '/tComponentIns', payload)
        code = res.get('code') if isinstance(res, dict) else None
        created_results.append({
            'id': c['id'], 'key': c['key'], 'name': c['name'],
            'code': code, 'msg': res.get('msg') if isinstance(res, dict) else str(res),
        })
        if code != 200:
            # 创建失败则回退该节点，避免脏图层污染后续请求
            working_layers.pop()
            warnings.append(f"组件 {c['name']} ({c['id']}) 创建失败: {res}")

    # 7) 语义成组并一次性提交 layers
    applied_groups = []
    for g in sim_groups:
        try:
            working_layers, gnode = group_layers(working_layers, g['memberIds'], g['name'], group_id=g['id'])
            applied_groups.append({'id': gnode['id'], 'name': g['name'], 'memberIds': g['memberIds']})
        except ValueError as e:
            warnings.append(f"分组 {g['name']} 跳过: {e}")

    sync_res = req(token, 'PUT', '/projectManage/pageManage/page', {
        'id': page_id,
        'layers': json.dumps(working_layers, ensure_ascii=False),
    })
    manifest['results'] = created_results
    manifest['groups'] = applied_groups
    manifest['syncLayers'] = {'code': sync_res.get('code'), 'msg': sync_res.get('msg')}
    return manifest


# ---------------------------------------------------------------------------
# CLI 入口
# ---------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(description='Yitu 低代码平台接口客户端 CLI')
    ap.add_argument('--token-file', help='令牌文件路径')
    ap.add_argument('--cache-dir', help='组件 schema 缓存目录（默认用户本地缓存目录）')
    sub = ap.add_subparsers(dest='cmd', required=True)

    # 查询 / 解析
    sub.add_parser('menu', help='组件分类树')

    p = sub.add_parser('projects', help='项目列表（可按名称/空间过滤，按更新时间倒序）')
    p.add_argument('--name', help='项目名模糊搜索')
    p.add_argument('--workspace-id')
    p.add_argument('--mine', action='store_true', help='只看令牌用户最近编辑过的项目')

    p = sub.add_parser('pages', help='某项目下的页面列表')
    p.add_argument('--project-id', required=True)

    p = sub.add_parser('resolve', help='自动解析 projectId / pageId（推荐先跑这个）')
    p.add_argument('--project', help='项目名（不传则用"令牌用户最近编辑的项目"）')
    p.add_argument('--page', help='页面名（不传则用最近修改的普通页）')
    p.add_argument('--workspace-id')

    p = sub.add_parser('list', help='某子分类下的组件版本列表')
    p.add_argument('--manage-id', required=True)

    p = sub.add_parser('get-page', help='页面数据(含 layers/componentList)')
    p.add_argument('--page-id', required=True)

    p = sub.add_parser('inspect-layers', help='树形查看页面图层、分组结构与组件坐标')
    p.add_argument('--page-id', required=True)

    # Schema 自动提取与缓存
    p = sub.add_parser('fetch-schema', help='自动下载组件 JS 并提取真实默认配置（带本地缓存）')
    p.add_argument('--key', help='组件 manageKey，如 BarCommon / Number / DefaultImage')
    p.add_argument('--version', help='组件版本（不传时优先查接口或内置索引）')
    p.add_argument('--common', action='store_true', help='批量预热 8 个核心常用组件 schema')
    p.add_argument('--refresh', action='store_true', help='忽略本地缓存，重新下载提取')
    p.add_argument('--summary', action='store_true', help='只输出精简摘要（省上下文）')
    p.add_argument('--out', help='将提取结果保存到指定 JSON 文件')

    # 备份与回滚
    p = sub.add_parser('backup', help='备份页面完整数据到本地 JSON 快照')
    p.add_argument('--page-id', required=True)
    p.add_argument('--out', help='输出文件路径（默认 yitu_backup_<pageId>_<ts>.json）')

    p = sub.add_parser('restore', help='从本地快照回滚页面组件与图层树')
    p.add_argument('--page-id', required=True)
    p.add_argument('--file', required=True, help='backup 生成的快照文件路径')
    p.add_argument('--dry-run', action='store_true', help='仅预览增删改差异，不实际写入')

    # 图层编组与同步
    p = sub.add_parser('group', help='按语义将同层组件组合成一个分组并提交 layers')
    p.add_argument('--page-id', required=True)
    p.add_argument('--name', required=True, help='语义分组名，如 指标块-总营收')
    p.add_argument('--ids', nargs='+', required=True, help='成员图层 id 列表（至少 2 个）')

    p = sub.add_parser('ungroup', help='解除指定分组（把 children 还原回原位置）')
    p.add_argument('--page-id', required=True)
    p.add_argument('--group-id', required=True, help='分组 id（支持带或不带 group_ 前缀）')

    p = sub.add_parser('sync-layers', help='整树提交 layers JSON 文件')
    p.add_argument('--page-id', required=True)
    p.add_argument('--layers-file', required=True)

    # 声明式批量构建
    p = sub.add_parser('apply', help='按声明式 JSON 规格批量创建组件、套用字体/层级规范并自动语义成组')
    p.add_argument('--page-id', required=True)
    p.add_argument('--spec', required=True, help='声明式布局 JSON 文件路径')
    p.add_argument('--project-id', help='spec 含本地图片（file/bgFile）时必填，用于上传素材')
    p.add_argument('--dry-run', action='store_true', help='校验配置、预览坐标/图层/分组，不写入服务端')
    p.add_argument('--auto-backup', action='store_true', help='写入前自动保存当前页面快照')
    p.add_argument('--backup-out', help='指定自动备份文件路径')
    p.add_argument('--refresh-schema', action='store_true', help='强制刷新组件默认 schema 缓存')

    # 图片/素材上传
    p = sub.add_parser('upload-image', help='上传图片到项目素材库，返回 /api/api/download/<id> 地址')
    p.add_argument('--project-id', required=True, help='项目 id（resolve 结果中的 projectId）')
    p.add_argument('--file', required=True, help='本地图片路径')
    p.add_argument('--name', help='上传后的文件名（默认取本地文件名）')

    # 原子读写命令（向后兼容）
    p = sub.add_parser('create', help='创建单个组件实例; payload JSON 文件')
    p.add_argument('--payload', required=True)
    p.add_argument('--page-id', required=True, help='用于自动补全 layers')

    p = sub.add_parser('update', help='批量更新; payload 为实例数组 JSON 文件')
    p.add_argument('--payload', required=True)

    p = sub.add_parser('delete', help='批量删除实例（递归清理分组内图层）')
    p.add_argument('--ids', nargs='+', required=True)
    p.add_argument('--page-id', required=True)

    p = sub.add_parser('dynamic-create', help='创建动态页/弹窗')
    p.add_argument('--component-id', required=True, help='状态面板实例 id')
    p.add_argument('--parent-page-id', required=True, help='主页面 id')
    p.add_argument('--name', required=True)

    p = sub.add_parser('dynamic-copy', help='复制动态页/弹窗')
    p.add_argument('--id', required=True, help='源动态页 id')

    p = sub.add_parser('rename-page', help='重命名普通页或动态页')
    p.add_argument('--id', required=True)
    p.add_argument('--name', required=True)

    p = sub.add_parser('events', help='查询组件页面事件')
    p.add_argument('--page-id', required=True)
    p.add_argument('--component-id', required=True)

    p = sub.add_parser('event-add', help='添加页面事件; event 为内层事件对象 JSON 文件')
    p.add_argument('--page-id', required=True)
    p.add_argument('--component-id', required=True)
    p.add_argument('--event', required=True)

    args = ap.parse_args()

    # 不强制需要令牌的命令
    if args.cmd == 'fetch-schema':
        token = get_token(args, required=False)
        if args.common:
            list_cache = {}
            out = []
            for k in CORE_SCHEMA_KEYS:
                s = fetch_component_schema(k, token=token, refresh=args.refresh,
                                           cache_dir=args.cache_dir, _list_cache=list_cache)
                out.append(summarize_schema(s))
            print(json.dumps(out, ensure_ascii=False, indent=2))
            return
        if not args.key:
            sys.exit('请指定 --key <manageKey> 或 --common')
        s = fetch_component_schema(args.key, version=args.version, token=token,
                                   refresh=args.refresh, cache_dir=args.cache_dir)
        if args.out:
            with open(args.out, 'w', encoding='utf-8') as f:
                json.dump(s, f, ensure_ascii=False, indent=2)
        output = summarize_schema(s) if args.summary else s
        print(json.dumps(output, ensure_ascii=False, indent=2))
        return

    if args.cmd == 'apply':
        token = get_token(args, required=not args.dry_run)
        spec = json.load(open(args.spec, encoding='utf-8'))
        res = apply_spec(
            spec, page_id=args.page_id, token=token, dry_run=args.dry_run,
            auto_backup=args.auto_backup, backup_out=args.backup_out,
            cache_dir=args.cache_dir, refresh_schema=args.refresh_schema,
            project_id=args.project_id, base_dir=os.path.dirname(os.path.abspath(args.spec)),
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return

    # 其余命令均需要令牌
    token = get_token(args, required=True)

    if args.cmd == 'upload-image':
        res = upload_project_image(token, args.file, args.project_id, filename=args.name)
        print(json.dumps(res, ensure_ascii=False, indent=1))

    elif args.cmd == 'projects':
        uid = token_claims(token).get('id') if args.mine else None
        for p in list_projects(token, name=args.name, workspace_id=args.workspace_id, user_id=uid):
            print(p['id'], '|', p.get('projectName'), '| ws', p.get('workspaceId'), '| upd', p.get('updateTime'))

    elif args.cmd == 'pages':
        for p in get_pages(token, args.project_id):
            print(p['id'], '|', p.get('pageName'), '| type', p.get('pageType'),
                  '|', p.get('masterType'), '| sort', p.get('sort'), '| upd', p.get('updateTime'))

    elif args.cmd == 'resolve':
        print(json.dumps(resolve_target(token, args.project, args.page, args.workspace_id),
                         ensure_ascii=False, indent=1))

    elif args.cmd == 'menu':
        d = req(token, 'GET', '/manage/menuManageTreeWeb?manageLabel=0')
        for cat in d.get('data', []):
            print(cat['manageId'], cat['manageCategory'])
            for c in cat.get('childMenu') or []:
                print('   ', c['manageId'], c['manageCategory'])

    elif args.cmd == 'list':
        d = req(token, 'POST', '/manageVersion/list', {
            'manageId': args.manage_id, 'manageStatus': 1,
            'manageName': '', 'orderByClause': 'manage_sort desc'})
        for r in d.get('data', []):
            v = r.get('manageVersion') or {}
            print(f"{r['id']} {r['manageKey']} v{v.get('versionNumber')} "
                  f"{r['manageName']} icon={r.get('manageIcon')} verId={v.get('id')}")

    elif args.cmd == 'get-page':
        d = req(token, 'GET', f"/projectManage/pageManage/page/{args.page_id}")
        print(json.dumps(d, ensure_ascii=False, indent=1))

    elif args.cmd == 'inspect-layers':
        data = get_page_data(token, args.page_id)
        comp_map = {c['id']: c for c in (data.get('componentList') or [])}
        print(f"页面: {data.get('pageName')} (id={args.page_id}, 组件={len(comp_map)}, 图层节点={count_layers(data.get('layers'))})")
        print(format_layer_tree(data.get('layers'), comp_map))

    elif args.cmd == 'backup':
        print(json.dumps(backup_page(token, args.page_id, out_path=args.out),
                         ensure_ascii=False, indent=2))

    elif args.cmd == 'restore':
        print(json.dumps(restore_page(token, args.page_id, args.file, dry_run=args.dry_run),
                         ensure_ascii=False, indent=2))

    elif args.cmd == 'group':
        layers = get_layers(token, args.page_id)
        new_layers, gnode = group_layers(layers, args.ids, args.name)
        res = req(token, 'PUT', '/projectManage/pageManage/page', {
            'id': args.page_id,
            'layers': json.dumps(new_layers, ensure_ascii=False),
        })
        print(json.dumps({'groupId': gnode['id'], 'name': gnode['name'],
                          'memberCount': len(gnode['children']), 'response': res}, ensure_ascii=False))

    elif args.cmd == 'ungroup':
        layers = get_layers(token, args.page_id)
        new_layers = ungroup_layer(layers, args.group_id)
        res = req(token, 'PUT', '/projectManage/pageManage/page', {
            'id': args.page_id,
            'layers': json.dumps(new_layers, ensure_ascii=False),
        })
        print(json.dumps({'ungrouped': args.group_id, 'response': res}, ensure_ascii=False))

    elif args.cmd == 'sync-layers':
        layers = json.load(open(args.layers_file, encoding='utf-8'))
        res = req(token, 'PUT', '/projectManage/pageManage/page', {
            'id': args.page_id,
            'layers': json.dumps(layers, ensure_ascii=False),
        })
        print(json.dumps(res, ensure_ascii=False))

    elif args.cmd == 'create':
        payload = json.load(open(args.payload, encoding='utf-8'))
        payload.setdefault('id', gen_id())
        payload.setdefault('pageId', args.page_id)
        layers = get_layers(token, args.page_id)
        title = (json.loads(payload['chartConfig']).get('title', payload['key'])
                 if isinstance(payload.get('chartConfig'), str) else payload['key'])
        layers.append(make_layer_item(payload['id'], payload['key'], title, args.page_id))
        payload['layers'] = json.dumps(layers, ensure_ascii=False)
        print(json.dumps(req(token, 'POST', '/tComponentIns', payload), ensure_ascii=False))

    elif args.cmd == 'update':
        payload = json.load(open(args.payload, encoding='utf-8'))
        print(json.dumps(req(token, 'PUT', '/tComponentIns/batchUpdate', payload), ensure_ascii=False))

    elif args.cmd == 'delete':
        layers = get_layers(token, args.page_id)
        new_layers, removed = remove_layer_ids(layers, set(args.ids), prune_empty_groups=True)
        body = {'ids': args.ids, 'pageId': args.page_id,
                'layers': json.dumps(new_layers, ensure_ascii=False)}
        res = req(token, 'DELETE', '/tComponentIns/batchDelete', body)
        print(json.dumps({'removedLayers': removed, 'response': res}, ensure_ascii=False))

    elif args.cmd == 'dynamic-create':
        body = {'componentInsId': args.component_id,
                'parentId': args.parent_page_id, 'pageName': args.name}
        print(json.dumps(req(token, 'POST', '/projectManage/pageManage/dynamicPage', body), ensure_ascii=False))

    elif args.cmd == 'dynamic-copy':
        print(json.dumps(req(token, 'POST', f"/projectManage/pageManage/dynamicPage/copy?id={args.id}"), ensure_ascii=False))

    elif args.cmd == 'rename-page':
        body = {'id': args.id, 'pageName': args.name}
        print(json.dumps(req(token, 'PUT', '/projectManage/pageManage/page', body), ensure_ascii=False))

    elif args.cmd == 'events':
        body = {'pageId': args.page_id, 'componentId': args.component_id}
        print(json.dumps(req(token, 'POST', '/pageEvent/getByQuery', body), ensure_ascii=False, indent=1))

    elif args.cmd == 'event-add':
        event = json.load(open(args.event, encoding='utf-8'))
        body = {'pageId': args.page_id, 'componentId': args.component_id,
                'eventType': '0', 'belongId': '',
                'event': json.dumps(event, ensure_ascii=False)}
        print(json.dumps(req(token, 'POST', '/pageEvent/add', body), ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
