"""フィンの枚数を変えながら、ヒートシンクの定常熱伝導を解く。

形状、メッシュ、境界の定義、解析、結果の集計までを Python だけで行う。
    python3 heatsink.py --fins 4 6 8 10
"""
import argparse
import csv
import math
from pathlib import Path

import gmsh

import elmer

# 寸法 [m]
WIDTH, DEPTH = 0.040, 0.030      # ベースの幅 (x) と奥行き (y)
BASE = 0.003                     # ベースの厚さ (z)
FIN_T, FIN_H = 0.002, 0.020      # フィンの厚さと高さ
MESH_SIZE = 0.001

# 条件
POWER = 20.0                     # 底面から入る熱量 [W]
CONDUCTIVITY = 200.0             # アルミニウム合金 [W/(m K)]
H_AIR, T_AIR = 50.0, 25.0        # 熱伝達率 [W/(m^2 K)] と気温 [℃]


def make_mesh(fins, msh):
    """形状とメッシュを作り、境界に名前を付ける。{境界名: (面の数, 面積)} を返す。"""
    gmsh.initialize()
    try:
        gmsh.option.setNumber("General.Terminal", 0)
        occ = gmsh.model.occ

        base = (3, occ.addBox(0, 0, 0, WIDTH, DEPTH, BASE))
        pitch = (WIDTH - FIN_T) / (fins - 1)
        fin_boxes = [
            (3, occ.addBox(i * pitch, 0, BASE, FIN_T, DEPTH, FIN_H)) for i in range(fins)
        ]
        solid, _ = occ.fuse([base], fin_boxes)
        occ.synchronize()

        # 境界の自動定義: 外側の面をすべて集め、位置で分類する。
        # 面の番号や枚数はフィンの数で変わるが、この規則は変えなくてよい。
        groups = {"bottom": [], "air": []}
        for _, face in gmsh.model.getBoundary(solid, oriented=False):
            z_max = gmsh.model.getBoundingBox(2, face)[5]
            groups["bottom" if z_max < BASE / 2 else "air"].append(face)

        gmsh.model.addPhysicalGroup(3, [tag for _, tag in solid], name="aluminum")
        for name, faces in groups.items():
            gmsh.model.addPhysicalGroup(2, faces, name=name)

        gmsh.option.setNumber("Mesh.MeshSizeMax", MESH_SIZE)
        gmsh.model.mesh.generate(3)
        gmsh.write(str(msh))
        return {
            name: (len(faces), sum(occ.getMass(2, f) for f in faces))
            for name, faces in groups.items()
        }
    finally:
        gmsh.finalize()


def make_sif(path, bodies, boundaries):
    elmer.write_sif(path, {
        "Header": {"Mesh DB": '"." "mesh"'},
        "Simulation": {
            "Coordinate System": "Cartesian 3D",
            "Simulation Type": "Steady",
            "Steady State Max Iterations": 1,
            "Post File": '"case.vtu"',
        },
        "Body 1": {
            "Target Bodies": [bodies["aluminum"]], "Equation": 1, "Material": 1,
        },
        "Equation 1": {"Active Solvers": [1, 2]},
        "Solver 1": {
            "Equation": "Heat Equation",
            "Procedure": '"HeatSolve" "HeatSolver"',
            "Variable": "Temperature",
            "Linear System Solver": "Iterative",
            "Linear System Iterative Method": "BiCGStab",
            "Linear System Preconditioning": "ILU0",
            "Linear System Max Iterations": 1000,
            "Linear System Convergence Tolerance": 1.0e-10,
            "Nonlinear System Max Iterations": 1,
        },
        "Solver 2": {
            "Equation": "Save Scalars",
            "Exec Solver": "After Simulation",
            "Procedure": '"SaveData" "SaveScalars"',
            "Filename": '"scalars.dat"',
            "Variable 1": "Temperature",
            "Operator 1": "max",
            "Operator 2": "boundary int",
        },
        "Material 1": {"Density": 2700.0, "Heat Conductivity": CONDUCTIVITY},
        **elmer.boundary_conditions({
            "bottom": {"Heat Flux": POWER / (WIDTH * DEPTH)},
            "air": {
                "Heat Transfer Coefficient": H_AIR,
                "External Temperature": T_AIR,
                "Save Scalars": True,  # この面で温度を積分する
            },
        }, boundaries),
    })


def fin_theory(fins):
    """1 次元フィン理論による底面温度。ベース内の横方向の温度差は無視する。"""
    area, perimeter = FIN_T * DEPTH, 2 * (FIN_T + DEPTH)
    m = math.sqrt(H_AIR * perimeter / (CONDUCTIVITY * area))
    r = H_AIR / (m * CONDUCTIVITY)
    fin = math.sqrt(H_AIR * perimeter * CONDUCTIVITY * area) * (
        (math.sinh(m * FIN_H) + r * math.cosh(m * FIN_H))
        / (math.cosh(m * FIN_H) + r * math.sinh(m * FIN_H))
    )
    bare = WIDTH * DEPTH - fins * area + 2 * (WIDTH + DEPTH) * BASE
    return T_AIR + POWER / (fins * fin + H_AIR * bare) \
        + POWER * BASE / (CONDUCTIVITY * WIDTH * DEPTH)


def analyze(fins, out):
    case = out / f"fins_{fins:02d}"
    case.mkdir(parents=True, exist_ok=True)
    groups = make_mesh(fins, case / "mesh.msh")
    bodies, boundaries = elmer.convert_mesh(case / "mesh.msh")
    make_sif(case / "case.sif", bodies, boundaries)
    elmer.solve(case / "case.sif")

    scalars = elmer.read_scalars(case / "scalars.dat")
    air_faces, air_area = groups["air"]
    integral = next(v for k, v in scalars.items() if k.startswith("boundary int"))
    return {
        "fins": fins,
        "air_faces": air_faces,
        "air_area_cm2": air_area * 1e4,
        "t_max": next(v for k, v in scalars.items() if k.startswith("max")),
        "t_theory": fin_theory(fins),
        "heat_out_W": H_AIR * (integral - T_AIR * air_area),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fins", type=int, nargs="+", default=[4, 6, 8, 10])
    parser.add_argument("--out", type=Path, default=Path(__file__).parent / "results")
    args = parser.parse_args()
    # 隙間がなくなる枚数は、別の形状になるので受け付けない。
    if any(n < 2 or n * FIN_T >= WIDTH for n in args.fins):
        parser.error(f"フィンは 2 枚以上 {math.ceil(WIDTH / FIN_T) - 1} 枚以下にしてください")

    rows = []
    print("フィン  空気側の面  面積[cm2]  最高温度[℃]  理論値[℃]  放熱量[W]")
    for n in args.fins:
        r = analyze(n, args.out)
        rows.append(r)
        print(f"{n:6d}  {r['air_faces']:10d}  {r['air_area_cm2']:9.1f}  "
              f"{r['t_max']:11.2f}  {r['t_theory']:9.2f}  {r['heat_out_W']:9.3f}", flush=True)
    with open(args.out / "summary.csv", "w", newline="") as f:
        writer = csv.DictWriter(f, rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
