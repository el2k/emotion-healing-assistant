"""Procedural v2 candidate for Yui Summer. Run in Blender 4.5.3.
Uses the bundled Alice Chan Uniform by edisonlee55. Output is CC BY-SA 4.0.
Candidate only: does not overwrite frontend/public/models/yui-summer.vrm.
"""

import hashlib, json, struct, sys
import numpy as np
from pathlib import Path
root = Path(__file__).resolve().parents[2]
source = root / 'frontend/public/models/alice-chan-uniform.vrm'
output = root / '.temp/avatars/yui-summer-v2.vrm'
atelier = '--atelier' in sys.argv
if atelier:
    output = root / '.temp/avatars/yui-summer-v2.1.vrm'
raw = source.read_bytes()
if hashlib.sha256(raw).hexdigest() != 'f04f0585aa73d47843ffe1a3042e776d679e345a3d7301c349f4d81e641b19bd':
    raise ValueError('Unexpected Alice Chan base mesh. Indices in this recipe require the original asset.')
output.parent.mkdir(parents=True, exist_ok=True)
n = struct.unpack_from('<I', raw, 12)[0]
g = json.loads(raw[20:20 + n])
data = raw[28 + n:]

def acc(i):
    a = g['accessors'][i]
    b = g['bufferViews'][a['bufferView']]
    return np.frombuffer(data, dtype={5126: 'f', 5123: 'H', 5125: 'I', 5121: 'B'}[a['componentType']], offset=b.get('byteOffset', 0) + a.get('byteOffset', 0), count=a['count'] * {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4, 'MAT4': 16}[a['type']]).reshape(a['count'], -1)
from math import cos, sin, pi, tau, exp, sqrt
from collections import defaultdict
ext = g['extensions']['VRM']
ext['meta'].update(title='Yui - Sunny Summer v2 candidate (Alice Chan adaptation)', version='2.0-candidate', author='edisonlee55 (Alice Chan) / Yui summer adaptation', reference='https://github.com/yuna0x0/AliceChan/releases/tag/v1.0.4', otherPermissionUrl='https://creativecommons.org/licenses/by-sa/4.0/')
ext['meta'].pop('texture')
if atelier:
    ext['meta'].update(title='Yui - Sunny Summer (Alice Chan adaptation)', version='2.1')
g['asset']['copyright'] = 'Adapted from Alice Chan Uniform by edisonlee55. CC BY-SA 4.0. New outfit, hair, mesh and shading.'
bins = [data[b.get('byteOffset', 0):b.get('byteOffset', 0) + b['byteLength']] for b in g['bufferViews']]

def buf(a, kind='f', target=34962):
    a = np.asarray(a, dtype=kind)
    if a.ndim == 1:
        a = a[:, None]
    b = len(bins)
    bins.append(a.tobytes())
    g['bufferViews'].append(dict(buffer=0, byteLength=a.nbytes, target=target))
    g['accessors'].append(dict(bufferView=b, componentType={'f': 5126, 'H': 5123}[kind], count=len(a), type={1: 'SCALAR', 2: 'VEC2', 3: 'VEC3', 4: 'VEC4', 16: 'MAT4'}[a.shape[1]], min=a.min(0).tolist(), max=a.max(0).tolist()))
    return len(g['accessors']) - 1

def idx(a):
    return buf(np.array(a).flatten(), 'H', 34963)

def unit(x):
    return x / np.maximum(np.linalg.norm(x, axis=-1, keepdims=True), 1e-10)

def rgb(s):
    return (np.array(bytes2list(s)) / 255) ** 2.2

def bytes2list(s):
    return list(bytes.fromhex(s))

def material(name, rough):
    i = len(g['materials'])
    g['materials'].append(dict(name=name, doubleSided=True, pbrMetallicRoughness=dict(metallicFactor=0, roughnessFactor=rough)))
    ext['materialProperties'].append(dict(name=name, shader='VRM_USE_GLTFSHADER', renderQueue=2000, floatProperties={}, vectorProperties={}, textureProperties={}, keywordMap={}, tagMap={}))
    return i
cloth = material('Summer - cotton', 0.86)
hair = material('Chestnut - silk', 0.46)
skin = 8
ext['materialProperties'][8]['textureProperties'] = {}
ext['materialProperties'][8]['vectorProperties']['_Color'] = [1, 0.89, 0.84, 1]
ext['materialProperties'][8]['floatProperties']['_OutlineWidth'] = 0.025
g['materials'][8].pop('normalTexture')
g['materials'][8]['pbrMetallicRoughness'].pop('baseColorTexture')
g['materials'][8]['pbrMetallicRoughness']['baseColorFactor'] = [1, 0.77, 0.68, 1]
cotton = material('Pearl white', 0.9)
g['materials'][cotton]['emissiveFactor'] = [0.27, 0.3, 0.35]
g['skins'].pop()
white = rgb('fffaff')
navy = rgb('363c61') * 1.36
red = rgb('ce3041') * 1.5
brown = rgb('4d2d27') * 1.3
body = g['meshes'][1]['primitives']
shoe = body[6]
ext['materialProperties'][14]['vectorProperties']['_Color'] = [0.54, 0.44, 0.5, 1]
tri = acc(body[0]['indices']).reshape(-1, 3)
pos = acc(128)
centers = pos[tri].mean(1)
body[0]['indices'] = idx(tri[(centers[:, 1] < 0.8) | (centers[:, 1] > 1.285) | (abs(centers[:, 0]) > 0.45)])
body[0]['indices'] = idx(tri[(centers[:, 1] < 0.8) & (centers[:, 1] > 0.134) | (centers[:, 1] > 1.285) | (abs(centers[:, 0]) > 0.45)])
body[:] = [body[0], shoe, dict(attributes=body[0]['attributes'].copy(), material=cotton, indices=idx(tri[centers[:, 1] <= 0.134]), mode=4)]
g['meshes'][2]['primitives'] = []
g['nodes'][188]['skin'] = 1

