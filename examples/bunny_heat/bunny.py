"""Stanford Bunny の定常熱伝導を、耳が高温の場合と床が高温の場合で解く。

    python3 bunny.py                  # メッシュの粗さ 3 mm
    python3 bunny.py --size 8 6 4 3 2 # 粗さを変えて、結果がどれだけ変わるかを見る

形状は初回に自動でダウンロードする。
"""
import argparse
import csv
import hashlib
import sys
import urllib.request
from pathlib import Path

import gmsh
import numpy as np

import surface

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "heatsink_python"))
import elmer  # noqa: E402

MODEL = HERE / "stanford-bunny.obj"
MODEL_URL = ("https://raw.githubusercontent.com/alecjacobson/common-3d-test-models/"
             "master/data/stanford-bunny.obj")
MODEL_SHA256 = "1eb35d1e21ce99e5ce911353b6be278990713448dd9e8f5c9387f9de39b32205"

# 形状 [m]。高さは、元データの一番低い点から測る。
FLOOR_CUT = 0.007           # ここより下を切り落とし、床に接する平らな面を作る
EAR_CUT = 0.125             # ここより上の 2 本を耳とする
PATCH_CUTS = (0.060, 0.100) # 胴体を分ける高さ。面を平らに展開しやすくするためだけのもの

# 条件(仮定)
CONDUCTIVITY = 1.0          # 素焼きの陶器 [W/(m K)]
H_AIR, T_AIR = 10.0, 20.0   # 自然対流と放射を合わせた熱伝達率 [W/(m^2 K)] と室温 [℃]
HOT, COOL = 80.0, 20.0      # 高温側の温度と、室温の床の温度 [℃]

AIR = {"Heat Transfer Coefficient": H_AIR, "External Temperature": T_AIR}
CASES = {
    "ears": {"ears": {"Temperature": HOT}, "floor": {"Temperature": COOL}, "skin": AIR},
    "floor": {"ears": AIR, "floor": {"Temperature": HOT}, "skin": AIR},
}


def download_model():
    if not MODEL.exists():
        try:
            with urllib.request.urlopen(MODEL_URL, timeout=60) as response:
                MODEL.write_bytes(response.read())
        except OSError as error:
            sys.exit(f"形状をダウンロードできません({error})。\n"
                     f"{MODEL_URL}\nを手動で {MODEL} に保存してください。")
    if hashlib.sha256(MODEL.read_bytes()).hexdigest() != MODEL_SHA256:
        sys.exit(f"{MODEL} の中身が想定と違います。削除してやり直してください。")


def prepare_surface():
    """穴をふさぎ、足元を平らに切り、高さで切り分ける。(点, 帯ごとの面) を返す。"""
    points, faces = surface.load_obj(MODEL)
    points, faces, _ = surface.split(points, faces, FLOOR_CUT)
    floor = []
    for loop in surface.edge_loops(faces):
        if np.ptp(points[loop, 2]) == 0:
            floor.append(loop)
        else:                                   # スキャンで残った穴
            points, faces = surface.fill(points, faces, loop)
    if len(floor) != 1:
        raise ValueError(f"床との接触面が {len(floor)} か所に分かれています")

    bands = []
    for height in (*PATCH_CUTS, EAR_CUT):
        points, faces, below = surface.split(points, faces, height)
        bands.append(below)
    bands.append(faces)

    capped_points, capped = surface.fill(points, np.vstack(bands), floor[0])
    surface.check_closed(capped)
    return points, bands, surface.volume(capped_points, capped)


