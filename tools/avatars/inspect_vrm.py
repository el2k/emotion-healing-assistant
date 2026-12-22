#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""inspect_vrm.py — VRM/GLB 只读专业资产检查器（仅标准库，无第三方依赖）。

用途：
    对任意本地 VRM（GLB 容器）做静态结构与绑定有效性检查，输出精简基线、
    逐网格明细和带优先级的缺陷清单。支持多文件对比（如备份 vs 正式 vs 候选）。

检查范围（全部为静态文件事实，不代表运行时行为已验证）：
    * GLB 容器头、chunk 对齐、JSON/BIN 长度一致性
    * glTF 核心：accessor/bufferView 越界、节点可达性与环、skin 关节引用
    * 逐网格：三角形数、顶点数、形态键数、退化三角形、POSITION 非有限值、
      POSITION min/max 缺失或与实测不符
    * 材质与纹理：shader 类型、alphaMode、贴图尺寸（解析 PNG/JPEG 头）、未引用资源
    * VRM 0.x（扩展名 VRM）与 VRM 1.0（VRMC_vrm / VRMC_springBone）：
      humanoid 必需骨骼与节点引用、表情/口型 preset 覆盖与 morph 绑定目标有效性、
      弹簧骨组/碰撞体节点与索引引用、meta 许可字段、lookAt / firstPerson 存在性

明确不做：
    不修改任何文件；不渲染、不播放动作、不实测眨眼/口型/语音/帧率；
    不访问网络；不安装依赖。字段存在 ≠ 实际动作已验证。

用法：
    python tools/avatars/inspect_vrm.py <file.vrm> [more.vrm ...]
    python tools/avatars/inspect_vrm.py a.vrm b.vrm --json     # 机器可读输出
    python tools/avatars/inspect_vrm.py candidate.vrm --strict  # 有 ERROR 时退出码 1