# Set a light smile at rest
face = g['meshes'][0]['primitives'][0]
v = acc(0).copy()
v += acc(face['targets'][3]['POSITION']) * np.where(v[:, 1:2] < 1.412, 0.34, 0)

# Generate procedural material inputs as glTF buffer views.
import zlib

def texture(name, array):

    def chunk(typ, raw):
        return struct.pack('>I', len(raw)) + typ + raw + struct.pack('>I', zlib.crc32(typ + raw))
    a = np.clip(array, 0, 255).astype('uint8')
    h, w, c = a.shape
    png = b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 6 if c == 4 else 2, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(b''.join((b'\x00' + row.tobytes() for row in a)))) + chunk(b'IEND', b'')
    g['images'].append(dict(name=name, mimeType='image/png', bufferView=len(bins)))
    bins.append(png)
    g['bufferViews'].append(dict(buffer=0, byteLength=len(png)))
    g['textures'].append(dict(sampler=2, source=len(g['images']) - 1))
    return len(g['textures']) - 1

def uv(n):
    return np.mgrid[:n, :n] / n
rng = np.random.default_rng(589)
y, x = uv(512)
dx = (x % 0.5 - 0.25) / 0.112
dy = (y - 0.506) / 0.217
r = np.hypot(dx, dy)
phi = np.arctan2(dy, dx)
honey = np.clip(0.54 + 0.6 * dy, 0, 1)
honey *= np.clip((1 - r) * 6, 0, 1) * np.clip((np.hypot(dx * 1.32, dy + 0.05) - 0.42) * 9, 0, 1)
honey *= 0.94 + 0.085 * np.sin(phi * 43) + 0.05 * np.cos(phi * 29)
honey += 0.26 * np.exp(-((r - 0.57) / 0.057) ** 2) * np.clip(dy * 2, 0, 1)
iris = np.array([43, 22, 29]) + np.array([194, 118, 49]) * honey[:, :, None]
for xx, yy, rad in [(-0.42, -0.36, 0.135), (-0.26, -0.52, 0.046), (0.46, 0.46, 0.067), (-0.41, 0.57, 0.04)]:
    iris[np.hypot(dx - xx, dy - yy) < rad] = [255, 248, 221]
h = texture('Amber', np.dstack((iris, 255 * np.clip((1.03 - r) * 80, 0, 1))))
g['materials'][1]['pbrMetallicRoughness']['baseColorTexture']['index'] = h
ext['materialProperties'][1]['textureProperties'].update(_MainTex=h, _ShadeTexture=h)
warp = x + 0.005 * np.sin(y * 8 + 3 * np.sin(x * 18)) + 0.002 * np.sin(14 * y + 50 * x)
gloss = 0.2 * np.exp(-((y - 0.38 + 0.029 * np.sin(x * 28) + 0.016 * np.sin(54 * x)) / 0.052) ** 2) + 0.1 * np.exp(-((y - 0.33 + 0.01 * np.sin(x * 39)) / 0.014) ** 2)
strand = 200 + 12 * np.cos(2 * pi * warp * 28) + 11 * np.sin(2 * pi * warp * 64) + 10 * np.cos(2 * pi * warp * 99) + rng.normal(0, 9, 512)[(warp * 512).astype(int) % 512] + gloss * 340
strand *= 0.85 + 0.15 * np.sin(y * pi)
g['materials'][hair]['pbrMetallicRoughness']['baseColorTexture'] = dict(index=texture('Combed chestnut', np.stack([strand * 1.025, strand, strand * 0.99], axis=2)))
g['materials'][hair]['pbrMetallicRoughness']['roughnessFactor'] = 0.34
fabric = 250 + 4 * np.sin(x * 2 * pi * 110) + 4 * np.sin(y * 2 * pi * 114) + rng.normal(0, 6, x.shape)
t = texture('Cotton weave', np.dstack([fabric] * 3))
for m in (cloth, cotton):
    g['materials'][m]['pbrMetallicRoughness']['baseColorTexture'] = dict(index=t)
g['materials'][cotton]['emissiveFactor'] = [0.145, 0.16, 0.182]
brown = rgb('744c42') * 1.1
navy = rgb('393d5a') * 1.67
red = rgb('d43b3a') * 1.56
if atelier:
    brown = rgb('815548') * 1.14
    red = rgb('c33838') * 1.6
    g['materials'][hair]['pbrMetallicRoughness']['roughnessFactor'] = 0.41

# shape the eye region, preserving expression deltas

def sculpt(v):
    x, y, z = v.T
    f = np.exp(-((y - 1.442) / 0.042) ** 4) * np.clip((-z + 0.014) / 0.04, 0, 1)
    jaw = np.clip((1.405 - y) / 0.055, 0, 1) * np.clip((-z + 0.018) / 0.045, 0, 1)
    cheek = np.exp(-((abs(x) - 0.052) / 0.024) ** 2 - ((y - 1.421) / 0.02) ** 2) * np.clip((-z + 0.01) / 0.04, 0, 1)
    mouth = np.exp(-((y - 1.402) / 0.014) ** 2) * np.clip((-z + 0.008) / 0.035, 0, 1)
    nx = x * (1 + 0.037 * f) * (1 - 0.016 * jaw)
    ny = y + (y - 1.442) * 0.34 * f + 0.003 * f + 0.0018 * mouth * np.clip((abs(x) - 0.018) / 0.03, 0, 1) - 0.0012 * cheek
    nz = z - 0.002 * f - 0.0015 * cheek
    return np.stack([nx, ny, nz], 1)
for target in face['targets']:
    before = acc(target['POSITION'])
    bins[g['accessors'][target['POSITION']]['bufferView']] = (sculpt(v + before) - sculpt(v)).astype('f').tobytes()
