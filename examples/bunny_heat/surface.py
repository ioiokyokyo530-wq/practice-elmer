"""Stanford Bunny の三角形表面を読み、解析に使える形へ直す(numpy のみ)。

座標は z が上、長さは m。面は外向き。
"""
from collections import Counter

import numpy as np


def load_obj(path):
    vertices, faces = [], []
    for line in open(path):
        if line.startswith("v "):
            vertices.append(line.split()[1:4])
        elif line.startswith("f "):
            faces.append([int(s.split("/")[0]) - 1 for s in line.split()[1:4]])
    x, y, z = np.array(vertices, float).T
    points = np.column_stack([x, -z, y])        # 元データは y が上なので、z を上にする
    points[:, 2] -= points[:, 2].min()
    return points, np.array(faces)


def edge_loops(faces):
    """面が片側にしかない辺をつないで、穴の縁を閉じた輪の一覧で返す。"""
    directed = {(int(t[i]), int(t[(i + 1) % 3])) for t in faces for i in range(3)}
    following = {}
    for a, b in directed:
        if (b, a) not in directed:
            if a in following:
                raise ValueError("穴の縁が 1 点で交わっています")
            following[a] = b
    loops = []
    while following:
        start, node = following.popitem()
        loop = [start]
        while node != start:
            loop.append(node)
            node = following.pop(node)
        loops.append(loop)
    return loops


def split(points, faces, height):
    """水平面 z=height で三角形を切り分ける。(点, 上側の面, 下側の面) を返す。"""
    d = points[:, 2] - height
    # 平面のごく近くの点は平面上へ動かし、針のように細い三角形を作らない。
    near = np.abs(d) < 2e-5
    points = points.copy()
    points[near, 2] = height
    side = np.where(near, 0, np.sign(d)).astype(int)
    new, cut, above, below = list(points), {}, [], []

    def crossing(a, b):
        key = (min(a, b), max(a, b))
        if key not in cut:
            t = d[key[0]] / (d[key[0]] - d[key[1]])
            p = points[key[0]] + t * (points[key[1]] - points[key[0]])
            p[2] = height
            cut[key] = len(new)
            new.append(p)
        return cut[key]

    for tri in faces.tolist():
        signs = side[tri]
        if (signs >= 0).all():
            above.append(tri)
        elif (signs <= 0).all():
            below.append(tri)
        else:
            for sign, out in ((1, above), (-1, below)):
                polygon = []
                for i in range(3):
                    a, b = tri[i], tri[(i + 1) % 3]
                    if side[a] * sign >= 0:
                        polygon.append(a)
                    if side[a] * side[b] < 0:
                        polygon.append(crossing(a, b))
                out += [[polygon[0], polygon[i], polygon[i + 1]]
                        for i in range(1, len(polygon) - 1)]
    return np.array(new), np.array(above), np.array(below)


def fill(points, faces, loop):
    """穴を、縁の重心に置いた 1 点と縁を結ぶ三角形でふさぐ。"""
    centre = len(points)
    points = np.vstack([points, points[loop].mean(axis=0)])
    patch = [[loop[(i + 1) % len(loop)], loop[i], centre] for i in range(len(loop))]
    return points, np.vstack([faces, patch])


def check_closed(faces):
    """すべての辺を、ちょうど 2 枚の面が逆向きに共有しているか調べる。"""
    edges = Counter((int(t[i]), int(t[(i + 1) % 3])) for t in faces for i in range(3))
    if any(n != 1 or edges[(b, a)] != 1 for (a, b), n in list(edges.items())):
        raise ValueError("表面が閉じていません")


def volume(points, faces):
    a, b, c = (points[faces[:, i]] for i in range(3))
    return np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6
