# -*- coding: utf-8 -*-
"""End-to-end test of scripts/growth_curve_tool.py under real mayapy.

Builds a small "crystal cluster": a few elongated cubes under two roots, animated
the naive way (scale 0 -> final on [birth, 240], offset births, rotation keyed
only on the last frame).  Then checks that diagnose() reports those symptoms and
that rebuild() removes them without changing the final pose.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))

import maya.standalone
maya.standalone.initialize(name="python")

import maya.cmds as cmds
import growth_curve_tool as gct

F0, F1 = 101.0, 240.0
fail = []


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label + ("  " + detail if detail else ""))
    if not cond:
        fail.append(label)


def make_blade(name, birth, final_scale, height=10.0, rot_key_at_end=True):
    """一块细长的"晶体"，按老写法只给 [birth, 240] 两帧线性缩放。"""
    cube = cmds.polyCube(name=name, width=1.0, height=height, depth=1.0)[0]
    for ax, v in zip("XYZ", final_scale):
        cmds.setKeyframe(cube + ".scale" + ax, time=birth, value=0.0)
        cmds.setKeyframe(cube + ".scale" + ax, time=F1, value=v)
        cmds.keyTangent(cube + ".scale" + ax, edit=True,
                        inTangentType="linear", outTangentType="linear")
    if rot_key_at_end:
        cmds.setKeyframe(cube + ".rotateZ", time=F1, value=17.0)
    return cube


try:
    cmds.file(new=True, force=True)
    cmds.playbackOptions(minTime=F0, maxTime=F1)
    cmds.group(empty=True, name="group")
    cmds.group(empty=True, name="group1")

    # 早于区间出生（相机会看不到）、区间内出生、挤在结尾出生
    a = make_blade("a_early", -82, [0.9, 0.6, 0.9])
    b = make_blade("b_mid", 140, [0.6, 0.5, 0.6])
    c = make_blade("c_late", 229, [0.2, 0.15, 0.2])
    d = make_blade("d_uniform", 160, [1.0, 1.0, 1.0])   # 等比：整块缩放
    for n in (a, b, c):
        cmds.parent(n, "group1")
    cmds.parent(d, "group")

    # ---------- collect ----------
    print("\n--- collect_roots ---")
    nodes = gct.collect_roots("group", "group1")
    check("collected 4 animated nodes", len(nodes) == 4, str(len(nodes)))

    # ---------- diagnose ----------
    print("\n--- diagnose ---")
    rep = gct.diagnose(nodes, frames=(F0, F1))
    s = rep["summary"]
    check("all 4 nodes diagnosed", s["nodes"] == 4, str(s["nodes"]))
    check("all flagged two-key linear", s["two_key_linear"] == 4, str(s["two_key_linear"]))
    check("uniform-scale blade detected", s["uniform_scale"] >= 1, str(s["uniform_scale"]))
    check("early birth detected", s["born_before_range"] >= 1, str(s["born_before_range"]))
    check("late birth detected", s["born_late"] >= 1, str(s["born_late"]))
    check("last-frame rotation flagged", s["rotation_last_frame_only"] == 4,
          str(s["rotation_last_frame_only"]))

    # ---------- dry run must not touch the scene ----------
    print("\n--- rebuild dry run ---")
    before = dict((n, cmds.keyframe(n + ".scaleX", q=True, valueChange=True)) for n in nodes)
    plan = gct.rebuild(nodes, frames=(F0, F1), apply=False)
    after = dict((n, cmds.keyframe(n + ".scaleX", q=True, valueChange=True)) for n in nodes)
    check("dry run leaves keys alone", before == after)
    check("plan covers 4 nodes", len(plan["plan"]) == 4, str(len(plan["plan"])))

    # 长度轴识别：高 10、宽 1 的立方体 -> Y
    check("length axis detected as Y", all(p["length_axis"] == "Y" for p in plan["plan"]))

    # ---------- apply ----------
    print("\n--- rebuild apply ---")
    cmds.currentTime(F1)   # 基准必须取末帧的值，不要依赖当前时间
    final_before = dict((n, [cmds.getAttr(n + ".scale" + ax) for ax in "XYZ"]) for n in nodes)
    res = gct.rebuild(nodes, frames=(F0, F1), apply=True)
    check("apply reported", res["applied"] is True)
    check("no final-pose mismatch", not res["mismatched"], str(res["mismatched"][:3]))

    cmds.currentTime(F1)
    final_after = dict((n, [cmds.getAttr(n + ".scale" + ax) for ax in "XYZ"]) for n in nodes)
    same = all(all(abs(x - y) < 1e-4 for x, y in zip(final_before[n], final_after[n]))
               for n in nodes)
    check("final scale unchanged at F240", same)

    # 曲线不再只有两帧；长度轴出生后 1 帧有爆点
    for n in nodes:
        kt = cmds.keyframe(n + ".scaleY", q=True, timeChange=True)
        check("%s length curve has >2 keys" % n, len(kt) > 2, str(len(kt)))
        birth = cmds.keyframe(n + ".scaleY", q=True, timeChange=True)[0]
        pop = cmds.keyframe(n + ".scaleY", q=True, eval=True, time=(birth + 1, birth + 1))[0]
        final = cmds.getAttr(n + ".scaleY")   # 标量
        check("%s has birth pop" % n, pop > 0.02 * final,
              "pop=%.2f%% ratio" % (100.0 * pop / final))

    # 宽度在出生后几帧内就到最终值一半以上；长度此时还远未完成 -> 轴向生长
    n0 = nodes[0]
    b0 = cmds.keyframe(n0 + ".scaleY", q=True, timeChange=True)[0]
    w = cmds.keyframe(n0 + ".scaleX", q=True, eval=True, time=(b0 + 6, b0 + 6))[0]
    h = cmds.keyframe(n0 + ".scaleY", q=True, eval=True, time=(b0 + 6, b0 + 6))[0]
    wf = cmds.getAttr(n0 + ".scaleX")
    hf = cmds.getAttr(n0 + ".scaleY")
    check("width lands faster than length", (w / wf) > (h / hf) + 0.2,
          "w=%.2f h=%.2f" % (w / wf, h / hf))

    # 单调：缩放不应回缩
    mono = True
    for n in nodes:
        for ax in "XYZ":
            vals = cmds.keyframe(n + ".scale" + ax, q=True, valueChange=True)
            if any(vals[i + 1] < vals[i] - 1e-5 for i in range(len(vals) - 1)):
                mono = False
    check("scale curves monotonic", mono)

    # 出生帧全部落在区间内
    inside = all(F0 - 4.5 <= cmds.keyframe(n + ".scaleY", q=True, timeChange=True)[0] <= F1
                 for n in nodes)
    check("all births inside range", inside)

    # 旋转不再是末帧单 key
    rot_bad = []
    for n in nodes:
        kt = cmds.keyframe(n + ".rotateZ", q=True, timeChange=True) or []
        if len(kt) == 1:
            rot_bad.append(n)
    check("rotation no longer keyed only at the end", not rot_bad, str(rot_bad[:3]))

    # ---------- restore ----------
    print("\n--- restore ---")
    gct.rebuild(nodes, frames=(F0, F1), apply=True)
    r = gct.restore(nodes, frames=(F0, F1), apply=True)
    check("restore applied", r["applied"] is True)
    lens = [cmds.keyframe(n + ".scaleX", q=True, keyframeCount=True) for n in nodes]
    check("restore gives 2-key linear curves", all(v == 2 for v in lens), str(lens))
    cmds.currentTime(F1)
    same2 = all(all(abs(x - y) < 1e-4 for x, y in zip(final_before[n],
                                                     [cmds.getAttr(n + ".scale" + ax)
                                                      for ax in "XYZ"]))
                for n in nodes)
    check("restore keeps final pose", same2)

    # ---------- empty input ----------
    print("\n--- edge cases ---")
    try:
        gct.rebuild([], frames=(F0, F1), verbose=False)
        check("empty rebuild raises", False)
    except ValueError:
        check("empty rebuild raises", True)

    # ---------- undo: rebuild 是一个 undo chunk ----------
    # 注意：getAttr/currentTime 查询本身也会进撤销队列，所以重建后立刻撤销。
    print("\n--- undo ---")
    cmds.file(new=True, force=True)
    cmds.group(empty=True, name="group")
    cmds.group(empty=True, name="group1")
    u_nodes = [make_blade("u%d" % i, birth, [0.5, 0.4, 0.5])
               for i, birth in enumerate((110, 150, 200))]
    for n in u_nodes:
        cmds.parent(n, "group1")
    gct.rebuild(u_nodes, frames=(F0, F1), apply=True, verbose=False)
    keys_after = [cmds.keyframe(n + ".scaleX", q=True, keyframeCount=True) for n in u_nodes]
    check("rebuild wrote more than 2 keys", all(v > 2 for v in keys_after), str(keys_after))
    cmds.undo()
    u = [cmds.keyframe(n + ".scaleX", q=True, keyframeCount=True) for n in u_nodes]
    check("one undo restores 2-key curves", all(v == 2 for v in u), str(u))

except Exception:
    import traceback
    traceback.print_exc()
    fail.append("EXCEPTION")
finally:
    try:
        maya.standalone.uninitialize()
    except Exception:
        pass

print("")
print("FAILURES: %d" % len(fail))
if fail:
    print("FAILED:", fail)
print("TEST_DONE")