v = sculpt(v)
for p in g['meshes'][0]['primitives']:
    p['attributes']['POSITION'] = buf(v) if p == face else face['attributes']['POSITION']

# curve interpolation

def smooth(ctrl, n=6):
    q = np.array([ctrl[0], *ctrl, ctrl[-1]])
    return np.array([0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t + (3 * b - a - 3 * c + d) * t ** 3) for a, b, c, d in zip(q, q[1:], q[2:], q[3:]) for t in np.arange(n) / n] + [q[-1]])

def mix(a, b, f):
    f = max(0, min(1, f))
    return [(a, 1 - f), (b, f)]

def spine(y):
    if y > 1.18:
        return mix(3, 4, (y - 1.18) / 0.08)
    if y > 1.03:
        return mix(2, 3, (y - 1.03) / 0.15)
    return mix(1, 2, (y - 0.9) / 0.13)
batches = defaultdict(lambda: [[], [], [], []])
uvsets = defaultdict(list)

def grid(mat, rows, wrap=True, reverse=False):
    verts, colors, weights, faces = batches[mat]
    n = len(rows[0])
    for i, row in enumerate(rows):
        start = len(verts)
        for j, (point, col, bone) in enumerate(row):
            x, y, z = point
            uvsets[mat].append([j / n, i / (len(rows) - 1)] if mat == hair else [(x + 0.45 * z) * 4, y * 4])
            verts.append(point)
            colors.append(col)
            weights.append([(bone, 1)] if type(bone) == int else bone)
            if i and (wrap or j < n - 1):
                a = start + j
                b = start + (j + 1) % n
                for tri in [[a - n, b - n, a], [b - n, b, a]]:
                    faces.append(tri[::-1] if reverse else tri)

def tube(mat, ctrl, col, bone, axis=(1, 0, 0), steps=5, sides=16, shine=0, twist=0):
    s = smooth(ctrl, steps)
    points = s[:, :3]
    tangent = unit(np.gradient(points, axis=0))
    right = unit(np.cross(tangent, axis))
    up = np.cross(right, tangent)
    rows = []
    for i, (p, r, h) in enumerate(zip(points, s[:, 3], s[:, 4])):
        t = i / (len(s) - 1)
        row = []
        for a in np.arange(sides) * tau / sides:
            if atelier:
                # Reset the radii at each sample so folds do not accumulate around the seam.
                r, h = s[i, 3:5]
            angle = a + twist * t
            if mat == cotton and abs(p[0]) > 0.123:
                r *= 1 + 0.022 * sin(9 * a + 3 * t) * sin(pi * t)
                h *= 1 + 0.02 * cos(11 * a + t) * sin(pi * t)
            if mat == cloth and col[0] > 0.48 and (p[1] < 1.27):
                h *= 1 + 0.26 * sin(4 * a + 2 * t)
            xyz = p + up[i] * cos(angle) * max(0.00015, r) + right[i] * sin(angle) * max(0.00015, h)
            val = 1 + shine * (0.11 * cos(4 * a) + 0.09 * cos(a * 7) + 0.32 * exp(-((t - 0.28 + 0.015 * cos(3 * a)) / 0.065) ** 2) + 0.26 * exp(-((t - 0.74) / 0.065) ** 2))
            if mat == cloth and col[0] > 0.48 and (p[1] < 1.27):
                val *= 0.8 + 0.16 * cos(4 * a + 2 * t) + 0.07 * cos(7 * a - 3 * t)
                if p[1] < 1.183:
                    xyz[1] += 0.007 * cos(a) * t
            if atelier and mat == hair:
                # Break up uniform cylindrical locks with shallow ridges and off-axis sheen.
                phase = 7 * a + 1.6 * sin(3 * t + 37 * p[0])
                xyz = p + (xyz - p) * (1 + 0.024 * sin(phase))
                val *= 0.97 + 0.07 * sin(phase) + 0.24 * exp(-((t - 0.36 - 0.05 * sin(3*a + p[0]*32)) / 0.035)**2)
            row.append((xyz, col * val, bone(t) if callable(bone) else bone))
        rows.append(row)
    grid(mat, rows)

def ring(mat, ctrl, col, bone, offset=0, pleat=0):
    rows = []
    for i, (y, w, d, z) in enumerate(ctrl):
        row = []
        for a in np.arange(144) * tau / 144:
            j = len(row) % 6
            f = 1 + pleat * [0.015, 0.013, 0.011, 0.009, -0.067, -0.058][j]
            hem = 0
            wrinkle = 0
            if mat == cotton and w > 0.08:
                v = (y - 1.005) * 5
                crease = sin(11 * a + 2 * sin(v * 2.3 + a * 3)) * 0.52 + 0.39 * cos(19 * a + v * 3.1) + 0.18 * sin(26 * a - v * 4)
                wrinkle = crease * exp(-((v - 0.22) / 0.32) ** 2) + 0.38 * sin(a * 8 + v * 8) * exp(-((v - 0.68) / 0.34) ** 2)
                f += 0.057 * wrinkle + 0.022 * exp(-((v - 0.21 - 0.08 * sin(a * 9)) / 0.051) ** 2)
                hem += 0.005 * cos(a * 5 + v) * exp(-v ** 2)
            if pleat:
                hem += (-0.02 + 0.022 * cos(a) + 0.003 * sin(4 * a)) * max(0, (0.95 - y) / 0.41)
                f += 0.013 * sin(4 * a) * (0.98 - y)
            c = col if not callable(col) else col(i)
            c = c * (1 - pleat * [0, 0.035, 0.08, 0.12, 0.56, 0.46][j] + 0.14 * wrinkle)
            row.append(([offset + w * sin(a) * f, y + hem, z + d * cos(a) * f], c, bone if type(bone) == int else bone(y, a)))
        rows.append(row)
    grid(mat, rows, reverse=ctrl[0][0] > ctrl[-1][0])

