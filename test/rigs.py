# -*- coding: utf-8 -*-
"""Run with mayapy. All synthetic scenes are in memory only."""
import os
import sys
sys.path.insert(0,os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'lib'))
import maya.standalone as standalone
standalone.initialize(name='python')
try:
    from maya import cmds as c
    import rig_tools as rb
    c.file(new=True,force=True)
    def instance(ns):
        c.namespace(add=ns)
        base=c.group(em=True,n=ns+':rig')
        ctrl=c.circle(ch=False,n=ns+':curve153')[0]
        ctrl=c.parent(ctrl,base)[0]
        c.select(clear=True)
        joint=c.joint(n=ns+':bone')
        c.parent(joint,base)
        c.connectAttr(ctrl+'.tx',joint+'.ty')
        c.setAttr(ctrl+'.tz',lock=True)
        c.setKeyframe(ctrl+'.ty',time=1,value=5)
        c.sets(ctrl,name=ns+':ControlSet')
        return '|'+base+'@'+ns
    a,b=instance('alpha'),instance('beta')
    rigs=rb.discover()
    assert set(rigs)=={a,b}
    assert rigs[a]['layout']==rigs[b]['layout']
    assert len(rigs[a]['controls'])==len(rigs[b]['controls'])==1
    assert len(rigs[a]['joints'])==1
    assert rb.resolve(rigs[a]['controls'],'curve153').endswith('alpha:curve153')
    trials=rb.probe(rigs[a],['curve153.translateX','curve153.translateY'])
    row=next(iter(trials.values()))
    assert row['status']=='observed' and len(row['moved'])==1
    assert 'alpha:bone' in row['moved'][0][0] and row['moved'][0][2]==[0.0,0.1,0.0]
    assert list(trials.values())[1]['status']=='driven_or_locked'
    assert c.getAttr('alpha:curve153.tx')==c.getAttr('beta:curve153.tx')==0
    assert c.getAttr('beta:bone.ty')==0
    assert rb.scan(dict(group=a,op='audit'))['channels']==1
    assert rb.discover(sets=['alpha:ControlSet']).keys()=={a}
    c.addAttr('alpha:curve153',ln='bend',at='double',k=True)
    assert rb.discover()[a]['layout']!=rigs[b]['layout']
    print('PASS namespaces / unnamed controls / restoration / protected keys / layout')
    c.file(new=True,force=True)
    crowd=c.group(em=True,n='crowd')
    paths=[]
    for label in ['one','two']:
        root=c.group(em=True,n=label,p=crowd)
        path='|crowd|'+label
        p=c.parent(c.circle(ch=False)[0],root)[0]
        c.rename(p,'hand_CTRL')
        paths.append(path)
    buckets=rb.discover(roots=paths)
    assert len(buckets)==2 and all(len(v['controls'])==1 for v in buckets.values())
    assert len(rb.scan(dict(op='audit'))['span'])==0
    try:
        rb.resolve(next(iter(rb.discover().values()))['controls'],'hand_CTRL')
        raise AssertionError('accepted a duplicate name')
    except ValueError:
        pass
    print('PASS explicit DAG roots / ambiguous short names / blank animation')
finally:
    standalone.uninitialize()