def make_mesh(size, msh):
    """表面を張り直して四面体で埋める。{項目: 値} でメッシュの情報を返す。"""
    points, bands, scan_volume = prepare_surface()
    gmsh.initialize()
    try:
        gmsh.option.setNumber("General.Terminal", 0)
        model, mesh = gmsh.model, gmsh.model.mesh

        # 1. スキャンの三角形を、形を表すデータとして渡す。
        for tag in range(1, len(bands) + 1):
            model.addDiscreteEntity(2, tag)
        used = np.unique(np.vstack(bands))
        mesh.addNodes(2, 1, used + 1, points[used].ravel() * 1e3)   # Gmsh 内では mm
        for tag, faces in enumerate(bands, 1):
            mesh.addElementsByType(tag, 2, [], faces.ravel() + 1)
        mesh.reclassifyNodes()
        mesh.createTopology()
        mesh.createGeometry()       # 三角形の集まりを、張り直しできる曲面にする

        # 2. 足元に平らな面を張り、閉じた立体にする。
        rim = [tag for dim, tag in model.getEntities(1)
               if model.getBoundingBox(dim, tag)[5] < FLOOR_CUT * 1e3 + 0.01]
        skin = [tag for _, tag in model.getEntities(2)]
        ears = [tag for tag in skin
                if model.getBoundingBox(2, tag)[2] > EAR_CUT * 1e3 - 0.01]
        floor = model.geo.addPlaneSurface([model.geo.addCurveLoop(rim)])
        solid = model.geo.addVolume([model.geo.addSurfaceLoop([*skin, floor])])
        model.geo.synchronize()

        # 3. 条件を与える面に名前を付ける。
        model.addPhysicalGroup(3, [solid], name="bunny")
        model.addPhysicalGroup(2, ears, name="ears")
        model.addPhysicalGroup(2, [floor], name="floor")
        model.addPhysicalGroup(2, [t for t in skin if t not in ears], name="skin")

        # 4. 線、面、立体の順にメッシュを作る。
        gmsh.option.setNumber("Mesh.MeshSizeMin", size)
        gmsh.option.setNumber("Mesh.MeshSizeMax", size)
        # HXT。既定の Delaunay では、つぶれた四面体が少し残ることがあった。
        gmsh.option.setNumber("Mesh.Algorithm3D", 10)
        mesh.generate(3)
        mesh.optimize()             # 形の悪い四面体を直す

        tets = mesh.getElementsByType(4)[0]
        quality = np.asarray(mesh.getElementQualities(tets, "gamma"))
        meshed = np.sum(mesh.getElementQualities(tets, "volume")) * 1e-9
        gmsh.option.setNumber("Mesh.ScalingFactor", 1e-3)   # m で書き出す
        gmsh.write(str(msh))
        return {
            "nodes": len(mesh.getNodes()[0]),
            "tets": len(tets),
            "gamma_min": quality.min(),
            "gamma_mean": quality.mean(),
            "volume_error_%": 100 * (meshed / scan_volume - 1),
        }
    finally:
        gmsh.finalize()


def make_sif(path, case, conductivity, bodies, boundaries):
    conditions = {name: {**values, "Save Scalars": True, f"Sum {name}": "Logical True"}
                  for name, values in CASES[case].items()}
    elmer.write_sif(path, {
        "Header": {"Mesh DB": '"." "mesh"'},
        "Simulation": {
            "Coordinate System": "Cartesian 3D",
            "Simulation Type": "Steady",
            "Steady State Max Iterations": 1,
            "Post File": f'"{case}.vtu"',
        },
        "Body 1": {"Target Bodies": [bodies["bunny"]], "Equation": 1, "Material": 1},
        "Equation 1": {"Active Solvers": [1, 2]},
        "Solver 1": {
            "Equation": "Heat Equation",
            "Procedure": '"HeatSolve" "HeatSolver"',
            "Variable": "Temperature",
            # 温度を固定した節点へ入る熱量を求める。計算する時点を、空気への放熱を
            # 組み込んだ後にすると、耳や床の縁の節点で放熱分が混ざらない。
            "Calculate Loads": True,
            "Calculate Loads Slot": 'String "boundary assembly"',
            "Linear System Solver": "Iterative",
            "Linear System Iterative Method": "BiCGStab",
            "Linear System Preconditioning": "ILU0",
            "Linear System Max Iterations": 2000,
            "Linear System Convergence Tolerance": 1.0e-10,
            "Nonlinear System Max Iterations": 1,
        },
        "Solver 2": {
            "Equation": "Save Scalars",
            "Exec Solver": "After Simulation",
            "Procedure": '"SaveData" "SaveScalars"',
            "Filename": f'"{case}.dat"',
            "Variable 1": "Temperature",
            "Operator 1": "min",
            "Operator 2": "max",
            "Operator 3": "int mean",
            "Operator 4": "boundary int",
            "Operator 5": "area",
            # boundary sum は、印の付いた面を全部合計する。面ごとに分けるため、印の名前を変える。
            **{f"{key} {i}": text
               for i, name in enumerate(boundaries, 6)
               for key, text in (("Variable", "Temperature Loads"),
                                 ("Operator", "boundary sum"),
                                 ("Mask Name", f'String "sum {name}"'))},
        },
        "Material 1": {"Density": 1900.0, "Heat Conductivity": conductivity},
        **elmer.boundary_conditions(conditions, boundaries),
    })


