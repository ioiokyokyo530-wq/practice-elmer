# practice-elmer

[Elmer FEM](https://github.com/ElmerCSC/elmerfem) を使った解析環境です。Docker だけで、ソルバー、メッシャー、GUI が揃います。

## 含まれるもの

- Elmer 26.2.1(ElmerSolver、ElmerGrid、ElmerGUI)。MPI、OpenMP、MUMPS、Hypre、CHOLMOD、Zoltan、Lua が有効
- Gmsh(メッシュ作成)
- gfortran(`elmerf90` によるユーザー定義関数のコンパイル用)
- noVNC(ElmerGUI をブラウザで操作するため)

## 準備

Docker と Docker Compose を用意し、このリポジトリの直下で実行します。Elmer をソースからビルドするため、初回は時間がかかります。イメージは約 2.6 GB です。

```bash
docker compose build
```

Linux で自分の UID/GID が 1000 以外の場合は、ビルド前に次を実行してください。生成物の所有者がホスト側と揃います。

```bash
printf 'ELMER_UID=%s\nELMER_GID=%s\n' "$(id -u)" "$(id -g)" > .env
```

## コマンドラインで使う

リポジトリの中身がコンテナの `/work` に見えます。

```bash
docker compose run --rm elmer
```

コンテナ内でサンプル(内部発熱する板の定常熱伝導)を解きます。

```bash
cd examples/heat_plate
gmsh -2 plate.geo -o plate.msh       # メッシュ作成
ElmerGrid 14 2 plate.msh -autoclean  # Elmer 形式へ変換
ElmerSolver case.sif                 # 解析
cat scalars.dat                      # 最高温度。解析解は 120 ℃
```

温度分布は `plate/` の下の `.vtu` に出力されます。ホスト側の [ParaView](https://www.paraview.org/) で開いてください。

MPI 並列で解く場合は、メッシュを分割してから実行します。

```bash
ElmerGrid 2 2 plate -partdual -metiskway 2
mpirun -np 2 ElmerSolver_mpi case.sif
```

## GUI を使う

```bash
docker compose up gui
```

ブラウザで <http://localhost:6080/vnc.html?autoconnect=1&resize=scale> を開くと、ElmerGUI が表示されます。終了は Ctrl+C です。パスワードはなく、自分の PC からのみ接続できます。

画面サイズは `compose.yaml` の `gui` に環境変数 `GUI_SIZE`(既定値 `1440x900`)を足すと変わります。

## 補足

- `OMP_NUM_THREADS` は 1 にしてあります。スレッド並列を使うときは `export OMP_NUM_THREADS=4` のように変更してください。
- 直接法の CHOLMOD は対称行列専用です。`Linear System Symmetric = True` を併記しないと、エラーが出ないまま誤った値になります。
- 別の版を使うには、`docker compose build --build-arg ELMER_VERSION=<タグ名>` とします。
