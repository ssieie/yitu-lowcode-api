#!/usr/bin/env python3
"""Yitu 低代码平台接口客户端 CLI。

用法:
  set YITU_TOKEN="Bearer eyJ..."  (或 --token-file <path>)
  python yitu_api.py resolve                          # 自动拿 projectId / pageId
  python yitu_api.py resolve --project 测试 --page 页面2
  python yitu_api.py projects --mine
  python yitu_api.py pages --project-id <pid>
  python yitu_api.py menu
  python yitu_api.py list --manage-id D001014001
  python yitu_api.py get-page --page-id 2062464478131310594
  python yitu_api.py create --payload create.json
  python yitu_api.py update --payload update.json
  python yitu_api.py delete --ids id1 id2 --page-id <pid> --layers-file layers.json

注意: 本环境网关拦截 Python urllib，统一走 curl；令牌由用户提供，不要自行抓取。
"""
import argparse
import json
import os
import random
import string
import subprocess
import sys
import tempfile

BASE = 'http://23.210.227.34:23343'
API = BASE + '/api/api'


def get_token(args):
    tok = os.environ.get('YITU_TOKEN')
    if args.token_file:
        tok = open(args.token_file, encoding='utf-8').read().strip()
    if not tok:
        sys.exit('缺少令牌: 设置 YITU_TOKEN 环境变量或传 --token-file')
    if not tok.startswith('Bearer '):
        tok = 'Bearer ' + tok
    return tok


def req(token, method, path, body=None):
    cmd = ['curl', '-sS', '--max-time', '60', '-X', method,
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
        out = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8').stdout
    finally:
        if tmp:
            os.unlink(tmp.name)
    try:
        return json.loads(out)
    except json.JSONDecodeError:
        return {'raw': out}


def gen_id(n=14):
    return ''.join(random.choices(string.ascii_lowercase + string.digits, k=n))


def token_claims(token):
    """解出 JWT payload（不校验签名），用于拿 userId。"""
    import base64
    try:
        payload = token.split()[1].split('.')[1]
        payload += '=' * (-len(payload) % 4)
        return json.loads(base64.urlsafe_b64decode(payload))
    except Exception:
        return {}


def list_projects(token, name=None, workspace_id=None, user_id=None, max_pages=5, page_size=20):
    """项目列表；分页抓取（服务端每次固定返回 20 条），按 updateTime 倒序返回。"""
    from urllib.parse import quote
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
        # 优先在"我编辑过的项目"里找同名项目，避免命中他人同名项目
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
        if not cands:  # 退化：最近被任何人编辑的项目
            cands = list_projects(token, max_pages=1)

    if not cands:
        sys.exit('未能解析到项目：请确认令牌有效，或用 --project 指定项目名')

    # 逐个项目尝试：必须含普通内容页（PGOD）才算有效目标
    project = chosen = None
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
            continue  # 该项目没有指定页面，换下一个候选
        project, pages_of_project, chosen = p, pages, (cand_page or max(normal, key=lambda x: x.get('updateTime') or ''))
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


def get_layers(token, page_id):
    d = req(token, 'GET', f'/projectManage/pageManage/page/{page_id}')
    return d['data'].get('layers') or []


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--token-file', help='令牌文件路径')
    sub = ap.add_subparsers(dest='cmd', required=True)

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

    p = sub.add_parser('create', help='创建组件实例; payload JSON 文件')
    p.add_argument('--payload', required=True)
    p.add_argument('--page-id', required=True, help='用于自动补全 layers')

    p = sub.add_parser('update', help='批量更新; payload 为实例数组 JSON 文件')
    p.add_argument('--payload', required=True)

    p = sub.add_parser('delete', help='批量删除实例')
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
    token = get_token(args)

    if args.cmd == 'projects':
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

    elif args.cmd == 'create':
        payload = json.load(open(args.payload, encoding='utf-8'))
        payload.setdefault('id', gen_id())
        payload.setdefault('pageId', args.page_id)
        layers = get_layers(token, args.page_id)
        layers.append({
            'name': json.loads(payload['chartConfig']).get('title', payload['key'])
            if isinstance(payload.get('chartConfig'), str) else payload['key'],
            'id': payload['id'], 'hide': False, 'lock': False, 'lockSize': False,
            'freeze': False, 'key': payload['key'], 'isGroup': False,
            'defaultHidden': False, 'pageId': args.page_id, 'hideUninstall': True})
        payload['layers'] = json.dumps(layers, ensure_ascii=False)
        print(json.dumps(req(token, 'POST', '/tComponentIns', payload), ensure_ascii=False))

    elif args.cmd == 'update':
        payload = json.load(open(args.payload, encoding='utf-8'))
        print(json.dumps(req(token, 'PUT', '/tComponentIns/batchUpdate', payload), ensure_ascii=False))

    elif args.cmd == 'delete':
        layers = [l for l in get_layers(token, args.page_id) if l['id'] not in args.ids]
        body = {'ids': args.ids, 'pageId': args.page_id,
                'layers': json.dumps(layers, ensure_ascii=False)}
        print(json.dumps(req(token, 'DELETE', '/tComponentIns/batchDelete', body), ensure_ascii=False))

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
