# -*- coding: utf-8 -*-
"""Read-only DAG inspection. Only the batch worker can run motion trials."""
import collections
import hashlib
import json
import math
import re
from maya import cmds as c

NAME = re.compile(r'ctrl|ctl(?:_|$)|(?:^|_)con(?:_|$)|control|(?:^|_)(?:fk|ik)[A-Z]', re.I)
SET = re.compile(r'control|ctrl|(?:^|_)ctl|animator|animationSet', re.I)
AXES = [a+b for a in ('translate','rotate') for b in 'XYZ']
ROLES = [('spine',r'spine|waist|chest|torso'),('body',r'cog|body|pelvis|root'),
         ('arm',r'forearm|arm|elbow|shoulder'),('hand',r'hand|wrist'),
         ('leg',r'leg|knee|hip'),('foot',r'foot|ankle|toe'),('head',r'head|neck'),
         ('finger',r'thumb|finger|index|pinky|ring|middle'),('face',r'brow|lip|lid|eye|jaw')]

def leaf(path):
    return path.rsplit('|',1)[-1].rsplit(':',1)[-1]

def namespace(path):
    return path.rsplit('|',1)[-1].rpartition(':')[0]

def top(path):
    return '|'+path.split('|')[1]

def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()[:20]

def relative(path,root):
    return '|'.join(leaf(part) for part in path[len(root):].split('|') if part)

def members(sets):
    result, seen = set(), set()
    todo = list(sets)
    while todo:
        item = todo.pop()
        if item in seen:
            continue
        seen.add(item)
        for x in c.sets(item,q=True) or []:
            if '.' in x:
                continue
            if c.nodeType(x)=='objectSet':
                todo.append(x)
            else:
                result.add(x)
    return set(c.ls(sorted(result),long=True,type='transform') or []) if result else set()

def discover(sets=(), roots=()):
    """Partition by DAG root and namespace. Names only suggest roles."""
    named_sets = [s for s in c.ls(type='objectSet') or []
                  if c.nodeType(s)=='objectSet' and SET.search(leaf(s))]
    for s in sets:
        if not c.objExists(s) or c.nodeType(s)!='objectSet':
            raise ValueError('Not an objectSet: '+s)
    for root in roots:
        if not root.startswith('|') or not c.objExists(root):
            raise ValueError('Use an existing absolute DAG root: '+root)
    def group(path):
        if roots:
            hits = [r for r in roots if path==r or path.startswith(r+'|')]
            return max(hits,key=len) if hits else None
        return top(path)
    declared = members(sets or named_sets)
    shapes = c.ls(type=['nurbsCurve','bezierCurve'],long=True,noIntermediate=True) or []
    drawn = {s.rsplit('|',1)[0] for s in shapes}
    locators = {s.rsplit('|',1)[0] for s in c.ls(type='locator',long=True) or []}
    named = {p for p in c.ls(type='transform',long=True) or [] if NAME.search(leaf(p))}
    # Name matches alone often refer to technical offsets and solver helpers.
    named = {p for p in named if p in declared or p in drawn or p in locators
             or c.keyframe(p,q=True,keyframeCount=True)}
    drawn.update(named & locators)
    bins = collections.defaultdict(dict)
    for path in sorted(declared if sets else declared|drawn|named):
        root = group(path)
        if not root or c.nodeType(path)!='transform':
            continue
        attrs = sorted(c.listAttr(path,keyable=True,unlocked=True) or [])
        if not attrs and path not in declared:
            continue
        evidence = [k for k,bag in [('set',declared),('shape',drawn),('name',named)] if path in bag]
        if evidence==['shape'] and not any(a in attrs for a in AXES) and not c.listAttr(path,userDefined=True,keyable=True):
            continue
        key = (root,namespace(path))
        label = leaf(path)
        role = next((r for r,pat in ROLES if re.search(pat,label,re.I)),None)
        custom = sorted(set(c.listAttr(path,userDefined=True) or []) & set(attrs))
        incoming = c.listConnections(path,s=True,d=False,p=True,c=True,scn=False) or []
        inputs = {a.split('.',1)[1]:b for a,b in zip(incoming[::2],incoming[1::2]) if '.' in a}
        bins[key][path] = dict(evidence=evidence,hint=role,attrs=attrs,custom=custom,inputs=inputs)
    joints = c.ls(type='joint',long=True) or []
    result = {}
    for (root,ns),nodes in sorted(bins.items()):
        ident = root+'@'+ns
        same = [j for j in joints if namespace(j)==ns]
        landmarks = [j for j in same if group(j)==root]
        # Some rigs place the deform skeleton alongside the controls.
        if not roots and not sets and sum(1 for r,n in bins if n==ns)==1:
            landmarks = same
        layout = sorted((relative(p,root),v['attrs'],v['custom']) for p,v in nodes.items())
        result[ident] = dict(root=root,namespace=ns,controls=nodes,joints=sorted(landmarks),
                             layout=digest(layout))
    return result