# skirt, waistband and shirt
ring(cloth, smooth([[1.018, 0.121, 0.101, -0.024], [0.96, 0.139, 0.118, -0.018], [0.872, 0.166, 0.126, -0.009], [0.77, 0.184, 0.14, 0.004], [0.66, 0.204, 0.152, 0.006], [0.54, 0.219, 0.164, 0.01]], 3), navy, lambda y, a: mix(1, 138 if sin(a) < 0 else 162, (0.89 - y) * 1.6), pleat=1)
ring(cloth, [[0.982, 0.137, 0.117, -0.021], [0.987, 0.139, 0.117, -0.021], [1.023, 0.132, 0.11, -0.022], [1.026, 0.129, 0.107, -0.022]], navy * 0.79, lambda y, a: spine(y))
ring(cotton, smooth([[1.008, 0.121, 0.096, -0.02], [1.035, 0.132, 0.107, -0.02], [1.08, 0.133, 0.109, -0.023], [1.145, 0.142, 0.114, -0.024], [1.184, 0.146, 0.116, -0.022], [1.23, 0.147, 0.102, -0.014], [1.277, 0.148, 0.081, 0.003], [1.299, 0.127, 0.067, 0.009], [1.316, 0.069, 0.05, 0.017], [1.317, 0.036, 0.035, 0.014]], 3), white, lambda y, a: spine(y))
for sign, upper, leg in [(-1, 101, 145), (1, 120, 169)]:

    def arm(x):
        return mix(upper, upper + 1, (x - 0.306) / 0.047)

    def sleeve(ctrl, c, steps=4):
        tube(cotton if c is white else cloth, [[sign * x, 1.274, z, r, r * 0.96] for x, r, z in ctrl], c, lambda t: mix(4, upper, min(1, t * 2 + 0.15)) if ctrl[0][0] < 0.1 else upper, (0, 1, 0), steps, 32)
    sleeve([[0.072, 0.03, 0.019], [0.122, 0.065, 0.023], [0.153, 0.064, 0.024], [0.204, 0.068, 0.024], [0.24, 0.061, 0.025], [0.257, 0.052, 0.025]], white)
    sleeve([[0.239, 0.061, 0.025], [0.242, 0.063, 0.025], [0.272, 0.057, 0.025], [0.274, 0.043, 0.025]], navy)
    for x in (0.247, 0.256):
        r = 0.0648 - (x - 0.242) * 0.18
        sleeve([[x, r, 0.025], [x + 0.0035, r - 0.0007, 0.025]], white, 1)
    ids = np.unique(tri)
    ids = ids[(pos[ids, 0] * sign > 0.478) & (pos[ids, 0] * sign < 0.484) & (pos[ids, 1] > 1.23)]
    _, unique = np.unique(pos[ids].round(5), axis=0, return_index=True)
    ids = ids[unique]
    angles = np.arctan2(pos[ids, 2] - 0.027, pos[ids, 1] - 1.274)
    ids = ids[np.argsort(angles)]
    angles = np.sort(angles)
    rows = []
    for x, r in smooth([[0.215, 0.041], [0.277, 0.037], [0.306, 0.034], [0.329, 0.032], [0.362, 0.035], [0.392, 0.033], [0.437, 0.027], [0.47, 0.021], [0.481, 0.02]], 3):
        row = []
        for j, a in zip(ids, angles):
            t = np.clip((x - 0.408) / 0.073, 0, 1)
            pt = (1 - t) * np.array([sign * x, 1.274 + r * cos(a), 0.025 + r * sin(a)]) + t * (pos[j] + [sign * (x - 0.481), 0, 0])
            row.append((pt, white, arm(x)))
        rows.append(row)
    grid(skin, rows, True, sign < 0)
    ring(cotton, [[0.105, 0.028, 0.032, 0.031], [0.125, 0.032, 0.039, 0.031], [0.14, 0.033, 0.039, 0.033], [0.148, 0.034, 0.04, 0.033], [0.16, 0.035, 0.04, 0.034], [0.164, 0.03, 0.035, 0.034]], white, lambda y, a: mix(leg, leg + 15, (0.124 - y) * 19), offset=sign * 0.078)
    top = [[0, 1.197, -0.149], [0.044, 1.215, -0.132], [0.088, 1.245, -0.099], [0.137, 1.296, -0.057], [0.151, 1.318, -0.006], [0.137, 1.325, 0.04], [0.131, 1.31, 0.079], [0.123, 1.25, 0.098], [0.124, 1.177, 0.092]]
    inner = [[0, 1.216, -0.143], [0.014, 1.242, -0.115], [0.027, 1.276, -0.085], [0.039, 1.324, -0.049], [0.052, 1.34, -0.01], [0.055, 1.34, 0.046], [0.047, 1.328, 0.073], [0.024, 1.337, 0.079], [0, 1.332, 0.078]]
    a = smooth(top)
    b = smooth(inner)

    def panel(lo, hi, c, depth):
        rows = []
        for i, (out, inside) in enumerate(zip(a, b)):
            row = []
            t = i / (len(a) - 1)
            for u in np.linspace(lo, hi, 9):
                p = inside * (1 - u) + out * u
                p[0] *= sign
                p[1] += depth * sin(pi * t)
                p[2] -= depth * cos(pi * t)
                row.append((p, c * (0.78 + 0.22 * sin(u * pi)) if c is navy else c, 4))
            rows.append(row)
        grid(cloth, rows, False, sign > 0)
    panel(0, 1, navy, 0)
    for u in (0.76, 0.881):
        panel(u, u + 0.043, white, 0.0021)
    for loop in [a, b]:
        grid(cloth, [[([x * sign, y - 0.002 * t, z + 0.007 * t * cos(pi * i / (len(loop) - 1))], navy * (1 - 0.24 * t), 4) for t in [0, 1]] for i, (x, y, z) in enumerate(loop)], False)
    if atelier:
        # A folded ribbon loop with a visible return, pinched pleats and a separate tail.
        loop = []
        for a0 in np.arange(48) * tau / 48:
            t = (1 - cos(a0)) * 0.5
            row = []
            for u in np.linspace(-1, 1, 17):
                crease = sin(2 * pi * u + 0.7 * t)
                x0 = 0.009 + 0.066*t + 0.008*t*u
                y0 = 1.211 + 0.012*sin(t*2.3) + (0.009 + 0.013*t)*u
                z0 = -0.161 + 0.013*t - 0.009*sin(a0) + 0.004*crease*(1.2-t)
                row.append(([sign*x0, y0, z0], red*(0.81 + 0.15*sin(a0) + 0.12*crease), 4))
            loop.append(row)
        grid(cloth, loop + [loop[0]], False, sign < 0)
        tail = []
        for t in np.linspace(0, 1, 28):
            row = []
            for u in np.linspace(-1, 1, 15):
                x0 = 0.008 + 0.026*t + 0.009*sin(pi*t) + (0.009 + 0.006*t)*u
                y0 = 1.207 - (0.097 + sign*0.006)*t + 0.008*u*t**5
                z0 = -0.157 + 0.016*t**3 - 0.006*sin(pi*t) + 0.002*cos(4*u + 2*t)
                row.append(([sign*x0, y0, z0], red*(0.86 + 0.11*sin(4*u + 2*t)), 4))
            tail.append(row)
        grid(cloth, tail, False, sign < 0)
        continue
    tube(cloth, [[0, 1.209, -0.16, 0.008, 0.01], [sign * 0.038, 1.218, -0.159, 0.019, 0.013], [sign * 0.066, 1.214, -0.15, 0.024, 0.015], [sign * 0.075, 1.21, -0.146, 0.023, 0.012], [sign * 0.08, 1.206, -0.144, 0.018, 0.006], [sign * 0.083, 1.206, -0.143, 0.002, 0.001]], red, 4, (0, 1, 0))
    tube(cloth, [[sign * 0.004, 1.206, -0.15, 0.008, 0.006], [sign * 0.019, 1.17, -0.155, 0.016, 0.006], [sign * 0.035, 1.119, -0.149, 0.017, 0.004], [sign * 0.036, 1.091, -0.141, 0.017, 0.003]], red * 0.89, 4)