退出码：0 检查完成；1 --strict 且存在 ERROR；2 文件/容器无法解析。
"""

import argparse
import array
import hashlib
import json
import math
import struct
import sys
from pathlib import Path

GLB_MAGIC = 0x46546C67
CHUNK_JSON = 0x4E4F534A
CHUNK_BIN = 0x004E4942

COMPONENT = {5120: ("b", 1), 5121: ("B", 1), 5122: ("h", 2),
             5123: ("H", 2), 5125: ("I", 4), 5126: ("f", 4)}
TYPE_COUNT = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4,
              "MAT2": 4, "MAT3": 9, "MAT4": 16}

# VRM 0.x 与 1.0 的必需 humanoid 骨骼（15 根）
REQUIRED_HUMANOID = [
    "hips", "spine", "head",
    "leftUpperArm", "leftLowerArm", "leftHand",
    "rightUpperArm", "rightLowerArm", "rightHand",
    "leftUpperLeg", "leftLowerLeg", "leftFoot",
    "rightUpperLeg", "rightLowerLeg", "rightFoot",
]
# VRM 0.x 标准表情 preset（UniVRM/VRM 规范口径）
VRM0_PRESETS = ["neutral", "happy", "angry", "sorrow", "fun",
                "aa", "ih", "ou", "ee", "oh",
                "blink", "blinkLeft", "blinkRight",
                "lookUp", "lookDown", "lookLeft", "lookRight"]
# VRM 1.0 标准表情 preset
VRM1_PRESETS = ["neutral", "happy", "angry", "sad", "relaxed", "surprised",
                "aa", "ih", "ou", "ee", "oh",
                "blink", "blinkLeft", "blinkRight",
                "lookUp", "lookDown", "lookLeft", "lookRight"]
# VRM 0.0 草案命名 → VRM 0.x 正式命名。
# 与本项目 frontend/node_modules/@pixiv/three-vrm 的 v0v1PresetNameMap 核对一致
# （three-vrm 另将 sorrow→sad、fun→relaxed 映射到 VRM1 名，此处按 VRM0 口径归一）。
VRM0_PRESET_ALIASES = {
    "a": "aa", "i": "ih", "u": "ou", "e": "ee", "o": "oh",
    "joy": "happy", "blink_l": "blinkLeft", "blink_r": "blinkRight",
    "lookup": "lookUp", "lookdown": "lookDown",
    "lookleft": "lookLeft", "lookright": "lookRight",
}
LOOK_PRESETS = {"lookUp", "lookDown", "lookLeft", "lookRight"}

SEV_ORDER = {"ERROR": 0, "WARN": 1, "INFO": 2}


class Finding:
    def __init__(self, severity, code, message):
        self.severity = severity
        self.code = code
        self.message = message

    def as_dict(self):
        return {"severity": self.severity, "code": self.code, "message": self.message}


def png_size(head):
    if head[:8] == b"\x89PNG\r\n\x1a\n" and head[12:16] == b"IHDR":
        w, h = struct.unpack_from(">II", head, 16)
        return w, h
    return None


def jpeg_size(data):
    if data[:2] != b"\xff\xd8":
        return None
    i = 2
    n = len(data)
    while i + 9 < n:
        if data[i] != 0xFF:
            i += 1
            continue
        marker = data[i + 1]
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
            i += 2
            continue
        if i + 4 > n:
            break
        seglen = struct.unpack_from(">H", data, i + 2)[0]
        if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
                      0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            h, w = struct.unpack_from(">HH", data, i + 5)
            return w, h
        i += 2 + seglen
    return None


def image_size(data):
    size = png_size(data[:32])
    if size:
        return size, "png"
    size = jpeg_size(data)
    if size:
        return size, "jpeg"
    return None, "unknown"


class Inspector:
    def __init__(self, path):
        self.path = Path(path)
        self.findings = []
        self.sparse_seen = set()
        self.report = {"file": str(self.path)}

    def add(self, severity, code, message):
        self.findings.append(Finding(severity, code, message))

    # ---------- 容器 ----------
    def parse(self):
        data = self.path.read_bytes()
        self.report["size_bytes"] = len(data)
        self.report["sha256"] = hashlib.sha256(data).hexdigest()
        if len(data) < 20:
            raise ValueError("文件过小，不是有效 GLB")
        magic, version, length = struct.unpack_from("<III", data, 0)
        if magic != GLB_MAGIC:
            raise ValueError("GLB magic 不符（不是 glTF 二进制容器）")
        if version != 2:
            raise ValueError("GLB 版本 %d 不受支持（仅支持 2）" % version)
        if length != len(data):
            self.add("ERROR", "GLB_LENGTH",
                     "GLB 头声明长度 %d 与实际文件 %d 不一致" % (length, len(data)))
        gltf = None
        bin_chunk = b""
        off = 12
        chunks = []
        while off + 8 <= len(data):
            clen, ctype = struct.unpack_from("<II", data, off)
            body = data[off + 8: off + 8 + clen]
            chunks.append({"type": "JSON" if ctype == CHUNK_JSON else
                           "BIN" if ctype == CHUNK_BIN else hex(ctype),
                           "length": clen})
            if clen % 4 != 0:
                self.add("WARN", "GLB_ALIGN", "chunk 长度 %d 未按 4 字节对齐" % clen)
            if ctype == CHUNK_JSON and gltf is None:
                gltf = json.loads(body.decode("utf-8"))
            elif ctype == CHUNK_BIN and not bin_chunk:
                bin_chunk = body
            off += 8 + clen
        if gltf is None:
            raise ValueError("缺少 JSON chunk")
        self.report["container"] = {"glb_version": version, "chunks": chunks}
        self.gltf = gltf
        self.bin = bin_chunk
        return self

    # ---------- 基础工具 ----------
    def accessor_array(self, idx):
        acc = self.gltf["accessors"][idx]
        if "sparse" in acc:
            self.sparse_seen.add(idx)
            return None
        if "bufferView" not in acc:
            return None
        bv = self.gltf["bufferViews"][acc["bufferView"]]
        code, csize = COMPONENT[acc["componentType"]]
        ncomp = TYPE_COUNT[acc["type"]]
        elem = csize * ncomp
        base = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
        stride = bv.get("byteStride")
        count = acc["count"]
        if stride and stride != elem:
            raw = b"".join(self.bin[base + i * stride: base + i * stride + elem]
                           for i in range(count))
        else:
            raw = self.bin[base: base + count * elem]
        if len(raw) < count * elem:
            self.add("ERROR", "ACCESSOR_TRUNC",
                     "accessor[%d] 数据不足（需 %d 字节，实得 %d）"
                     % (idx, count * elem, len(raw)))
            return None
        a = array.array(code)
        a.frombytes(raw)
        if sys.byteorder != "little":
            a.byteswap()
        return a

    def node_name(self, idx):
        nodes = self.gltf.get("nodes", [])
        if 0 <= idx < len(nodes):
            return nodes[idx].get("name", "<node%d>" % idx)
        return "<无效node%d>" % idx

    def check_node_ref(self, idx, where):
        nodes = self.gltf.get("nodes", [])
        if not isinstance(idx, int) or not (0 <= idx < len(nodes)):
            self.add("ERROR", "NODE_REF", "%s 引用无效节点索引 %r" % (where, idx))
            return False
        return True

    # ---------- 结构边界 ----------
    def check_bounds(self):
        g = self.gltf
        binlen = len(self.bin)
        for i, buf in enumerate(g.get("buffers", [])):
            declared = buf.get("byteLength", 0)
            if declared > binlen:
                self.add("ERROR", "BUFFER_LEN",
                         "buffer[%d] 声明 %d 字节 > BIN chunk %d 字节" % (i, declared, binlen))
            elif binlen - declared > 3:
                self.add("WARN", "BUFFER_PAD",
                         "buffer[%d] 与 BIN chunk 相差 %d 字节（>3，疑似多余数据）"
                         % (i, binlen - declared))
        for i, bv in enumerate(g.get("bufferViews", [])):
            start = bv.get("byteOffset", 0)
            end = start + bv.get("byteLength", 0)
            if end > binlen:
                self.add("ERROR", "BV_BOUNDS",
                         "bufferView[%d] 越界（end %d > BIN %d）" % (i, end, binlen))
        for i, acc in enumerate(g.get("accessors", [])):
            if "bufferView" not in acc:
                continue
            bv = g["bufferViews"][acc["bufferView"]]
            if acc["componentType"] not in COMPONENT or acc["type"] not in TYPE_COUNT:
                self.add("ERROR", "ACC_TYPE", "accessor[%d] 类型未知" % i)
                continue
            elem = COMPONENT[acc["componentType"]][1] * TYPE_COUNT[acc["type"]]
            stride = bv.get("byteStride") or elem
            base = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
            need = base + (acc["count"] - 1) * stride + elem if acc["count"] else base
            if need > binlen:
                self.add("ERROR", "ACC_BOUNDS",
                         "accessor[%d] 越界（need %d > BIN %d）" % (i, need, binlen))

    # ---------- 节点图 ----------
    def check_nodes(self):
        g = self.gltf
        nodes = g.get("nodes", [])
        reachable = set()
        stack = []
        for scene in g.get("scenes", []):
            stack.extend(scene.get("nodes", []))
        for skin in g.get("skins", []):
            if "skeleton" in skin:
                stack.append(skin["skeleton"])
        color = {}
        cycle_found = False
        seen = set()
        queue = list(stack)
        while queue:
            n = queue.pop()
            if n in seen or not (0 <= n < len(nodes)):
                continue
            seen.add(n)
            queue.extend(nodes[n].get("children", []))
        reachable = seen
        # 环检测（迭代 DFS）
        for root in range(len(nodes)):
            if root in color:
                continue
            work = [(root, False)]
            while work:
                n, done = work.pop()
                if done:
                    color[n] = 2
                    continue
                if color.get(n) == 1:
                    cycle_found = True
                    continue
                if color.get(n) == 2:
                    continue
                color[n] = 1
                work.append((n, True))
                for c in nodes[n].get("children", []):
                    if 0 <= c < len(nodes):
                        work.append((c, False))
        if cycle_found:
            self.add("ERROR", "NODE_CYCLE", "节点层级存在环")
        unreachable = [i for i in range(len(nodes)) if i not in reachable]
        if unreachable:
            names = [self.node_name(i) for i in unreachable[:8]]
            self.add("WARN", "NODE_UNREACHABLE",
                     "%d 个节点不在场景图中：%s%s"
                     % (len(unreachable), ", ".join(names),
                        " …" if len(unreachable) > 8 else ""))
        self.report["nodes"] = {"total": len(nodes), "unreachable": len(unreachable)}
        self.reachable = reachable
        # 重复节点名（仅提示）
        names = [n.get("name") for n in nodes if n.get("name")]
        dup = sorted({x for x in names if names.count(x) > 1})
        if dup:
            self.add("INFO", "NODE_DUP_NAME", "重复节点名：%s" % ", ".join(dup[:10]))

    # ---------- 网格 ----------
    def check_meshes(self):
        g = self.gltf
        meshes = g.get("meshes", [])
        out = []
        total_tris = 0
        for mi, mesh in enumerate(meshes):
            minfo = {"index": mi, "name": mesh.get("name", "<mesh%d>" % mi),
                     "primitives": [], "triangles": 0, "morph_targets": None}
            weights = mesh.get("weights", [])
            for pi, prim in enumerate(mesh.get("primitives", [])):
                mode = prim.get("mode", 4)
                attrs = prim.get("attributes", {})
                pos_idx = attrs.get("POSITION")
                verts = g["accessors"][pos_idx]["count"] if pos_idx is not None else 0
                if "indices" in prim:
                    idx_count = g["accessors"][prim["indices"]]["count"]
                else:
                    idx_count = verts
                if mode == 4:
                    tris = idx_count // 3
                elif mode in (5, 6):
                    tris = max(0, idx_count - 2)
                else:
                    tris = 0
                    self.add("INFO", "PRIM_MODE",
                             "mesh[%d].prim[%d] mode=%d 非三角形图元" % (mi, pi, mode))
                targets = prim.get("targets", [])
                if minfo["morph_targets"] is None:
                    minfo["morph_targets"] = len(targets)
                elif minfo["morph_targets"] != len(targets):
                    self.add("WARN", "MORPH_COUNT",
                             "mesh[%d] 各 primitive 形态键数不一致（%d vs %d）"
                             % (mi, minfo["morph_targets"], len(targets)))
                mat = prim.get("material")
                mat_name = (g["materials"][mat].get("name", "<mat%d>" % mat)
                            if mat is not None and mat < len(g.get("materials", []))
                            else "default")
                pinfo = {"mode": mode, "triangles": tris, "vertices": verts,
                         "morph_targets": len(targets), "material": mat_name}
                # 退化三角形
                if mode == 4:
                    if "indices" in prim:
                        ia = self.accessor_array(prim["indices"])
                        seq = ia
                    else:
                        seq = range(verts)
                    deg = 0
                    if seq is not None:
                        it = iter(seq)
                        try:
                            while True:
                                a, b, c = next(it), next(it), next(it)
                                if a == b or b == c or a == c:
                                    deg += 1
                        except StopIteration:
                            pass
                    pinfo["degenerate_triangles"] = deg
                    if deg:
                        self.add("WARN", "DEGENERATE",
                                 "mesh[%d](%s) prim[%d] 退化三角形 %d 个"
                                 % (mi, minfo["name"], pi, deg))
                # POSITION 数值健康
                if pos_idx is not None:
                    pa = self.accessor_array(pos_idx)
                    if pa is not None:
                        bad = sum(1 for v in pa if not math.isfinite(v))
                        if bad:
                            self.add("ERROR", "POS_NONFINITE",
                                     "mesh[%d](%s) POSITION 含 %d 个 NaN/Inf 分量"
                                     % (mi, minfo["name"], bad))
                        acc = g["accessors"][pos_idx]
                        if "min" not in acc or "max" not in acc:
                            self.add("WARN", "POS_MINMAX",
                                     "mesh[%d](%s) POSITION accessor 缺 min/max（规范要求）"
                                     % (mi, minfo["name"]))
                        else:
                            n = TYPE_COUNT[acc["type"]]
                            actual_min = [min(pa[k::n]) for k in range(n)]
                            actual_max = [max(pa[k::n]) for k in range(n)]
                            for k in range(n):
                                tol = max(1e-5, abs(actual_max[k]) * 1e-5)
                                if (abs(acc["min"][k] - actual_min[k]) > tol or
                                        abs(acc["max"][k] - actual_max[k]) > tol):
                                    self.add("WARN", "POS_MINMAX_MISMATCH",
                                             "mesh[%d](%s) POSITION min/max 与实测不符（分量%d）"
                                             % (mi, minfo["name"], k))
                                    break
                # 形态键 POSITION 数值健康
                for ti, tgt in enumerate(targets):
                    if "POSITION" in tgt:
                        ta = self.accessor_array(tgt["POSITION"])
                        if ta is not None:
                            bad = sum(1 for v in ta if not math.isfinite(v))
                            if bad:
                                self.add("ERROR", "MORPH_NONFINITE",
                                         "mesh[%d](%s) 形态键%d POSITION 含 %d 个 NaN/Inf"
                                         % (mi, minfo["name"], ti, bad))
                # 蒙皮网格缺权重
                node_skinned = any(n.get("mesh") == mi and "skin" in n
                                   for n in g.get("nodes", []))
                if node_skinned and ("JOINTS_0" not in attrs or "WEIGHTS_0" not in attrs):
                    self.add("WARN", "SKIN_ATTRS",
                             "mesh[%d](%s) 被 skin 节点引用但缺 JOINTS_0/WEIGHTS_0"
                             % (mi, minfo["name"]))
                minfo["primitives"].append(pinfo)
                minfo["triangles"] += tris
            total_tris += minfo["triangles"]
            out.append(minfo)
        self.report["meshes"] = out
        self.report["total_triangles"] = total_tris
        # 未被节点引用的网格
        used = {n["mesh"] for n in g.get("nodes", []) if "mesh" in n}
        orphan = [m["name"] for i, m in enumerate(out) if i not in used]
        if orphan:
            self.add("WARN", "MESH_ORPHAN", "网格未被任何节点引用：%s" % ", ".join(orphan))

    # ---------- skin ----------
    def check_skins(self):
        g = self.gltf
        skins = []
        nodes = g.get("nodes", [])
        for si, skin in enumerate(g.get("skins", [])):
            joints = skin.get("joints", [])
            valid = all(0 <= j < len(nodes) for j in joints)
            if not valid:
                self.add("ERROR", "SKIN_JOINT", "skin[%d] 含无效关节节点索引" % si)
            if len(set(joints)) != len(joints):
                self.add("WARN", "SKIN_DUP", "skin[%d] 关节列表含重复节点" % si)
            ibm = skin.get("inverseBindMatrices")
            ibm_ok = ibm is not None
            if ibm_ok:
                acc = g["accessors"][ibm]
                if acc["count"] != len(joints) or acc["type"] != "MAT4":
                    self.add("ERROR", "SKIN_IBM",
                             "skin[%d] inverseBindMatrices 数量/类型与关节不匹配" % si)
            else:
                self.add("INFO", "SKIN_NO_IBM", "skin[%d] 无 inverseBindMatrices" % si)
            users = sorted({self.gltf["meshes"][n["mesh"]].get("name", "<mesh%d>" % n["mesh"])
                            for n in g.get("nodes", [])
                            if n.get("skin") == si and "mesh" in n})
            skins.append({"index": si, "name": skin.get("name", "<skin%d>" % si),
                          "joints": len(joints), "joints_valid": valid,
                          "ibm": ibm_ok, "used_by_meshes": users})
        self.report["skins"] = skins

    # ---------- 材质与纹理 ----------
    def check_materials(self):
        g = self.gltf
        materials = g.get("materials", [])
        textures = g.get("textures", [])
        images = g.get("images", [])
        img_infos = []
        used_images = set()
        for ti, tex in enumerate(textures):
            src = tex.get("source")
            if src is not None and 0 <= src < len(images):
                used_images.add(src)
        for ii, img in enumerate(images):
            info = {"index": ii, "name": img.get("name", ""),
                    "mimeType": img.get("mimeType", ""), "used": ii in used_images}
            data = None
            if "bufferView" in img:
                bv = g["bufferViews"][img["bufferView"]]
                s = bv.get("byteOffset", 0)
                data = self.bin[s: s + bv.get("byteLength", 0)]
                info["source"] = "bufferView"
            elif "uri" in img:
                uri = img["uri"]
                if uri.startswith("data:"):
                    import base64
                    try:
                        data = base64.b64decode(uri.split(",", 1)[1])
                        info["source"] = "data-uri"
                    except Exception:
                        self.add("WARN", "IMG_URI", "image[%d] data URI 解码失败" % ii)
                else:
                    info["source"] = "external:" + uri
                    p = (self.path.parent / uri)
                    if p.exists():
                        data = p.read_bytes()
                    else:
                        self.add("ERROR", "IMG_MISSING",
                                 "image[%d] 外部文件不存在：%s" % (ii, uri))
            if data:
                size, kind = image_size(data)
                if size:
                    info["width"], info["height"] = size
                    info["bytes"] = len(data)
                    if max(size) > 2048:
                        self.add("WARN", "TEX_LARGE",
                                 "image[%d](%s) 尺寸 %dx%d 超过 2048，注意低端核显内存"
                                 % (ii, info["name"], size[0], size[1]))
                else:
                    info["format"] = kind
                    self.add("INFO", "IMG_FORMAT",
                             "image[%d] 非 PNG/JPEG 或头部无法解析（%s）" % (ii, kind))
            img_infos.append(info)
        mat_infos = []
        used_tex = set()
        used_mats = set()
        for mesh in g.get("meshes", []):
            for prim in mesh.get("primitives", []):
                if prim.get("material") is not None:
                    used_mats.add(prim["material"])
        for mi, mat in enumerate(materials):
            info = {"index": mi, "name": mat.get("name", "<mat%d>" % mi),
                    "alphaMode": mat.get("alphaMode", "OPAQUE"),
                    "doubleSided": mat.get("doubleSided", False),
                    "used": mi in used_mats}
            pbr = mat.get("pbrMetallicRoughness", {})
            tex_refs = {}
            for key in ("baseColorTexture", "metallicRoughnessTexture"):
                if key in pbr:
                    tex_refs[key] = pbr[key].get("index")
            for key in ("normalTexture", "occlusionTexture", "emissiveTexture"):
                if key in mat:
                    tex_refs[key] = mat[key].get("index")
            ext = mat.get("extensions", {})
            shader = "pbrMetallicRoughness"
            if "KHR_materials_unlit" in ext:
                shader = "KHR_materials_unlit"
            if "VRMC_materials_mtoon" in ext:
                shader = "VRMC_materials_mtoon"
            vrm0_props = ext.get("VRM", {}) or g.get("extensions", {}).get("VRM", {})
            mp = mat.get("extensions", {}).get("VRM", {})
            # VRM 0.x 的 materialProperties 在 material.extensions.VRM 内
            if "materialProperties" in mp:
                shader = mp["materialProperties"].get("shader", shader)
                tp = mp.get("textureProperties", {})
                if "_MainTex" in tp:
                    tex_refs["_MainTex"] = tp["_MainTex"]
            info["shader"] = shader
            info["textures"] = {}
            for key, tidx in tex_refs.items():
                if tidx is None:
                    continue
                if not (0 <= tidx < len(textures)):
                    self.add("ERROR", "MAT_TEX_REF",
                             "material[%d](%s) %s 引用无效纹理 %r" % (mi, info["name"], key, tidx))
                    continue
                used_tex.add(tidx)
                src = textures[tidx].get("source")
                if src is not None and 0 <= src < len(img_infos):
                    im = img_infos[src]
                    info["textures"][key] = {
                        "texture": tidx, "image": src,
                        "size": ("%dx%d" % (im["width"], im["height"]))
                        if "width" in im else "?"}
            mat_infos.append(info)
        for ti in range(len(textures)):
            if ti not in used_tex:
                self.add("INFO", "TEX_UNUSED", "texture[%d] 未被材质引用" % ti)
        for ii, im in enumerate(img_infos):
            if not im["used"]:
                self.add("INFO", "IMG_UNUSED", "image[%d](%s) 未被纹理引用" % (ii, im["name"]))
        for mi, m in enumerate(mat_infos):
            if not m["used"]:
                self.add("INFO", "MAT_UNUSED", "material[%d](%s) 未被网格引用" % (mi, m["name"]))
        self.report["materials"] = mat_infos
        self.report["images"] = img_infos
        self.report["counts"] = {
            "nodes": len(g.get("nodes", [])), "meshes": len(g.get("meshes", [])),
            "materials": len(materials), "textures": len(textures),
            "images": len(images), "skins": len(g.get("skins", [])),
            "accessors": len(g.get("accessors", [])),
            "animations": len(g.get("animations", [])),
        }
        asset = g.get("asset", {})
        self.report["asset"] = {"version": asset.get("version"),
                                "generator": asset.get("generator", "")}
        self.report["extensions_used"] = g.get("extensionsUsed", [])

    # ---------- VRM ----------
    def check_vrm(self):
        g = self.gltf
        ext = g.get("extensions", {})
        if "VRMC_vrm" in ext:
            self.check_vrm1(ext)
        elif "VRM" in ext:
            self.check_vrm0(ext["VRM"])
        else:
            self.add("WARN", "NOT_VRM", "未找到 VRM/VRMC_vrm 扩展，按普通 glTF 检查")
            self.report["vrm"] = {"version": "none"}

    def _humanoid(self, bones_map, label):
        """bones_map: {boneName: nodeIndex}"""
        nodes = self.gltf.get("nodes", [])
        missing = [b for b in REQUIRED_HUMANOID if b not in bones_map]
        if missing:
            self.add("ERROR", "HUMANOID_MISSING",
                     "%s 缺必需骨骼：%s" % (label, ", ".join(missing)))
        bad = []
        for bone, nidx in bones_map.items():
            if not (isinstance(nidx, int) and 0 <= nidx < len(nodes)):
                bad.append("%s->%r" % (bone, nidx))
        if bad:
            self.add("ERROR", "HUMANOID_REF",
                     "%s 节点引用无效：%s" % (label, ", ".join(bad)))
        return {"count": len(bones_map), "missing_required": missing,
                "invalid_refs": bad}

    def _morph_bind_check(self, mesh_idx, morph_idx, where, weight=None, wmax=1.0):
        meshes = self.gltf.get("meshes", [])
        if not (0 <= mesh_idx < len(meshes)):
            self.add("ERROR", "BIND_MESH", "%s 引用无效 mesh 索引 %r" % (where, mesh_idx))
            return False
        ok = True
        for pi, prim in enumerate(meshes[mesh_idx].get("primitives", [])):
            ntargets = len(prim.get("targets", []))
            if not (0 <= morph_idx < ntargets):
                self.add("ERROR", "BIND_MORPH",
                         "%s morph 索引 %d 超出 mesh[%d].prim[%d] 形态键数 %d"
                         % (where, morph_idx, mesh_idx, pi, ntargets))
                ok = False
        if weight is not None and not (0 <= weight <= wmax):
            self.add("WARN", "BIND_WEIGHT", "%s 权重 %r 超出 [0,%g]" % (where, weight, wmax))
        return ok

    def check_vrm0(self, v):
        g = self.gltf
        meta = v.get("meta", {})
        info = {"version": "0.x", "specVersion": v.get("specVersion", ""),
                "meta": {k: meta.get(k) for k in
                         ("title", "author", "licenseName", "allowedUserName",
                          "commercialUssageName", "sexualUssageName",
                          "violentUssageName", "otherPermissionUrl")}}
        if not meta.get("title"):
            self.add("WARN", "META_TITLE", "VRM meta.title 缺失")
        if not meta.get("author"):
            self.add("WARN", "META_AUTHOR", "VRM meta.author 缺失")
        if not meta.get("licenseName"):
            self.add("WARN", "META_LICENSE", "VRM meta.licenseName 缺失（再分发需许可依据）")
        # humanoid
        hb = {}
        for entry in v.get("humanoid", {}).get("humanBones", []):
            bone = entry.get("bone")
            if bone in hb:
                self.add("WARN", "HUMANOID_DUP", "humanoid 骨骼 %s 重复定义" % bone)
            hb[bone] = entry.get("node")
        info["humanoid"] = self._humanoid(hb, "humanoid")
        # 表情
        groups = v.get("blendShapeMaster", {}).get("blendShapeGroups", [])
        exprs = []
        presets_raw = set()
        presets = set()
        bind_total = 0
        bind_bad = 0
        for gi, grp in enumerate(groups):
            preset_raw = grp.get("presetName", "unknown")
            preset = VRM0_PRESET_ALIASES.get(preset_raw, preset_raw)
            presets_raw.add(preset_raw)
            presets.add(preset)
            binds = grp.get("binds", [])
            bad = 0
            for b in binds:
                where = "表情[%s] bind" % grp.get("name", gi)
                if not self._morph_bind_check(b.get("mesh", -1), b.get("index", -1),
                                              where, b.get("weight"), 100.0):
                    bad += 1
            for mv in grp.get("materialValues", []):
                mname = mv.get("materialName")
                if mname and not any(m.get("name") == mname for m in g.get("materials", [])):
                    self.add("WARN", "BIND_MAT",
                             "表情[%s] materialValues 引用不存在的材质 %s"
                             % (grp.get("name", gi), mname))
            bind_total += len(binds)
            bind_bad += bad
            if not binds and preset not in LOOK_PRESETS and preset != "unknown":
                self.add("WARN", "EXPR_EMPTY",
                         "表情[%s](preset=%s) 无任何 morph/material 绑定，运行时不会产生效果"
                         % (grp.get("name", gi), preset))
            exprs.append({"name": grp.get("name", ""), "preset": preset,
                          "preset_raw": preset_raw,
                          "binds": len(binds), "invalid_binds": bad,
                          "isBinary": grp.get("isBinary", False)})
        missing = [p for p in VRM0_PRESETS if p not in presets]
        if missing:
            self.add("WARN", "EXPR_PRESET_MISSING",
                     "缺少标准表情 preset（已按 three-vrm 兼容映射归一化）：%s"
                     % ", ".join(missing))
        info["expressions"] = {"count": len(groups), "items": exprs,
                               "binds_total": bind_total, "binds_invalid": bind_bad,
                               "presets_raw": sorted(presets_raw),
                               "presets_normalized": sorted(presets),
                               "missing_presets": missing}
        # 弹簧骨
        sec = v.get("secondaryAnimation", {})
        bone_groups = sec.get("boneGroups", [])
        collider_groups = sec.get("colliderGroups", [])
        springs = []
        spring_bone_total = 0
        referenced_cg = set()
        for gi, grp in enumerate(bone_groups):
            bones = grp.get("bones", [])
            # VRM 0.x records spring roots. Child nodes form the actual chains.
            pending = list(bones)
            descendants = set()
            while pending:
                idx = pending.pop()
                if idx in descendants or not (0 <= idx < len(g.get("nodes", []))):
                    continue
                descendants.add(idx)
                pending.extend(g["nodes"][idx].get("children", []))
            spring_bone_total += len(descendants)
            bad_nodes = [b for b in bones if not (0 <= b < len(g.get("nodes", [])))]
            if bad_nodes:
                self.add("ERROR", "SPRING_NODE",
                         "弹簧骨组[%d] 含无效节点索引 %r" % (gi, bad_nodes))
            if not bones:
                self.add("WARN", "SPRING_EMPTY", "弹簧骨组[%d] 骨骼列表为空" % gi)
            bad_cg = [c for c in grp.get("colliderGroups", [])
                      if not (0 <= c < len(collider_groups))]
            if bad_cg:
                self.add("ERROR", "SPRING_CG_REF",
                         "弹簧骨组[%d] 引用无效碰撞组 %r" % (gi, bad_cg))
            referenced_cg.update(c for c in grp.get("colliderGroups", [])
                                 if 0 <= c < len(collider_groups))
            stiff = grp.get("stiffiness", grp.get("stiffness"))
            if stiff is not None and not (0 <= stiff <= 1):
                self.add("INFO", "SPRING_PARAM_RANGE",
                         "弹簧骨组[%d](%s) stiffness=%g 超出 UniVRM 常规 0–1 范围"
                         "（three-vrm 按原值使用，手感需实机确认）"
                         % (gi, grp.get("comment", ""), stiff))
            if not grp.get("colliderGroups"):
                self.add("INFO", "SPRING_NO_COLLIDER",
                         "弹簧骨组[%d](%s) 未配置碰撞组（穿模风险需实机确认）"
                         % (gi, grp.get("comment", "")))
            center = grp.get("center", -1)
            if center is not None and center != -1:
                self.check_node_ref(center, "弹簧骨组[%d].center" % gi)
            unreachable = [b for b in bones
                           if 0 <= b < len(g.get("nodes", [])) and b not in self.reachable]
            if unreachable:
                self.add("WARN", "SPRING_UNREACHABLE",
                         "弹簧骨组[%d] 有 %d 根骨不在场景图中" % (gi, len(unreachable)))
            springs.append({"index": gi, "comment": grp.get("comment", ""),
                            "roots": len(bones), "bones": len(descendants),
                            "collider_groups": grp.get("colliderGroups", []),
                            "hitRadius": grp.get("hitRadius"),
                            "stiffness": grp.get("stiffiness", grp.get("stiffness")),
                            "gravityPower": grp.get("gravityPower"),
                            "dragForce": grp.get("dragForce")})
        colliders = []
        collider_total = 0
        for ci, cg in enumerate(collider_groups):
            nidx = cg.get("node")
            self.check_node_ref(nidx, "碰撞组[%d].node" % ci)
            cs = cg.get("colliders", [])
            collider_total += len(cs)
            for k, c in enumerate(cs):
                r = c.get("radius")
                if r is None or r <= 0:
                    self.add("WARN", "COLLIDER_RADIUS",
                             "碰撞组[%d].collider[%d] radius 无效 %r" % (ci, k, r))
            colliders.append({"index": ci, "node": nidx,
                              "node_name": self.node_name(nidx) if isinstance(nidx, int) else "",
                              "count": len(cs)})
        unused_cg = [i for i in range(len(collider_groups)) if i not in referenced_cg]
        if unused_cg:
            self.add("INFO", "COLLIDER_UNUSED",
                     "%d/%d 个碰撞组已定义但未被任何弹簧骨组引用：%s"
                     % (len(unused_cg), len(collider_groups),
                        ", ".join("[%d]%s" % (i, self.node_name(collider_groups[i].get("node", -1)))
                                  for i in unused_cg)))
        info["spring_bones"] = {"groups": springs, "bone_total": spring_bone_total,
                                "collider_groups": colliders,
                                "collider_total": collider_total,
                                "collider_groups_unused": unused_cg}
        # lookAt / firstPerson
        has_look = any(e["preset"] in LOOK_PRESETS for e in exprs)
        fp = v.get("firstPerson") or {}
        look_present = fp.get("lookAtTypeName") in {"Bone", "BlendShape"}
        if has_look and not look_present:
            self.add("WARN", "LOOKAT_MISSING",
                     "VRM 0.x 的 firstPerson 未声明有效的 lookAtTypeName，需要实测视线")
        info["lookAt"] = {"present": look_present,
                          "type": fp.get("lookAtTypeName")}
        info["firstPerson"] = {"present": bool(fp),
                               "meshAnnotations": len(fp.get("meshAnnotations", []))}
        self.report["vrm"] = info

    def check_vrm1(self, ext):
        g = self.gltf
        v = ext["VRMC_vrm"]
        meta = v.get("meta", {})
        info = {"version": "1.0", "specVersion": v.get("specVersion", ""),
                "meta": {k: meta.get(k) for k in
                         ("name", "authors", "licenseUrl", "avatarPermission",
                          "commercialUsage", "creditNotation", "allowRedistribution")}}
        if not meta.get("name"):
            self.add("WARN", "META_TITLE", "VRM meta.name 缺失")
        if not meta.get("authors"):
            self.add("WARN", "META_AUTHOR", "VRM meta.authors 缺失")
        if not meta.get("licenseUrl"):
            self.add("WARN", "META_LICENSE", "VRM meta.licenseUrl 缺失（再分发需许可依据）")
        hb = {}
        for bone, entry in v.get("humanoid", {}).get("humanBones", {}).items():
            hb[bone] = entry.get("node")
        info["humanoid"] = self._humanoid(hb, "humanoid")
        # 表情
        exprs_obj = v.get("expressions", {})
        items = []
        presets = set()
        bind_total = 0
        bind_bad = 0
        entries = dict(exprs_obj.get("preset", {}))
        entries.update(exprs_obj.get("custom", {}))
        for name, expr in entries.items():
            if name in exprs_obj.get("preset", {}):
                presets.add(name)
            binds = expr.get("morphTargetBinds", [])
            bad = 0
            for b in binds:
                nidx = b.get("node", -1)
                where = "表情[%s] bind(node=%s)" % (name, nidx)
                nodes = g.get("nodes", [])
                if not (0 <= nidx < len(nodes)) or "mesh" not in nodes[nidx]:
                    self.add("ERROR", "BIND_NODE", "%s 节点无效或无 mesh" % where)
                    bad += 1
                    continue
                if not self._morph_bind_check(nodes[nidx]["mesh"], b.get("index", -1),
                                              where, b.get("weight"), 1.0):
                    bad += 1
            bind_total += len(binds)
            bind_bad += bad
            items.append({"name": name, "preset": name if name in presets else "custom",
                          "binds": len(binds), "invalid_binds": bad})
        missing = [p for p in VRM1_PRESETS if p not in presets]
        if missing:
            self.add("WARN", "EXPR_PRESET_MISSING",
                     "缺少标准表情 preset：%s" % ", ".join(missing))
        info["expressions"] = {"count": len(entries), "items": items,
                               "binds_total": bind_total, "binds_invalid": bind_bad,
                               "missing_presets": missing}
        # 弹簧骨（独立扩展）
        sb = ext.get("VRMC_springBone")
        if sb is None:
            self.add("INFO", "SPRING_EXT_MISSING", "无 VRMC_springBone 扩展（头发/裙摆无物理）")
            info["spring_bones"] = {"groups": [], "bone_total": 0,
                                    "collider_groups": [], "collider_total": 0}
        else:
            nodes = g.get("nodes", [])
            colliders_def = sb.get("colliders", [])
            cgroups_def = sb.get("colliderGroups", [])
            collider_total = 0
            for ci, c in enumerate(colliders_def):
                self.check_node_ref(c.get("node"), "collider[%d].node" % ci)
                shape = c.get("shape", {})
                s = shape.get("sphere") or shape.get("capsule") or {}
                r = s.get("radius")
                if r is None or r <= 0:
                    self.add("WARN", "COLLIDER_RADIUS", "collider[%d] radius 无效 %r" % (ci, r))
                collider_total += 1
            for gi, cg in enumerate(cgroups_def):
                for ref in cg.get("colliders", []):
                    if not (0 <= ref < len(colliders_def)):
                        self.add("ERROR", "CG_REF",
                                 "colliderGroup[%d] 引用无效 collider %r" % (gi, ref))
            springs = []
            bone_total = 0
            for si, spring in enumerate(sb.get("springs", [])):
                joints = spring.get("joints", [])
                bone_total += len(joints)
                for j in joints:
                    self.check_node_ref(j.get("node"), "spring[%d].joint" % si)
                for ref in spring.get("colliderGroups", []):
                    if not (0 <= ref < len(cgroups_def)):
                        self.add("ERROR", "SPRING_CG_REF",
                                 "spring[%d] 引用无效碰撞组 %r" % (si, ref))
                if not spring.get("colliderGroups"):
                    self.add("INFO", "SPRING_NO_COLLIDER",
                             "spring[%d](%s) 未配置碰撞组" % (si, spring.get("name", "")))
                springs.append({"index": si, "name": spring.get("name", ""),
                                "bones": len(joints),
                                "collider_groups": spring.get("colliderGroups", [])})
            info["spring_bones"] = {"groups": springs, "bone_total": bone_total,
                                    "collider_groups": [
                                        {"index": i, "name": cg.get("name", ""),
                                         "count": len(cg.get("colliders", []))}
                                        for i, cg in enumerate(cgroups_def)],
                                    "collider_total": collider_total}
        info["lookAt"] = {"present": "lookAt" in v,
                          "type": v.get("lookAt", {}).get("lookAtTypeName")}
        fp = v.get("firstPerson", {})
        info["firstPerson"] = {"present": bool(fp),
                               "meshAnnotations": len(fp.get("meshAnnotations", []))}
        self.report["vrm"] = info

    # ---------- 几何指纹（供跨文件对比） ----------
    def collect_hashes(self):
        g = self.gltf
        gh = {}
        for mi, mesh in enumerate(g.get("meshes", [])):
            name = mesh.get("name", "<mesh%d>" % mi)
            prims = {}
            for pi, prim in enumerate(mesh.get("primitives", [])):
                entry = {}
                attrs = prim.get("attributes", {})
                if "POSITION" in attrs:
                    a = self.accessor_array(attrs["POSITION"])
                    entry["position"] = hashlib.sha256(a.tobytes()).hexdigest() if a else None
                if "indices" in prim:
                    a = self.accessor_array(prim["indices"])
                    entry["indices"] = hashlib.sha256(a.tobytes()).hexdigest() if a else None
                morphs = []
                for tgt in prim.get("targets", []):
                    if "POSITION" in tgt:
                        a = self.accessor_array(tgt["POSITION"])
                        morphs.append(hashlib.sha256(a.tobytes()).hexdigest() if a else None)
                    else:
                        morphs.append(None)
                entry["morphs"] = morphs
                prims["prim%d" % pi] = entry
            gh[name] = prims
        self.report["geometry_hashes"] = gh
        img_hashes = []
        for img in g.get("images", []):
            data = b""
            if "bufferView" in img:
                bv = g["bufferViews"][img["bufferView"]]
                s = bv.get("byteOffset", 0)
                data = self.bin[s: s + bv.get("byteLength", 0)]
            img_hashes.append(hashlib.sha256(data).hexdigest())
        self.report["image_hashes"] = img_hashes

    # ---------- 汇总 ----------
    def run(self):
        self.parse()
        self.check_bounds()
        self.check_nodes()
        self.check_meshes()
        self.check_skins()
        self.check_materials()
        self.check_vrm()
        self.collect_hashes()
        if self.sparse_seen:
            self.add("INFO", "SPARSE",
                     "%d 个 accessor 使用 sparse 编码，已跳过其数值扫描（结构与引用检查仍执行）"
                     % len(self.sparse_seen))
        self.findings.sort(key=lambda f: SEV_ORDER[f.severity])
        self.report["findings"] = [f.as_dict() for f in self.findings]
        self.report["summary"] = {
            "errors": sum(1 for f in self.findings if f.severity == "ERROR"),
            "warnings": sum(1 for f in self.findings if f.severity == "WARN"),
            "infos": sum(1 for f in self.findings if f.severity == "INFO"),
        }
        return self.report


def render_text(r):
    lines = []
    p = lines.append
    p("=" * 72)
    p("文件: %s" % r["file"])
    p("大小: %s 字节   SHA-256: %s" % (format(r["size_bytes"], ","), r["sha256"]))
    ch = ", ".join("%s %sB" % (c["type"], format(c["length"], ","))
                   for c in r["container"]["chunks"])
    p("容器: GLB v%d（%s）" % (r["container"]["glb_version"], ch))
    p("glTF: asset %s, generator=%s" % (r["asset"]["version"], r["asset"]["generator"]))
    p("扩展: %s" % ", ".join(r["extensions_used"]))
    c = r["counts"]
    p("规模: 节点%d 网格%d 材质%d 纹理%d 图片%d skin%d 动画%d | 三角形总数 %s"
      % (c["nodes"], c["meshes"], c["materials"], c["textures"], c["images"],
         c["skins"], c["animations"], format(r["total_triangles"], ",")))
    v = r.get("vrm", {})
    if v.get("version") != "none":
        meta = v.get("meta", {})
        p("VRM %s (spec %s)  meta: %s" % (v["version"], v.get("specVersion", "?"),
                                          json.dumps(meta, ensure_ascii=False)))
        h = v.get("humanoid", {})
        p("Humanoid: %d 骨, 必需缺失=%s, 无效引用=%s"
          % (h.get("count", 0), h.get("missing_required") or "无",
             h.get("invalid_refs") or "无"))
        e = v.get("expressions", {})
        p("表情: %d 组, morph 绑定 %d 条（无效 %d）, 缺失 preset=%s"
          % (e.get("count", 0), e.get("binds_total", 0), e.get("binds_invalid", 0),
             e.get("missing_presets") or "无"))
        sb = v.get("spring_bones", {})
        p("弹簧骨: %d 组共 %d 骨, 碰撞组 %d（碰撞体 %d, 未被引用 %d）"
          % (len(sb.get("groups", [])), sb.get("bone_total", 0),
             len(sb.get("collider_groups", [])), sb.get("collider_total", 0),
             len(sb.get("collider_groups_unused", []))))
        p("lookAt: %s(%s)  firstPerson: %s(%d 条 mesh 标注)"
          % (v.get("lookAt", {}).get("present"), v.get("lookAt", {}).get("type"),
             v.get("firstPerson", {}).get("present"),
             v.get("firstPerson", {}).get("meshAnnotations", 0)))
    p("-" * 72)
    p("逐网格:")
    for m in r["meshes"]:
        for pi, prim in enumerate(m["primitives"]):
            p("  [%d] %-28s prim%d  三角%7s  顶点%7s  形态键%3d  材质=%s%s"
              % (m["index"], m["name"], pi, format(prim["triangles"], ","),
                 format(prim["vertices"], ","), prim["morph_targets"],
                 prim["material"],
                 ("  退化%d" % prim["degenerate_triangles"])
                 if prim.get("degenerate_triangles") else ""))
    p("Skin: " + "; ".join("%s 关节%d IBM=%s 用于[%s]"
                            % (s["name"], s["joints"], s["ibm"],
                               ", ".join(s.get("used_by_meshes", [])))
                            for s in r["skins"]))
    p("材质:")
    for m in r["materials"]:
        tex = ", ".join("%s=%s" % (k, t["size"]) for k, t in m["textures"].items())
        p("  [%2d] %-30s %-22s alpha=%-8s double=%s %s"
          % (m["index"], m["name"], m["shader"], m["alphaMode"],
             m["doubleSided"], tex))
    p("图片:")
    for im in r["images"]:
        size = ("%dx%d" % (im["width"], im["height"])) if "width" in im else "?"
        p("  [%2d] %-24s %-10s %-10s %s%s"
          % (im["index"], im["name"] or "-", im.get("mimeType", "?"), size,
             format(im.get("bytes", 0), ",") + "B",
             "" if im["used"] else "  (未引用)"))
    p("-" * 72)
    s = r["summary"]
    p("缺陷清单: ERROR %d / WARN %d / INFO %d" % (s["errors"], s["warnings"], s["infos"]))
    for f in r["findings"]:
        p("  [%s] %s: %s" % (f["severity"], f["code"], f["message"]))
    if not r["findings"]:
        p("  （无）")
    p("注意: 以上为静态文件检查。字段存在不等于眨眼/口型/弹簧物理/动作已在运行时验证。")
    return "\n".join(lines)


def geometry_diff(inspectors):
    """对两个已解析文件做几何/贴图级差异检测（仅当结构同名同规模时有意义）。"""
    a, b = inspectors
    ra, rb = a.report, b.report
    lines = ["", "-" * 72, "几何级差异（--diff-geometry，静态数据对比，非视觉效果验证）"]
    ga, gb = ra.get("geometry_hashes", {}), rb.get("geometry_hashes", {})
    for name in sorted(set(ga) | set(gb)):
        if name not in ga or name not in gb:
            lines.append("  网格 %s: 仅存在于 %s" % (name, "A" if name in ga else "B"))
            continue
        pa, pb = ga[name], gb[name]
        for pk in sorted(set(pa) | set(pb)):
            ea, eb = pa.get(pk, {}), pb.get(pk, {})
            changes = []
            for key in ("position", "indices"):
                if ea.get(key) != eb.get(key):
                    changes.append(key)
            ma, mb = ea.get("morphs", []), eb.get("morphs", [])
            if len(ma) != len(mb):
                changes.append("形态键数 %d→%d" % (len(ma), len(mb)))
            else:
                changed = [i for i in range(len(ma)) if ma[i] != mb[i]]
                if changed:
                    changes.append("形态键变更 %d 个%s" % (
                        len(changed),
                        ("(索引" + ",".join(map(str, changed[:12])) +
                         ("…" if len(changed) > 12 else "") + ")") if len(changed) <= 57 else ""))
            if changes:
                detail = ""
                if "position" in changes:
                    # 计算最大绝对位移（要求顶点数一致）
                    try:
                        mesh_a = next(m for m in a.gltf["meshes"]
                                      if m.get("name") == name)
                        mesh_b = next(m for m in b.gltf["meshes"]
                                      if m.get("name") == name)
                        pi = int(pk[4:])
                        aa = a.accessor_array(mesh_a["primitives"][pi]["attributes"]["POSITION"])
                        bb = b.accessor_array(mesh_b["primitives"][pi]["attributes"]["POSITION"])
                        if aa and bb and len(aa) == len(bb):
                            diffs = [abs(x - y) for x, y in zip(aa, bb)]
                            nz = sum(1 for d in diffs if d > 1e-9)
                            detail = "；POSITION 最大位移 %.6f，变更分量 %d/%d" % (
                                max(diffs), nz, len(diffs))
                        else:
                            detail = "；顶点数不同，无法逐点比较"
                    except Exception as exc:
                        detail = "；逐点比较失败(%s)" % exc
                lines.append("  %s %s: %s%s" % (name, pk, ", ".join(changes), detail))
    ia, ib = ra.get("image_hashes", []), rb.get("image_hashes", [])
    if len(ia) == len(ib):
        changed = [i for i in range(len(ia)) if ia[i] != ib[i]]
        if changed:
            for i in changed:
                nm = ra["images"][i].get("name", "")
                lines.append("  贴图变更: image[%d](%s)" % (i, nm))
        else:
            lines.append("  贴图: 全部逐字节一致")
    else:
        lines.append("  贴图数量不同: %d vs %d" % (len(ia), len(ib)))
    if len(lines) == 3:
        lines.append("  几何与贴图逐字节一致（无差异）")
    return "\n".join(lines)


def compare(reports):
    lines = ["", "=" * 72, "对比摘要（%d 个文件）" % len(reports)]
    base = reports[0]
    keys = [("size_bytes", "文件大小"), ("total_triangles", "三角形总数")]
    for r in reports:
        lines.append("  %s  %s  %s" % (Path(r["file"]).name, r["sha256"][:16] + "…",
                                       format(r["size_bytes"], ",")))
    if len({r["sha256"] for r in reports}) < len(reports):
        lines.append("  * 存在内容完全相同的文件（SHA-256 一致）")
    for key, label in keys:
        vals = [r.get(key) for r in reports]
        lines.append("  %s: %s%s" % (label, " vs ".join(format(x, ",") for x in vals),
                                     "（一致）" if len(set(vals)) == 1 else "（有差异）"))
    count_keys = ["nodes", "meshes", "materials", "textures", "images", "skins", "animations"]
    diff_rows = []
    for key in count_keys:
        vals = [r["counts"][key] for r in reports]
        if len(set(vals)) > 1:
            diff_rows.append("  %s: %s" % (key, " vs ".join(map(str, vals))))
    lines.append("  计数差异: " + ("; ".join(diff_rows) if diff_rows else "无"))

    def names(r, path):
        cur = r
        for k in path:
            cur = cur.get(k, {}) if isinstance(cur, dict) else {}
        return cur

    for label, getter in [
        ("网格", lambda r: {m["name"]: m["triangles"] for m in r["meshes"]}),
        ("材质", lambda r: {m["name"]: m["shader"] for m in r["materials"]}),
        ("表情", lambda r: {e["name"]: e["binds"] for e in
                           r.get("vrm", {}).get("expressions", {}).get("items", [])}),
        ("弹簧骨组", lambda r: {str(g["index"]) + ":" + str(g.get("comment", g.get("name", ""))):
                               (g["bones"], g.get("collider_groups"), g.get("stiffness"), g.get("dragForce"))
                               for g in r.get("vrm", {}).get("spring_bones", {}).get("groups", [])}),
    ]:
        maps = [getter(r) for r in reports]
        allkeys = set().union(*[set(m) for m in maps])
        rows = []
        for k in sorted(allkeys):
            vals = [m.get(k) for m in maps]
            if len(set(map(str, vals))) > 1:
                rows.append("    %s: %s" % (k, " vs ".join(str(v) for v in vals)))
        lines.append("  %s差异: %s" % (label, "无" if not rows else ""))
        lines.extend(rows)
    # 表情 preset / humanoid 差异
    for label, path in [("缺失preset", ("vrm", "expressions", "missing_presets")),
                        ("humanoid缺失", ("vrm", "humanoid", "missing_required"))]:
        vals = [names(r, path) for r in reports]
        if len(set(map(str, vals))) > 1:
            lines.append("  %s: %s" % (label, " vs ".join(str(v) for v in vals)))
    lines.append("  缺陷数: " + " vs ".join(
        "E%d/W%d/I%d" % (r["summary"]["errors"], r["summary"]["warnings"], r["summary"]["infos"])
        for r in reports))
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description="VRM/GLB 只读资产检查器（标准库，无外部依赖）")
    ap.add_argument("files", nargs="+", help="本地 VRM/GLB 路径，可传多个进行对比")
    ap.add_argument("--json", action="store_true", help="输出 JSON（供脚本复测）")
    ap.add_argument("--strict", action="store_true", help="存在 ERROR 时退出码 1")
    ap.add_argument("--diff-geometry", action="store_true",
                    help="恰好两个文件时，额外做几何/贴图逐字节差异与最大位移对比")
    args = ap.parse_args(argv)
    reports = []
    inspectors = []
    failed = False
    for f in args.files:
        try:
            insp = Inspector(f)
            insp.run()
            inspectors.append(insp)
            reports.append(insp.report)
        except Exception as exc:
            failed = True
            print("无法解析 %s: %s" % (f, exc), file=sys.stderr)
    if not reports:
        return 2
    if args.json:
        out = {"files": reports}
        if len(reports) > 1:
            out["comparison_note"] = "逐字段对比见各文件 report；sha256 相同即内容一致"
        print(json.dumps(out, ensure_ascii=False, indent=1))
    else:
        for r in reports:
            print(render_text(r))
        if len(reports) > 1:
            print(compare(reports))
        if args.diff_geometry:
            if len(inspectors) == 2:
                print(geometry_diff(inspectors))
            else:
                print("--diff-geometry 需要恰好 2 个可解析文件", file=sys.stderr)
    if failed:
        return 2
    if args.strict and any(r["summary"]["errors"] for r in reports):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
