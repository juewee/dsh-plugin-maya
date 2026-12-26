"""Local Maya helpers. Keep large results in Maya or on disk."""
from __future__ import print_function
import json
import math
import os
import re
import tempfile
import maya.cmds as cmds


def summary(args):
    roots = cmds.ls(assemblies=True) or []
    return dict(file=cmds.file(q=True, sn=True), modified=cmds.file(q=True, modified=True),
                roots=roots[:20], rootCount=len(roots),
                counts={t: len(cmds.ls(type=t) or []) for t in
                        ('transform', 'mesh', 'camera', 'animCurve', 'blendShape', 'skinCluster')},
                renderCameras=[c for c in cmds.ls(type='camera') if cmds.getAttr(c+'.renderable')][:20],
                time=cmds.currentTime(q=True), unit=cmds.currentUnit(q=True, time=True),
                playback=[cmds.playbackOptions(q=True, min=True), cmds.playbackOptions(q=True, max=True)])


def inspect_node(args):
    matches = cmds.ls(args['node'], long=True, objectsOnly=True) or []
    if len(matches) != 1:
        raise ValueError('Provide one unambiguous node path')
    n = matches[0]
    shapes = cmds.listRelatives(n, shapes=True, noIntermediate=True, fullPath=True) or []
    meshes = [s for s in shapes or [n] if cmds.nodeType(s) == 'mesh']
    history = cmds.listHistory(n) or []
    return dict(node=n, type=cmds.nodeType(n), shapes=shapes[:12],
                vertices=sum(cmds.polyEvaluate(m, vertex=True) for m in meshes),
                faces=sum(cmds.polyEvaluate(m, face=True) for m in meshes),
                deformers=(cmds.ls(history, type='geometryFilter') or [])[:20] if history else [],
                shadingGroups=sorted(set(g for m in meshes for g in
                                         (cmds.listConnections(m, type='shadingEngine') or [])))[:15],
                inputs=(cmds.listConnections(n, source=True, destination=False, plugs=True) or [])[:20])


def animation(args, loop):
    start, end = args['start'], args['end']
    if not 2 <= end-start <= 10000:
        raise ValueError('Use a span of 2 to 10000 frames')
    tol = args.get('tolerance', 0.001)
    if tol < 0:
        raise ValueError('Negative tolerance')
    rows = []
    for plug in args['channels']:
        def sample(t):
            v = cmds.getAttr(plug, time=t)
            if not isinstance(v, (int, float)) or not math.isfinite(v):
                raise ValueError('Expected finite scalar: '+plug)
            return v
        if loop:
            a, b = sample(start), sample(end)
            dt = 0.01
            velocity = ((sample(start+dt)-a) - (b-sample(end-dt)))/dt
            rows.append(dict(channel=plug, delta=b-a, velocityDelta=velocity,
                             closed=abs(b-a) <= tol, smooth=abs(velocity) <= tol))
        else:
            values = [sample(t) for t in range(start, end+1)]
            rows.append(dict(channel=plug, low=min(values), high=max(values),
                             peakStep=max(abs(x-y) for x, y in zip(values, values[1:])),
                             keys=cmds.keyframe(plug, q=True, time=(start,end), keyframeCount=True) or 0))
    return rows


def check_sequence_files(node, values):
    """Check a fixed numbered pattern, without reading image content."""
    path = cmds.getAttr(node + '.fileTextureName', expandEnvironmentVariables=True)
    if cmds.listConnections(node + '.fileTextureName', source=True, destination=False):
        return dict(status='drivenPath')
    if not path or not os.path.isabs(path):
        return dict(status='unsupportedPath')
    match = re.match(r'^(.*?)([0-9]+)(\.[^.]+)$', os.path.basename(path))
    if not match or '<' in path or any(v < 0 for v in values):
        return dict(status='unsupportedPattern')
    prefix, digits, suffix = match.groups()
    # One directory read even when the same sequence loops many times.
    directory = os.path.dirname(path)
    wanted = {os.path.normcase(prefix + str(v).zfill(len(digits)) + suffix): v
              for v in set(values)}
    try:
        with os.scandir(directory) as entries:
            for entry in entries:
                key = os.path.normcase(entry.name)
                if key in wanted and entry.is_file():
                    del wanted[key]
                if not wanted:
                    break
    except OSError:
        return dict(status='unavailable')
    missing = sorted(wanted.values())
    return dict(status='missing' if missing else 'present',
                missingCount=len(missing), missing=missing)


