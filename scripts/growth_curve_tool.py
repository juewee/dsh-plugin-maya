# -*- coding: utf-8 -*-
"""
growth_curve_tool.py — Maya 批量生长曲线的诊断与"晶体生长"重塑工具。

背景 / Background
-----------------
大量道具的"生长"动画由许多小部件组成（晶体簇、植物、粒子残片、鳞片……），
最常见的做法是给每个部件一个 scale 关键帧。用最省事的写法只有一个
[出生帧, 末帧] 两帧线性的缩放曲线，结果是：

  * 三个轴同时从 0 到最终值 —— 整块模型"变大"，不是"长出来"
  * 全时段匀速 —— 没有晶体/植物生长的先快后慢
  * 出生帧满场乱飞 —— 有的早于镜头开拍（看不到过程），有的挤在最后几帧
  * 旋转只有末帧一帧 key —— 前段朝默认方向，最后一帧突然"弹转"

diagnose() 读取这些曲线并输出可量化的症状（不改场景）；
rebuild() 在曲线上把它们改成晶体生长形态（默认 dry run）；
restore() 把 rebuild() 改过的曲线还原成"出生帧 -> 末帧"线性。

用法 / Usage
------------
    import sys; sys.path.insert(0, r"<plugin>/scripts")
    import growth_curve_tool as gct

    nodes = gct.collect_roots("group", "group1")     # 所有带 scale 动画的子树节点
    gct.diagnose(nodes)                               # 只读诊断，打印 + 返回记录
    plan = gct.rebuild(nodes, frames=(101, 240))      # dry run：打印计划
    gct.rebuild(nodes, frames=(101, 240), apply=True) # 写入，一个 undo chunk
    gct.restore(nodes, frames=(101, 240), apply=True) # 还原

只需要 Maya 2020+（maya.cmds 的 keyframe / keyTangent / listAnimatable）。
"""

from __future__ import print_function

import math
import traceback

import maya.cmds as cmds

# --------------------------------------------------------------------------
# 形态参数 / shape parameters
# --------------------------------------------------------------------------

DEFAULTS = {
    # 每个轴从"出生"到"末帧"的生长曲线。u 从 0 到 1，值是最终尺寸的比例。
    # Y 轴是部件自身的长度轴：出生瞬间有爆点，然后先快后慢地抽长。
    "length_axis": "Y",
    "pop": 0.12,              # 出生爆点：出生后第 1 帧就有的长度比例
    "width_land_level": 0.54,  # 宽度在 land_frames 帧时达到最终宽度的比例
    "width_land_frames": (2, 6),
    # 出生节奏窗口：占动画区间前后的比例
    "lead_frames": 6,
    "tail_frames": 30,
    # 宽高比低于这个值，说明部件不是"沿某一轴延长"的，不按轴向处理
    "min_aspect": 1.15,
    # 旋转只有末帧一帧 key 的通道，把朝向在出生时定好
    "fix_last_frame_rotation": True,
}

# 诊断阈值
THRESHOLD = {
    "two_key_linear": 2,       # 每个通道 key 数 <= 这个值就当"两帧直线"
    "same_scale_ratio": 0.98,  # 三轴终值比例 ≈1 视为等比（整块缩放）
    "late_fraction": 0.85,     # 出生帧晚于区间 85% 视为"挤在结尾"
}


# --------------------------------------------------------------------------
# 收集 / collect
# --------------------------------------------------------------------------


def collect_roots(*roots):
    """收集 roots 下所有带 scale 关键帧的 transform（含 roots 自身的后代）。

    去重、按全路径排序，返回值是 full path 列表。
    """
    out = []
    for root in roots:
        if not root or not cmds.objExists(root):
            continue
        candidates = [root]
        candidates.extend(
            cmds.listRelatives(root, allDescendents=True, type="transform", fullPath=True) or []
        )
        for n in candidates:
            if any(cmds.keyframe(n + ".scale" + ax, query=True, keyframeCount=True) or 0
                   for ax in "XYZ"):
                out.append(n)
    # 去重且保序
    seen = set()
    uniq = []
    for n in out:
        if n not in seen:
            seen.add(n)
            uniq.append(n)
    return sorted(uniq)