def summary(rigs):
    return [dict(id=k,candidates=len(v['controls']),joints=len(v['joints']),
                 inSet=sum('set' in row['evidence'] for row in v['controls'].values()),
                 nameOnly=sum(row['evidence']==['name'] for row in v['controls'].values()),
                 layout=v['layout']) for k,v in rigs.items()]

def resolve(nodes,token):
    matches = [p for p in nodes if p==token or leaf(p)==token or p.split('|')[-1]==token]
    if len(matches)!=1:
        raise ValueError('Expected one match for %s, got %s. Specify full path.'%(token,len(matches)))
    return matches[0]

def _read_markers(paths):
    return [c.xform(p,q=True,worldSpace=True,matrix=True) for p in paths]

def _trial(plug,paths):
    if c.getAttr(plug,lock=True) or not c.getAttr(plug,settable=True) or c.listConnections(plug,s=True,d=False):
        return dict(status='driven_or_locked')
    old = c.getAttr(plug)
    attr = plug.rsplit('.',1)[1]
    node = plug.rsplit('.',1)[0]
    step = 2.0 if attr.startswith('rotate') else 0.1
    low = c.attributeQuery(attr,node=node,minimum=True)[0] if c.attributeQuery(attr,node=node,minExists=True) else -float('inf')
    high = c.attributeQuery(attr,node=node,maximum=True)[0] if c.attributeQuery(attr,node=node,maxExists=True) else float('inf')
    if old+step>high:
        step = -step
    if not low<=old+step<=high:
        return dict(status='limited')
    before = _read_markers(paths)
    try:
        c.setAttr(plug,old+step)
        after = _read_markers(paths)
    finally:
        c.setAttr(plug,old)
    restored = _read_markers(paths)
    if abs(c.getAttr(plug)-old)>1e-7 or any(abs(a-b)>1e-5 for u,v in zip(before,restored) for a,b in zip(u,v)):
        raise RuntimeError('Restoration mismatch: '+plug)
    moved = []
    for p,a,b in zip(paths,before,after):
        vec = [b[i]-a[i] for i in (12,13,14)]
        dist = math.sqrt(sum(x*x for x in vec))
        basis = max(abs(x-y) for x,y in zip(a[:12],b[:12]))
        if max(dist,basis)>1e-6:
            moved.append([p,round(dist,6),[round(x,6) for x in vec],round(basis,6)])
    moved.sort(key=lambda row:(-row[1],-row[3],row[0]))
    return dict(status='observed' if moved else 'no_observed_change',step=step,moved=moved)

def probe(rig,plugs=(),limit=6,markers=()):
    if not c.about(batch=True):
        raise RuntimeError('Use the isolated mayapy worker')
    controls = rig['controls']
    paths = [resolve(rig['joints']+list(controls),x) for x in markers] if markers else rig['joints']
    if not paths:
        raise ValueError('No joints in scope. Give explicit --marker controls.')
    tasks = []
    for item in plugs:
        name,attr = item.rsplit('.',1)
        p = resolve(controls,name)
        if attr not in AXES or attr not in controls[p]['attrs']:
            raise ValueError('Need an unlocked keyable translate or rotate axis: '+item)
        tasks.append(p+'.'+attr)
    if not tasks:
        ranked = sorted(controls,key=lambda p:(controls[p]['hint'] not in ('spine','arm','body','leg'),
                        'set' not in controls[p]['evidence'], -len(controls[p]['evidence']),p))
        for p in ranked:
            row = controls[p]
            if 'set' not in row['evidence'] and row['evidence']!=['shape','name']:
                continue
            for attr in AXES:
                if attr in row['attrs'] and attr not in row['inputs']:
                    tasks.append(p+'.'+attr)
                    break
            if len(tasks)>=limit:
                break
    if len(tasks)>limit or not 1<=limit<=128:
        raise ValueError('Check --limit (1..128)')
    if not tasks:
        raise ValueError('No eligible plugs. Choose explicit --plug and --marker if needed.')
    return {p:_trial(p,paths) for p in tasks}