tube(cloth, [[0, 1.229, -0.158, 0.014, 0.011], [0, 1.212, -0.165, 0.02, 0.016], [0, 1.195, -0.16, 0.014, 0.011]], red * 1.17, 4)

# placket
tube(cotton, [[0, 1.021, -0.13, 0.012, 0.002], [0, 1.044, -0.133, 0.012, 0.002], [0, 1.089, -0.135, 0.012, 0.002], [0, 1.146, -0.141, 0.012, 0.002], [0, 1.192, -0.142, 0.012, 0.002]], white, lambda t: spine(1.021 + t * 0.171))
for y, z in [(1.05, -0.137), (1.093, -0.139), (1.138, -0.145)]:
    tube(cotton, [[0, y - 0.005, z, 0.001, 0.001], [0, y, z, 0.005, 0.003], [0, y + 0.005, z, 0.001, 0.001]], white, spine(y))

# back yoke
for low, hi, c, z in [(1.177, 1.338, navy, 0.004), (1.191, 1.196, white, 0.003), (1.205, 1.21, white, 0.003)]:
    if atelier and c is white:
        # Place the piping in front of the navy surface, not behind it.
        z = 0.0056
    grid(cloth, [[([x, y, 0.095 - 0.018 * ((y - 1.177) / 0.16) ** 2 + z], c, 4) for x in np.linspace(-0.124, 0.124, 18)] for y in np.linspace(low, hi, 18)], False)

# hair cap with sculpted strands
rows = []
for t in np.linspace(0, 1, 43):
    row = []
    for a in np.arange(144) * tau / 144:
        angle = 0.003 + t * (1.89 + 0.78 * cos(a))
        f = 1 + 0.009 * sin(28 * a + angle * 1.4) * t
        x = 0.109 * sin(angle) * sin(a) * f
        y = 1.483 + 0.132 * cos(angle)
        z = 0.027 + 0.125 * sin(angle) * cos(a) * f
        value = 0.82 + 0.112 * sin(28 * a + angle * 1.4) + 0.06 * cos(49 * a + angle) + 0.46 * exp(-((angle - 0.87 + 0.05 * cos(a * 8)) / 0.13) ** 2)
        row.append(([x, y, z], brown * value, 10))
    rows.append(row)
grid(hair, rows, reverse=True)

# bangs
for k in range(-5, 6):
    f = k / 5
    x = f * 0.098
    start = -0.015 + f * 0.016
    end = 1.493 - 0.033 * exp(-((f - 0.02) / 0.32) ** 2) + 0.007 * sin(k * 4) - 0.057 * abs(f) ** 6
    if atelier:
        end += 0.008 * sin(1.75 * k + 1.3) + 0.003
        x += 0.004 * cos(1.9 * k)
    tube(hair, [[start, 1.601, -0.016, 0.012, 0.006], [0.6 * x - 0.015, 1.574, -0.075 + 0.036 * f * f, 0.019, 0.011], [0.84 * x - 0.012, 1.532, -0.099 + 0.053 * f * f, 0.0165, 0.009], [x - 0.004, 1.498 + (end - 1.47) * 0.61, -0.101 + 0.051 * f * f, 0.011, 0.006], [x + 0.011 + 0.004 * sin(k), end, -0.094 + 0.051 * f * f, 0, 0]], brown * (1 + 0.1 * sin(k * 4)), 10, shine=0.95, twist=0.42)