def sequence_audit(args):
    start, end = args['start'], args['end']
    if not 1 <= end - start <= 9999:
        raise ValueError('Expected 2 to 10000 frames')
    cycle = args.get('cycle')
    if cycle and cycle[0] >= cycle[1]:
        raise ValueError('Expected cycle [first,last] with first < last')
    nodes = args.get('nodes')
    if nodes is None:
        nodes = sorted(n for n in cmds.ls(type='file') or []
                       if cmds.getAttr(n + '.useFrameExtension'))
        if len(nodes) > 8:
            raise ValueError('More than 8 sequences. Pass explicit nodes in groups of up to 8.')
    rows, details = [], {}
    for node in nodes:
        if not cmds.objExists(node) or cmds.nodeType(node) != 'file':
            raise ValueError('Expected a file texture node: ' + node)
        if not cmds.getAttr(node + '.useFrameExtension'):
            rows.append(dict(node=node, status='disabled'))
            continue
        values = [cmds.getAttr(node + '.frameExtension', time=t) +
                  cmds.getAttr(node + '.frameOffset', time=t) for t in range(start, end + 1)]
        issues = []
        wraps = 0
        for t, (a, b) in enumerate(zip(values, values[1:]), start + 1):
            if cycle and a == cycle[1] and b == cycle[0]:
                wraps += 1
            elif b != a + 1:
                issues.append([t, a, b])
        outside = sum(not cycle[0] <= n <= cycle[1] for n in values) if cycle else 0
        row = dict(node=node, first=values[0], last=values[-1], wraps=wraps,
                   holds=sum(a == b for _, a, b in issues), jumps=sum(a != b for _, a, b in issues),
                   examples=issues[:3], outside=outside)
        missing = []
        if args.get('checkFiles'):
            row['files'] = check_sequence_files(node, values)
            missing = row['files'].pop('missing', [])
            if missing:
                row['files']['examples'] = missing[:3]
        bad_files = 'files' in row and row['files']['status'] != 'present'
        row['status'] = 'review' if issues or outside or bad_files else 'ok'
        rows.append(row)
        if args.get('save'):
            details[node] = dict(values=values, issues=issues, missing=missing)
    result = dict(range=[start, end], rows=rows,
                  status=('empty' if not rows else
                          'review' if any(r['status'] != 'ok' for r in rows) else 'ok'))
    if args.get('save'):
        path = os.path.join(tempfile.mkdtemp(prefix='maya-sequences-'), 'report.json')
        with open(path, 'w') as output:
            json.dump(dict(result, details=details, cycle=cycle), output, allow_nan=False)
        result['reportPath'] = path
    return result


def capture(args, still):
    if cmds.about(batch=True):
        raise RuntimeError('Viewport capture requires interactive Maya')
    panel = args.get('panel') or cmds.getPanel(withFocus=True)
    if panel not in (cmds.getPanel(type='modelPanel') or []):
        raise ValueError('Focus a viewport or specify a modelPanel')
    first = args.get('frame', cmds.currentTime(q=True)) if still else args['start']
    last = first if still else args['end']
    if not 0 <= last-first < 1000:
        raise ValueError('Expected 1 to 1000 frames')
    old_camera = cmds.modelPanel(panel, q=True, camera=True)
    old_time = cmds.currentTime(q=True)
    directory = tempfile.mkdtemp(prefix='maya-preview-')
    try:
        if args.get('camera'):
            cmds.modelPanel(panel, e=True, camera=args['camera'])
        width = max(128, min(args.get('width', 960), 3840))
        height = int(round(width/cmds.getAttr('defaultResolution.deviceAspectRatio')))
        result = cmds.playblast(editorPanelName=panel, format='image', compression='png',
                                filename=os.path.join(directory, 'frame'), startTime=first,
                                endTime=last, viewer=False, showOrnaments=False, offScreen=True,
                                percent=100, widthHeight=(width, height), framePadding=4)
        files = sorted(f for f in os.listdir(directory) if f.lower().endswith('.png'))
        if not result or len(files) != last-first+1:
            raise RuntimeError('Incomplete capture in '+directory)
        return dict(directory=directory, frames=len(files), first=os.path.join(directory, files[0]))
    finally:
        try:
            cmds.modelPanel(panel, e=True, camera=old_camera)
        finally:
            cmds.currentTime(old_time)


def main(tool, args):
    if tool == 'maya_snapshot':
        file_type = (cmds.file(q=True, type=True) or ['mayaAscii'])[0]
        if file_type not in ('mayaAscii', 'mayaBinary'):
            raise ValueError('Expected a Maya ASCII or Binary scene')
        filename = 'scene.ma' if file_type == 'mayaAscii' else 'scene.mb'
        path = os.path.join(tempfile.mkdtemp(prefix='maya-snapshot-'), filename)
        result = dict(path=cmds.file(path, exportAll=True, type=file_type, preserveReferences=True))
    elif tool == 'maya_scene_summary':
        result = summary(args)
    elif tool == 'maya_inspect':
        result = inspect_node(args)
    elif tool == 'maya_sequence_audit':
        result = sequence_audit(args)
    elif tool in ('maya_preview', 'maya_playblast'):
        result = capture(args, tool == 'maya_preview')
    else:
        result = animation(args, tool == 'maya_check_loop')
    print('MAYA_RESULT=' + json.dumps(result, separators=(',', ':'), allow_nan=False))