def _keys(node, channel="scale", axis="X"):
    """[(frame, value), ...]；没有关键帧时返回空列表。"""
    attr = node + "." + channel + axis
    times = cmds.keyframe(attr, query=True, timeChange=True) or []
    if not times:
        return []
    values = cmds.keyframe(attr, query=True, valueChange=True) or []
    return list(zip(times, values))


def _scale_keys(node):
    return dict((ax, _keys(node, "scale", ax)) for ax in "XYZ")


def _birth(node):
    """最早关键帧时间（出生帧）；没有任何 scale key 时返回 None。"""
    frames = [k[0][0] for k in _scale_keys(node).values() if k]
    return min(frames) if frames else None


def _final_scale(node, frame=None):
    """末帧（或指定帧）的 scale 三元组。

    frame=None 时读取末帧的关键帧值 —— 不能直接 getAttr 当前值，
    因为场景的当前时间不一定停在末帧。
    """
    if frame is None:
        out = []
        for ax in "XYZ":
            keys = _keys(node, "scale", ax)
            if keys:
                out.append(keys[-1][1])
            else:
                out.append(cmds.getAttr(node + ".scale" + ax))
        return out
    return [cmds.keyframe(node + ".scale" + ax, query=True, eval=True,
                          time=(frame, frame))[0] for ax in "XYZ"]


def _axis_spans(node):
    """部件 mesh 各轴的世界尺寸，用来判断"哪一轴是长度轴"。"""
    spans = [0.0, 0.0, 0.0]
    for shape in cmds.listRelatives(node, children=True, type="mesh", fullPath=True) or []:
        try:
            bb = cmds.exactWorldBoundingBox([shape])
        except Exception:
            continue
        if not bb:
            continue
        for i in range(3):
            spans[i] = max(spans[i], abs(bb[3 + i] - bb[i]))
    return spans


# --------------------------------------------------------------------------
# 诊断 / diagnose
# --------------------------------------------------------------------------


def diagnose(nodes=None, frames=None, verbose=False):
    """只读：报告每个节点的生长曲线症状。

    frames  动画区间 (f0, f1)；默认取 Maya 的播放范围。

    返回 dict：
        {
          "frames": (f0, f1),
          "nodes": [ {node, birth, keys, symptoms: [...], axes}, ... ],
          "summary": {"two_key_linear": n, "beyond_range": n, ...}
        }
    """
    if nodes is None:
        nodes = collect_roots("group", "group1")
    if frames is None:
        frames = (cmds.playbackOptions(query=True, minTime=True),
                  cmds.playbackOptions(query=True, maxTime=True))
    f0, f1 = float(frames[0]), float(frames[1])

    records = []
    summary = {
        "nodes": 0,
        "two_key_linear": 0,
        "uniform_scale": 0,
        "born_before_range": 0,
        "born_after_range": 0,
        "born_late": 0,
        "rotation_last_frame_only": 0,
        "no_scale_keys": 0,
    }
    for node in nodes:
        if not cmds.objExists(node):
            continue
        keys = _scale_keys(node)
        birth = _birth(node)
        rec = {"node": node, "birth": birth, "keys": {}, "symptoms": []}
        summary["nodes"] += 1
        if birth is None:
            rec["symptoms"].append("no_scale_keys")
            summary["no_scale_keys"] += 1
            records.append(rec)
            continue

        for ax in "XYZ":
            k = keys[ax]
            rec["keys"][ax] = [(round(t, 3), round(v, 6)) for t, v in k]
            if k and len(k) <= THRESHOLD["two_key_linear"]:
                rec["symptoms"].append("two_key_%s" % ax)

        # 三轴终点是否等比（等比 = 整块缩放）
        final = dict((ax, keys[ax][-1][1]) for ax in "XYZ" if keys[ax])
        if len(final) == 3:
            vals = [abs(final[ax]) for ax in "XYZ"]
            lo, hi = min(vals), max(vals)
            if hi > 1e-9 and lo / hi >= THRESHOLD["same_scale_ratio"]:
                rec["symptoms"].append("uniform_scale")
                summary["uniform_scale"] += 1

        # 出生帧在区间外 / 挤在结尾
        if birth < f0 - 1e-6:
            rec["symptoms"].append("born_before_range")
            summary["born_before_range"] += 1
        elif birth > f1 + 1e-6:
            rec["symptoms"].append("born_after_range")
            summary["born_after_range"] += 1
        elif (birth - f0) / max(1e-9, f1 - f0) > THRESHOLD["late_fraction"]:
            rec["symptoms"].append("born_late")
            summary["born_late"] += 1

        has_two_key = any(s.startswith("two_key_") for s in rec["symptoms"])
        if has_two_key:
            summary["two_key_linear"] += 1

        # 旋转：只有最后一帧有 key，等于"末帧弹转"
        rot_single = []
        for ax in "XYZ":
            kt = cmds.keyframe(node + ".rotate" + ax, query=True, timeChange=True) or []
            if len(kt) == 1 and abs(kt[0] - f1) < 0.5:
                rot_single.append(ax)
        if rot_single:
            rec["symptoms"].append("rotation_last_frame_only")
            rec["rotation_last_frame_only"] = rot_single
            summary["rotation_last_frame_only"] += 1

        rec["axis_spans"] = [round(v, 3) for v in _axis_spans(node)]
        records.append(rec)

    report = {"frames": (f0, f1), "nodes": records, "summary": summary}
    if verbose:
        _print_diagnosis(report)
    return report