for s in [-1, 1]:
    for j in range(4):
        tube(hair, [[s * 0.033, 1.595, -0.02, 0.013, 0.011], [s * (0.081 + j * 0.004), 1.55, -0.053 + j * 0.016, 0.018, 0.018], [s * (0.094 + j * 0.004), 1.465, -0.041 + 0.008 * j, 0.014, 0.014], [s * (0.091 + j * 0.005), 1.393 + j * 0.014, -0.044 + 0.012 * j, 0.006, 0.005], [s * (0.085 + j * 0.005), 1.33 + j * 0.015, -0.017 + 0.005 * j, 0, 0]], brown * (1 + 0.078 * j), 10, axis=(0, 0, 1), shine=0.68)
    for j in range(7):
        h = j * 0.012
        tube(hair, [[s * 0.077, 1.54 - h, -0.014, 0.004, 0.006], [s * (0.104 - 0.018 * (j / 6) ** 2), 1.55 - h, 0.03, 0.017, 0.007], [s * (0.083 - 0.009 * j / 6), 1.554 - 0.62 * h, 0.093, 0.018, 0.009], [s * 0.048, 1.58 - 0.34 * h, 0.133, 0.018, 0.009], [0, 1.573, 0.143, 0.01, 0.006]], brown * (0.86 + 0.055 * j), 10, axis=(0, 1, 0), shine=0.66)
for sign in [-1, 1]:
    for j in range(3):
        tube(hair, [[sign * 0.018, 1.597, -0.017, 0.004, 0.003], [sign * 0.069, 1.577, -0.06, 0.006, 0.004], [sign * (0.092 + 0.004 * j), 1.521 - 0.01 * j, -0.052, 0.004, 0.003], [sign * (0.111 + 0.006 * j), 1.485 - 0.029 * j, -0.039, 0.002, 0.002], [sign * (0.121 + 0.009 * j), 1.496 - 0.035 * j, -0.027, 0, 0]], brown * 1.25, 10, axis=(0, 0, 1), shine=0.9)

# tail springs
spring = ext['secondaryAnimation']
spring['boneGroups'] = [x for x in spring['boneGroups'] if x['comment'] != 'Hair']
sk = g['skins'][1]
matrices = acc(sk['inverseBindMatrices']).tolist()
base = len(matrices)
parent = 10
prev = -np.array(matrices[10][12:15])
for i, p in enumerate(np.array([[0, 1.607, 0.177], [0.03, 1.554, 0.231], [0.062, 1.449, 0.248], [0.095, 1.348, 0.212], [0.069, 1.254, 0.218], [0.02, 1.185, 0.248]])):
    node = len(g['nodes'])
    g['nodes'][parent].setdefault('children', []).append(node)
    g['nodes'].append(dict(name='Summer_Ponytail_' + str(i), translation=(p - prev).tolist()))
    if not i:
        spring['boneGroups'].append(dict(comment='Ponytail', bones=[node], center=0, colliderGroups=[], dragForce=0.57, gravityDir=dict(x=0, y=-1, z=0), gravityPower=0.04, hitRadius=0.017, stiffiness=1.25))
    parent = node
    prev = p
    m = np.eye(4)
    m[3, :3] = -p
    matrices.append(m.flatten().tolist())
    sk['joints'].append(node)
sk['inverseBindMatrices'] = buf(matrices)
g['bufferViews'][-1].pop('target')
if atelier:
    tail_group = next(b for b in spring['boneGroups'] if b['comment'] == 'Ponytail')
    blockers = {'J_Bip_C_UpperChest', 'J_Bip_C_Neck', 'J_Bip_C_Head',
                'J_Bip_L_UpperArm', 'J_Bip_R_UpperArm'}
    groups = [i for i, c in enumerate(spring['colliderGroups'])
              if g['nodes'][c['node']]['name'] in blockers]
    assert len(groups) == len(blockers)
    tail_group.update(colliderGroups=groups, stiffiness=0.93, dragForce=0.51, hitRadius=0.020)

def springweights(t):
    if atelier:
        # The final joint in v2 was never weighted. Smooth the handoff at the tie.
        q = max(0, min(5, (t - 0.16) * 5 / 0.84))
        i = min(4, int(q))
        if t < 0.16:
            return mix(10, base, t / 0.16)
        return mix(base + i, base + i + 1, q - i)
    n = t * 6 - 1.6
    if n < 0:
        return mix(10, base, n + 1)
    k = min(3, int(n))
    return mix(base + k, base + k + 1, n - k)
tube(cloth, [[0, 1.567, 0.123, 0.047, 0.043], [0, 1.584, 0.146, 0.046, 0.046], [0, 1.596, 0.161, 0.04, 0.04]], red, 10)
for j in range(22):
    a = j * tau / 22
    f = cos(a)
    q = sin(a)
    root_r = 0.021 + 0.006 * sin(5 * a) + 0.0025 * cos(9 * a)
    mid_r = root_r * (1.08 + 0.12 * sin(3 * a))
    tube(hair, [[0.018 * f, 1.581 + 0.014 * q, 0.14, 0.009, 0.009], [0.039 * f, 1.625 + 0.031 * q, 0.186, root_r * 0.82, root_r], [0.034 + 0.052 * f, 1.572 + 0.044 * q, 0.232 + 0.045 * q, mid_r, mid_r * 1.22], [0.072 + 0.055 * f, 1.463 + 0.025 * q, 0.252 + 0.054 * q, mid_r * 0.96, mid_r * 1.18], [0.112 + 0.053 * f + 0.028 * q, 1.369 + 0.052 * q, 0.211 + 0.061 * q, root_r * 0.72, root_r * 0.9], [0.079 + 0.052 * f + 0.022 * sin(3 * a), 0.1 + 1.18 + 0.058 * q + 0.041 * cos(3 * a), 0.206 + 0.073 * q, 0.012, 0.01], [0.069 + 0.066 * f + 0.022 * sin(4 * a), 1.242 + 0.074 * q + 0.056 * cos(3 * a), 0.25 + 0.068 * q + 0.026 * sin(3 * a), 0.0004, 0.0004]], brown * (0.9 + 0.2 * sin(7 * a) + 0.05 * cos(11 * a)), springweights, steps=6, shine=0.95, twist=1.15)
