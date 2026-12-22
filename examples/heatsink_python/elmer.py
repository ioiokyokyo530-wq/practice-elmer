"""Python から Elmer を動かすための小さな補助関数。

境界と材料領域は、番号ではなく Gmsh の Physical Group の名前で指定する。
"""
import re
import subprocess
from pathlib import Path


def run(command, cwd, log):
    """コマンドを実行し、出力をログに残す。失敗したら例外を出す。"""
    result = subprocess.run(
        [str(c) for c in command], cwd=cwd, text=True,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )
    (Path(cwd) / log).write_text(result.stdout)
    if result.returncode != 0:
        tail = "\n".join(result.stdout.splitlines()[-15:])
        raise RuntimeError(f"{command[0]} が失敗しました ({Path(cwd) / log}):\n{tail}")
    return result.stdout


def convert_mesh(msh):
    """Gmsh のメッシュを Elmer 形式に変換し、(領域, 境界) の「名前 → 番号」を返す。

    ElmerGrid は番号を振り直すことがあるため、変換後の mesh.names を読む。
    """
    msh = Path(msh)
    run(["ElmerGrid", 14, 2, msh.name, "-autoclean"], msh.parent, "elmergrid.log")
    return read_names(msh.with_suffix("") / "mesh.names")


def read_names(path):
    bodies, boundaries = {}, {}
    target = None
    for line in Path(path).read_text().splitlines():
        if "names for bodies" in line:
            target = bodies
        elif "names for boundaries" in line:
            target = boundaries
        elif m := re.match(r"\$\s*(\S+)\s*=\s*(\d+)", line):
            target[m[1]] = int(m[2])
    return bodies, boundaries


def boundary_conditions(conditions, boundaries):
    """{境界名: 条件} から Boundary Condition の節を作る。

    指定とメッシュの境界名が一致しなければ例外を出す。条件のない境界は
    Elmer では黙って断熱などの既定の扱いになるので、意図した場合も {} と書く。
    """
    if conditions.keys() != boundaries.keys():
        raise ValueError(
            "境界条件とメッシュの境界名が一致しません。"
            f" メッシュにない名前: {sorted(conditions.keys() - boundaries.keys())},"
            f" 条件のない境界: {sorted(boundaries.keys() - conditions.keys())}"
        )
    return {
        f"Boundary Condition {i}": {
            "Name": f'"{name}"', "Target Boundaries": [boundaries[name]], **values,
        }
        for i, (name, values) in enumerate(conditions.items(), 1)
    }


def write_sif(path, sections):
    """{節の名前: {キーワード: 値}} を sif ファイルに書く。

    文字列はそのまま書くので、引用符や Variable、MATC などの記法も使える。
    """
    lines = []
    for section, values in sections.items():
        lines.append(section)
        for key, value in values.items():
            if isinstance(value, (list, tuple)):
                key, value = f"{key}({len(value)})", " ".join(map(str, value))
            # Mesh DB だけは「=」を付けない書式。
            separator = " " if key == "Mesh DB" else " = "
            lines.append(f"  {key}{separator}{value}")
        lines += ["End", ""]
    Path(path).write_text("\n".join(lines))


def solve(sif):
    """ElmerSolver を実行する。"""
    sif = Path(sif)
    output = run(["ElmerSolver", sif.name], sif.parent, "elmersolver.log")
    # Elmer は知らないキーワードを無視して計算を続けるので、ここで止める。
    # 自作のキーワードは "Real 1.0" のように型を付ければ、この検査にかからない。
    unknown = set(re.findall(r"ERROR:: LoadInputFile:\s+keyword:\s+\[(.+?)\]", output))
    if unknown:
        raise RuntimeError(f"Elmer が知らないキーワードがあります: {sorted(unknown)}")
    if "ALL DONE" not in output:
        raise RuntimeError(f"ElmerSolver が最後まで終わっていません: {sif.parent}/elmersolver.log")


def read_scalars(path):
    """SaveScalars の出力の最終行を {項目名: 値} で返す。"""
    path = Path(path)
    names = re.findall(r"^\s*\d+: (.+?)\s*$", Path(f"{path}.names").read_text(), re.M)
    values = [float(v) for v in path.read_text().splitlines()[-1].split()]
    return dict(zip(names, values, strict=True))