def _print_diagnosis(report):
    f0, f1 = report["frames"]
    print("=" * 78)
    print("growth diagnose: range %s - %s" % (f0, f1))
    for rec in report["nodes"]:
        syms = ", ".join(rec["symptoms"]) or "ok"
        print("  %-40s birth=%-8s %s" % (rec["node"].split("|")[-1], rec["birth"], syms))
    s = report["summary"]
    print("-" * 78)
    print("nodes=%d  两帧直线=%d  三轴等比=%d  出生早于区间=%d  出生晚于区间=%d  挤在结尾=%d  "
          "旋转末帧弹转=%d"
          % (s["nodes"], s["two_key_linear"], s["uniform_scale"], s["born_before_range"],
             s["born_after_range"], s["born_late"], s["rotation_last_frame_only"]))


# --------------------------------------------------------------------------
# 重塑 / rebuild
# --------------------------------------------------------------------------


def _piecewise(anchors, u):
    """线性插值 anchors=[(u, v)]，超出范围取端点值。"""
    if u <= anchors[0][0]:
        return anchors[0][1]
    for (u0, v0), (u1, v1) in zip(anchors, anchors[1:]):
        if u0 <= u <= u1:
            if abs(u1 - u0) < 1e-12:
                return v1
            t = (u - u0) / (u1 - u0)
            return v0 + (v1 - v0) * t
    return anchors[-1][1]


def _length_curve(dur):
    """长度比例曲线 [(u, v)]，u 是"出生后经过的帧数 / 生长总帧数"。

    出生瞬间 0 → 第 1 帧爆点 pop → 0.2 时 42% → 末帧 100%（先快后慢）。
    """
    pop = DEFAULTS["pop"]
    return [(0.0, 0.0), (1.0 / dur, pop), (0.20, 0.42), (1.0, 1.0)]


def _width_curve(dur, land_frames):
    """宽度比例曲线：出生后 land_frames 帧内到位，再缓慢追平到 1。"""
    u0 = land_frames / dur
    lvl = DEFAULTS["width_land_level"]
    return [(0.0, 0.03), (0.4 * u0, 0.42), (u0, lvl), (1.0, 1.0)]


def _rebirth_frames(births, f0, f1):
    """出生帧重排：返回 {node: 新区出生帧}。

    births 是 {node: 原出生帧}。映射到 [f0 + lead, f1 - tail]；
    早于 f0 的节点视为"开场就已长好"，压到窗口开头前 4 帧。
    """
    lead = DEFAULTS["lead_frames"]
    tail = DEFAULTS["tail_frames"]
    w0 = f0 + lead
    w1 = max(w0, f1 - tail)
    inside = sorted(b for b in births.values() if b > f0)
    out = {}
    if not inside:
        for node in births:
            out[node] = w0 - 4.0
        return out
    lo, hi = inside[0], inside[-1]
    for node, b in births.items():
        if b <= f0:
            out[node] = w0 - 4.0
        elif abs(hi - lo) < 1e-9:
            out[node] = w0
        else:
            out[node] = w0 + (b - lo) / (hi - lo) * (w1 - w0)
    return out