for j in [-1, 1]:
    tube(hair, [[0, 1.598, 0.15, 0.004, 0.004], [j * 0.044, 1.66, 0.202, 0.006, 0.006], [0.035 + j * 0.084, 1.568, 0.265, 0.005, 0.005], [0.062 + j * 0.092, 1.476, 0.26, 0.004, 0.004], [0.085 + j * 0.08, 1.404, 0.263, 0.003, 0.003], [0.09 + j * 0.11, 1.366, 0.286, 0.001, 0.001], [0.076 + j * 0.123, 1.384, 0.294, 0.0001, 0.0001]], brown * 1.1, springweights, shine=0.9)
for j in [1, 4, 6, 11, 17, 19, 22, 26, 28, 31, 34, 37]:
    a = j * 2.4
    r = 0.003 + 0.002 * cos(a)
    f = sin(a)
    q = cos(a)
    tube(hair, [[0, 1.61, 0.164, r, r], [0.038 * f, 1.637 + 0.028 * q, 0.202, r, r], [0.051 + 0.063 * f, 1.57 + 0.052 * q, 0.258 + 0.052 * q, r, r], [0.083 + 0.068 * f, 1.476 + 0.031 * q, 0.257 + 0.069 * q, r, r], [0.119 + 0.052 * f, 1.405 + 0.068 * q, 0.202 + 0.057 * q, 0.003, 0.003], [0.118 + 0.057 * f, 1.328 + 0.061 * q, 0.189 + 0.072 * q, 0.001, 0.001], [0.11 + 0.071 * f, 1.277 + 0.089 * q, 0.186 + 0.055 * q, 0, 0]], brown * 1.39, springweights, shine=0.96, sides=8)
for sign in [-1, 1]:
    for i in range(3):
        tube(hair, [[sign * 0.057, 1.567, -0.067, 0.004, 0.003], [sign * 0.086, 1.531, -0.074 + i * 0.011, 0.005, 0.004], [sign * (0.099 + 0.006 * i), 1.496, -0.064 + i * 0.009, 0.005, 0.003], [sign * (0.119 + 0.004 * i), 1.483 - 0.014 * i, -0.046, 0.003, 0.002], [sign * (0.134 + 0.007 * i), 1.493 - 0.016 * i, -0.029, 0, 0]], brown * 1.1, 10, axis=(0, 0, 1), shine=1)
        tube(hair, [[sign * 0.08, 1.538, -0.047, 0.006, 0.003], [sign * (0.093 + 0.005 * i), 1.455, -0.042 + i * 0.014, 0.005, 0.003], [sign * (0.104 + 0.007 * i), 1.39, -0.045 + i * 0.012, 0.003, 0.002], [sign * (0.095 + 0.007 * i), 1.354 + i * 0.016, -0.043, 0.001, 0.001], [sign * (0.08 + 0.012 * i), 1.338 + i * 0.016, -0.03, 0, 0]], brown * 1.2, 10, axis=(0, 0, 1), shine=0.9)
tube(hair, [[-0.068, 1.574, -0.05, 0.001, 0.001], [-0.06, 1.609, -0.06, 0.002, 0.002], [-0.034, 1.631, -0.05, 0.002, 0.002], [-0.009, 1.622, -0.046, 0.003, 0.002], [0.016, 1.588, -0.054, 0.003, 0.001]], brown * 1.25, 10, axis=(0, 0, 1))
for k in range(-8, 9):
    f = k / 8
    x = 0.107 * f
    tube(hair, [[-0.015, 1.61, -0.02, 0.003, 0.002], [x * 0.55 - 0.018, 1.581, -0.076 + 0.04 * f * f, 0.004, 0.002], [x * 0.86 - 0.014, 1.535, -0.109 + 0.058 * f * f, 0.002, 0.002], [x, 1.502, -0.107 + 0.055 * f * f, 0.001, 0.001], [x + 0.016, 1.484 + 0.011 * sin(16 * f) - 0.042 * f ** 6, -0.101 + 0.061 * f * f, 0, 0]], brown * 1.13, 10, shine=0.75, sides=8)

# write geometry
for mat, (v, c, w, f) in batches.items():
    v = np.array(v)
    a, b, d = v[np.array(f)].transpose(1, 0, 2)
    normals = np.zeros_like(v)
    fn = np.cross(b - a, d - a)
    for ix in np.array(f).T:
        np.add.at(normals, ix, fn)
    normals = unit(normals)
    normals[np.linalg.norm(normals, axis=1) < 0.5] = [0, 1, 0]
    w = [x + [(0, 0)] * (4 - len(x)) for x in w]
    cols = np.array(c)
    fac = np.maximum(cols.max(1), 1)
    cols /= fac[:, None]
    attrs = dict(POSITION=buf(v), NORMAL=buf(normals), COLOR_0=buf(cols), TEXCOORD_0=buf(uvsets[mat]), JOINTS_0=buf([[j for j, _ in x] for x in w], 'H'), WEIGHTS_0=buf([[a for _, a in x] for x in w]))
    if mat == skin:
        attrs.pop('COLOR_0')
    g['meshes'][2 if mat == hair else 1]['primitives'].append(dict(attributes=attrs, indices=idx(f), material=mat, mode=4))

# Bake vertex occlusion in Blender
from mathutils.bvhtree import BVHTree
from mathutils import Vector

def read(i):
    a = g['accessors'][i]
    return np.frombuffer(bins[a['bufferView']], dtype={5123: 'H', 5126: 'f', 5125: 'I'}[a['componentType']]).reshape(a['count'], -1)