def short_trials(trials):
    return [[p.split('|')[-1],v['status'],len(v.get('moved',[])),
             [leaf(x[0]) for x in v.get('moved',[])[:2]]] for p,v in list(trials.items())[:6]]


def audit(nodes):
    """Count timed channels without pulling any key values across the bridge."""
    counts = collections.Counter()
    empty = 0
    examples = {}
    for path in sorted(nodes):
        keyed = False
        for attr in c.listAttr(path, keyable=True) or []:
            plug = path + '.' + attr
            times = tuple(c.keyframe(plug, q=True, timeChange=True) or [])
            if times:
                counts[times] += 1
                examples.setdefault(times, plug)
                keyed = True
        if not keyed:
            empty += 1
    grid, aligned = counts.most_common(1)[0] if counts else ((), 0)
    channels = sum(counts.values())
    return dict(candidates=len(nodes), unkeyed=empty, channels=channels, poses=len(grid),
                span=[min(grid), max(grid)] if grid else [], offGrid=channels-aligned,
                examples=[examples[t] for t in counts if t != grid][:3])


def choose(rigs, group):
    if group is None and len(rigs) == 1:
        group = next(iter(rigs))
    if group not in rigs:
        raise ValueError('Specify group from maya_rig_scan: ' + repr(list(rigs)[:6]))
    return group, rigs[group]


def save_report(data):
    import tempfile
    with tempfile.NamedTemporaryFile(mode='w', prefix='maya-rig-', suffix='.json', delete=False) as f:
        json.dump(data, f, separators=(',', ':'), allow_nan=False)
        return f.name


def scan(args):
    rigs = discover(args.get('sets', []), args.get('roots', []))
    op = args.get('op', 'list')
    start = args.get('start', 0)
    if start < 0:
        raise ValueError('start must be non-negative')
    if op == 'list':
        result = dict(groups=len(rigs), page=summary(rigs)[start:start+8])
    else:
        group, rig = choose(rigs, args.get('group'))
        rows = rig['controls']
        result = dict(group=group, layout=rig['layout'])
        if op == 'audit':
            result.update(audit(rows))
        elif op == 'find':
            term = args['name'].lower()
            hits = [p for p in rows if term in leaf(p).lower()]
            result.update(count=len(hits), page=[p.split('|')[-1] for p in hits[start:start+8]])
        elif op == 'detail':
            path = resolve(rows, args['name'])
            result.update(path=path, control=rows[path])
        else:
            raise ValueError('Unknown scan operation')
    if args.get('save'):
        result['reportPath'] = save_report(dict(rigs=rigs, summary=result))
    return result


def isolated(args):
    import maya.standalone as app
    app.initialize(name='python')
    try:
        c.file(args['scene'], open=True, force=True, executeScriptNodes=False)
        c.currentTime(args.get('frame', 1))
        rigs = discover(args.get('sets', []), args.get('roots', []))
        group, rig = choose(rigs, args.get('group'))
        trials = probe(rig, args.get('plugs', []), args.get('limit', 6), args.get('markers', []))
        refs = sorted(set(c.file(q=True, reference=True, withoutCopyNumber=True) or []))
        data = dict(group=group, layout=rig['layout'], frame=c.currentTime(q=True),
                    tried=len(trials), sample=short_trials(trials),
                    reportPath=save_report(dict(request=args, trials=trials, rig=rig)))
        return dict(data=data, refs=refs)
    finally:
        app.uninitialize()


def main(args):
    print('MAYA_RESULT=' + json.dumps(scan(args), separators=(',', ':'), allow_nan=False))


if __name__ == '__main__':
    import sys
    job = json.loads(sys.argv[1])
    print('MAYA_RESULT=' + json.dumps(isolated(job), separators=(',', ':'), allow_nan=False))