def _sample_keyframes(birth, final, curve, f1):
    """生成 [(frame, value)]：曲线自身的锚点 + 末帧，按帧去重、末帧兜底。

    curve 的 u 已经换算成"出生后占生长总时长的比例"，这里只负责定位到帧上。
    """
    dur = max(0.5, f1 - birth)
    pts = []
    for u, ratio in curve:
        if u >= 1.0:
            continue
        f = birth + u * dur
        pts.append((max(0.0, f), final * ratio))
    pts.append((f1, final))
    seen = {}
    for f, v in sorted(pts):
        seen[round(f, 4)] = (f, v)
    return [seen[k] for k in sorted(seen)] or [(f1, final)]


def rebuild(nodes=None, frames=(101, 240), apply=False, verbose=True):
    """把节点组的缩放曲线改成轴向生长形态。

    默认 dry run：只返回计划。`apply=True` 才会写 key，且包在一个 undo chunk。
    末帧的数值、位置、可见性、层级都不动。
    """
    if nodes is None:
        nodes = collect_roots("group", "group1")
    f0, f1 = float(frames[0]), float(frames[1])
    nodes = [n for n in nodes if cmds.objExists(n) and _birth(n) is not None]
    if not nodes:
        raise ValueError("no animated scale nodes to rebuild")

    births = dict((n, _birth(n)) for n in nodes)
    reborn = _rebirth_frames(births, f0, f1)

    plan = []
    for node in nodes:
        final = _final_scale(node)
        spans = _axis_spans(node)
        # 长度轴：mesh 最长的那根轴；太扁就退回默认 Y
        if spans and max(spans) > 1e-9 and \
                max(spans) / max(1e-9, sorted(spans)[1]) >= DEFAULTS["min_aspect"]:
            length_ax = "XYZ"[spans.index(max(spans))]
        else:
            length_ax = DEFAULTS["length_axis"]
        b = reborn[node]
        ent = {"node": node, "birth": round(b, 3), "length_axis": length_ax, "keys": {}}
        for ax_index, ax in enumerate("XYZ"):
            if ax == length_ax:
                curve = _length_curve(f1 - b)
                land = 0
            else:
                rnd = (sum(ord(c) for c in node.split("|")[-1]) % 97) / 96.0
                lo, hi = DEFAULTS["width_land_frames"]
                land = lo + (hi - lo) * rnd
                curve = _width_curve(f1 - b, land)
            ent["keys"][ax] = [(round(f, 3), round(v, 6))
                               for f, v in _sample_keyframes(b, final[ax_index], curve, f1)]
        plan.append(ent)

    rotations = []
    for node in nodes:
        for ax in "XYZ":
            kt = cmds.keyframe(node + ".rotate" + ax, query=True, timeChange=True) or []
            kv = cmds.keyframe(node + ".rotate" + ax, query=True, valueChange=True) or []
            if DEFAULTS["fix_last_frame_rotation"] and len(kt) == 1 and abs(kt[0] - f1) < 0.5:
                rotations.append({"attr": node + ".rotate" + ax, "frame": reborn[node],
                                  "value": kv[0]})

    result = {"frames": (f0, f1), "apply": apply, "plan": plan,
              "rotations": rotations, "applied": False,
              "before_final": dict((p["node"], _final_scale(p["node"])) for p in plan)}

    if not apply:
        if verbose:
            print("rebuild DRY RUN: %d node(s), %d rotation channel(s)" % (len(plan), len(rotations)))
            for p in plan[:5]:
                print("  %-34s birth=%s  len_axis=%s" % (p["node"].split("|")[-1], p["birth"],
                                                        p["length_axis"]))
            print("  pass apply=True to write")
        return result

    cmds.undoInfo(openChunk=True, chunkName="growth_curve_tool.rebuild")
    try:
        for p in plan:
            node = p["node"]
            for ax in "XYZ":
                attr = node + ".scale" + ax
                if cmds.keyframe(attr, query=True, keyframeCount=True):
                    cmds.cutKey(node, attribute="scale" + ax, clear=True)
                for f, v in p["keys"][ax]:
                    cmds.setKeyframe(node, attribute="scale" + ax, time=f, value=v)
                cmds.keyTangent(attr, edit=True, inTangentType="linear",
                                outTangentType="auto")
        for r in rotations:
            node, ch = r["attr"].rsplit(".", 1)
            if cmds.keyframe(r["attr"], query=True, keyframeCount=True):
                cmds.cutKey(node, attribute=ch, clear=True)
            cmds.setKeyframe(node, attribute=ch, time=max(f0, r["frame"]), value=r["value"])
            cmds.setKeyframe(node, attribute=ch, time=f1, value=r["value"])
        result["applied"] = True
    except Exception:
        traceback.print_exc()
        raise
    finally:
        cmds.undoInfo(closeChunk=True)

    # 校验末帧没有被改动
    result["after_final"] = dict((p["node"], _final_scale(p["node"])) for p in plan)
    bad = [n for n in result["before_final"]
           if any(abs(a - b) > 1e-4 for a, b in zip(result["before_final"][n],
                                                    result["after_final"][n]))]
    result["mismatched"] = bad
    if verbose:
        print("rebuild APPLIED: %d node(s), %d rotation channel(s), final-pose mismatches=%d"
              % (len(plan), len(rotations), len(bad)))
    return result