allv = []
allf = []
pr = []
for mesh in g['meshes']:
    for prim in mesh['primitives']:
        mat = prim['material']
        if mat not in (cloth, cotton, skin, hair, 3, 14):
            continue
        attrs = prim['attributes']
        v = read(attrs['POSITION'])
        f = read(prim['indices']).reshape(-1, 3)
        allf.extend((f.astype(int) + len(allv)).tolist())
        allv.extend(v.tolist())
        pr.append((prim, v, read(attrs['NORMAL']), f))
tree = BVHTree.FromPolygons(allv, allf, all_triangles=True)
rays = [Vector([sqrt(1 - t * t) * cos(i * 2.4), sqrt(1 - t * t) * sin(i * 2.4), t]) for i, t in enumerate(np.linspace(-0.97, 0.97, 32))]
for prim, v, n, f in pr:
    attrs = prim['attributes']
    mat = prim['material']
    col = read(attrs['COLOR_0']).copy() if 'COLOR_0' in attrs else np.ones_like(v)
    samples = np.zeros(len(v))
    for i in np.unique(f):
        p = Vector(v[i])
        normal = Vector(n[i])
        p += normal * 0.00065
        conv = 0
        tot = 0
        for ray in rays:
            w = normal.dot(ray)
            if w < 0.03:
                continue
            tot += w
            dist = tree.ray_cast(p, ray, 0.058)[3]
            if dist is not None:
                conv += w * (1 - dist / 0.058)
        samples[i] = conv / max(tot, 0.1)
    for _ in range(3):
        nxt = samples.copy()
        count = np.ones(len(v))
        for idx1, idx2 in zip(f.T, np.roll(f.T, 1, axis=0)):
            np.add.at(nxt, idx1, samples[idx2])
            np.add.at(count, idx1, 1)
        samples = 0.55 * samples + 0.45 * nxt / count
    ao = np.clip(samples[:, None], 0, 0.98)
    if mat in [skin, 3]:
        col *= 1 - ao * np.array([0.37, 0.6, 0.66])
        if mat == 3:
            x, y, z = v.T
            blush = np.exp(-((abs(x) - 0.057) / 0.026) ** 2 - ((y - 1.421) / 0.015) ** 2)
            col *= 1 - blush[:, None] * np.array([0, 0.46, 0.38])
            col *= 1 - np.clip((y - 1.445) * 12, 0, 0.6)[:, None] * np.array([0.4, 0.48, 0.51])
        else:
            col *= 1 - np.exp(-((v[:, 1] - 0.509) / 0.048) ** 2)[:, None] * np.array([0.035, 0.14, 0.17])
    else:
        col *= 1 - 0.65 * ao
    attrs['COLOR_0'] = buf(col)
for m in [3, skin, 14]:
    mat = g['materials'][m]
    mat.pop('extensions', None)
    mat.pop('normalTexture', None)
    mat.pop('alphaCutoff', None)
    mat['alphaMode'] = 'OPAQUE'
    mat['pbrMetallicRoughness']['roughnessFactor'] = 0.8 if m != 14 else 0.39
    mat['emissiveFactor'] = [0.274, 0.148, 0.097] if m == skin else [0.389, 0.213, 0.15] if m == 3 else [0.002, 0.001, 0.001]
    if m == 3:
        mat.update(alphaMode='MASK', alphaCutoff=0.5)
    if m == 14:
        mat['pbrMetallicRoughness']['baseColorFactor'] = [0.3, 0.22, 0.26, 1]
    ext['materialProperties'][m] = dict(name=mat['name'], shader='VRM_USE_GLTFSHADER', renderQueue=2000, floatProperties={}, vectorProperties={}, textureProperties={}, keywordMap={}, tagMap={})
for t in face['targets']:
    a = g['accessors'][t['POSITION']]
    v = read(t['POSITION'])
    a.update(min=v.min(0).tolist(), max=v.max(0).tolist())

# compact references

def compact(key, refs, extra=None):
    used = sorted(set((d[k] for d, k in refs)))
    for d, k in refs:
        d[k] = used.index(d[k])
    g[key] = [g[key][i] for i in used]
    if extra:
        extra[key] = [extra[key][i] for i in used]
    return used
prims = [p for mesh in g['meshes'] for p in mesh['primitives']]
refs = [(p, 'indices') for p in prims] + [(d, k) for p in prims for d in [p['attributes'], *p.get('targets', [])] for k in d] + [(s, 'inverseBindMatrices') for s in g['skins']]
compact('accessors', refs)
used = compact('materials', [(p, 'material') for p in prims])
ext['materialProperties'] = [ext['materialProperties'][i] for i in used]

def tex(d):
    if isinstance(d, dict):
        for k, v in d.items():
            if k == 'index':
                yield (d, k)
            else:
                yield from tex(v)
refs = [r for m in g['materials'] for r in tex(m)] + [(m['textureProperties'], k) for m in ext['materialProperties'] for k in m['textureProperties']]
compact('textures', refs)
compact('images', [(t, 'source') for t in g['textures']])
used = compact('bufferViews', [(x, 'bufferView') for x in g['images'] + g['accessors'] if 'bufferView' in x] + [(v, 'bufferView') for a in g['accessors'] if 'sparse' in a for v in [a['sparse']['indices'], a['sparse']['values']]])
payload = bytearray()
for b, i in zip(g['bufferViews'], used):
    b['byteOffset'] = len(payload)
    payload += bins[i]
    payload += bytes(-len(payload) % 4)
g['buffers'][0]['byteLength'] = len(payload)
js = json.dumps(g, separators=(',', ':')).encode()
js += b' ' * (-len(js) % 4)
output.write_bytes(struct.pack('<4s4I', b'glTF', 2, len(js) + len(payload) + 28, len(js), 1313821514) + js + struct.pack('<II', len(payload), 5130562) + payload)
print('Output:', output, 'SHA-256:', hashlib.sha256(output.read_bytes()).hexdigest())