def solve_case(folder, case, conductivity, bodies, boundaries):
    make_sif(folder / f"{case}.sif", case, conductivity, bodies, boundaries)
    elmer.solve(folder / f"{case}.sif")
    scalars = elmer.read_scalars(folder / f"{case}.dat")

    def value(start, name=None):
        end = f"over bc {boundaries[name]}" if name else ""
        found = [v for k, v in scalars.items() if k.startswith(start) and k.endswith(end)]
        if len(found) != 1:
            raise KeyError(f"{start} {end}: {list(scalars)}")
        return found[0]

    row = {"t_min": value("min"), "t_max": value("max"), "t_mean": value("int mean")}
    # 熱量は、立体に入る向きを正とする。
    for name, condition in CASES[case].items():
        if "Temperature" in condition:
            heat = value(f"boundary sum: temperature loads over bc sum {name}")
        else:
            heat = H_AIR * (T_AIR * value("area", name)
                            - value("boundary int:", name))
        row[f"heat_{name}_W"] = heat
    row["heat_balance_W"] = sum(v for k, v in row.items() if k.startswith("heat_"))
    return row


def main():
    parser = argparse.ArgumentParser(description="Stanford Bunny の定常熱伝導")
    parser.add_argument("--size", type=float, nargs="+", default=[3.0],
                        help="四面体の辺の目安 [mm](既定値 3)")
    parser.add_argument("--conductivity", type=float, default=CONDUCTIVITY,
                        help="熱伝導率 [W/(m K)](既定値 1.0。アルミニウム合金なら 200 前後)")
    parser.add_argument("--out", type=Path, default=HERE / "results")
    args = parser.parse_args()
    if any(not 1 <= size <= 10 for size in args.size):
        parser.error("--size は 1 から 10 の範囲にしてください")
    if args.conductivity <= 0:
        parser.error("--conductivity は正の値にしてください")
    download_model()

    rows = []
    for size in args.size:
        folder = args.out / f"size_{size:g}mm"
        folder.mkdir(parents=True, exist_ok=True)
        info = make_mesh(size, folder / "mesh.msh")
        names = elmer.convert_mesh(folder / "mesh.msh")
        print(f"粗さ {size:g} mm: 節点 {info['nodes']}、四面体 {info['tets']}、"
              f"品質 最小 {info['gamma_min']:.2f} / 平均 {info['gamma_mean']:.2f}、"
              f"体積の誤差 {info['volume_error_%']:+.2f} %")
        for case in CASES:
            result = solve_case(folder, case, args.conductivity, *names)
            rows.append({"size_mm": size, "case": case, **info, **result})
            print(f"  {case:5s}  平均 {result['t_mean']:.2f} ℃、熱量[W] "
                  f"耳 {result['heat_ears_W']:+.3f} / 床 {result['heat_floor_W']:+.3f} / "
                  f"表面 {result['heat_skin_W']:+.3f}、"
                  f"収支のずれ {result['heat_balance_W']:+.1e}", flush=True)
    with open(args.out / "summary.csv", "w", newline="") as f:
        writer = csv.DictWriter(f, rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