# --------------------------------------------------------------------------
# 还原 / restore
# --------------------------------------------------------------------------


def restore(nodes=None, frames=(101, 240), apply=False, verbose=True):
    """把 rebuild() 写过的曲线还原成 [出生, 末帧] 线性（末帧值不变）。

    只还原 scale（和 rebuild 改过的旋转），不保证与原文件的键完全一致，
    但视觉上回到"整块等比生长"的原始表现。
    """
    if nodes is None:
        nodes = collect_roots("group", "group1")
    f0, f1 = float(frames[0]), float(frames[1])
    nodes = [n for n in nodes if cmds.objExists(n) and _birth(n) is not None]
    if not apply:
        if verbose:
            print("restore DRY RUN: %d node(s) back to [birth, %s] linear" % (len(nodes), f1))
        return {"nodes": len(nodes), "applied": False}

    cmds.undoInfo(openChunk=True, chunkName="growth_curve_tool.restore")
    try:
        for node in nodes:
            birth = _birth(node)
            final = _final_scale(node)
            for ax_index, ax in enumerate("XYZ"):
                attr = node + ".scale" + ax
                if cmds.keyframe(attr, query=True, keyframeCount=True):
                    cmds.cutKey(node, attribute="scale" + ax, clear=True)
                cmds.setKeyframe(node, attribute="scale" + ax, time=birth, value=0.0)
                cmds.setKeyframe(node, attribute="scale" + ax, time=f1, value=final[ax_index])
                cmds.keyTangent(attr, edit=True, inTangentType="linear",
                                outTangentType="linear")
    finally:
        cmds.undoInfo(closeChunk=True)
    if verbose:
        print("restore APPLIED: %d node(s)" % len(nodes))
    return {"nodes": len(nodes), "applied": True}


# --------------------------------------------------------------------------
# CLI (mayapy / Script Editor)
# --------------------------------------------------------------------------


def _cli(argv):
    action = argv[1] if len(argv) > 1 else "diagnose"
    apply = "--apply" in argv
    frames = (101, 240)
    for a in argv:
        if a.startswith("--frames="):
            lo, hi = a.split("=", 1)[1].split(",")
            frames = (float(lo), float(hi))
    roots = []
    for a in argv[2:]:
        if not a.startswith("--"):
            roots.append(a)
    if not roots:
        roots = ["group", "group1"]
    nodes = collect_roots(*roots)
    print("growth_curve_tool: %d animated node(s) under %s" % (len(nodes), roots))
    if action == "diagnose":
        diagnose(nodes, frames=frames, verbose=True)
    elif action == "rebuild":
        rebuild(nodes, frames=frames, apply=apply)
    elif action == "restore":
        restore(nodes, frames=frames, apply=apply)
    else:
        print("usage: growth_curve_tool.py [diagnose|rebuild|restore] [roots ...] "
              "[--frames=101,240] [--apply]")


if __name__ == "__main__":
    import sys

    try:
        _cli(sys.argv)
    except Exception:
        traceback.print_exc()
