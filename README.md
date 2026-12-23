# practice-elmer

[Elmer FEM](https://github.com/ElmerCSC/elmerfem) を使った解析環境です。Docker だけで、ソルバー、メッシャー、GUI が揃います。

## 含まれるもの

- Elmer 26.2.1(ElmerSolver、ElmerGrid、ElmerGUI)。MPI、OpenMP、MUMPS、Hypre、CHOLMOD、Zoltan、Lua が有効
- Gmsh(メッシュ作成)と、その Python API
- gfortran(`elmerf90` によるユーザー定義関数のコンパイル用)
- noVNC(ElmerGUI と Gmsh の画面をブラウザで操作するため)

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

## Python で自動化する

形状作成から結果の集計までを Python だけで行う例です。ヒートシンクのフィンの枚数を変えながら、定常熱伝導を続けて解きます。

```bash
docker compose build   # 以前にビルドした人は、Python を含めるために再ビルドが必要
docker compose run --rm elmer python3 examples/heatsink_python/heatsink.py --fins 4 6 8 10
```

ケースごとのメッシュ、sif、ログと、一覧の `summary.csv` が `examples/heatsink_python/results/` に出力されます。温度分布の `.vtu` は、各ケースの `mesh/` の中です。

境界は次の流れで自動的に定義します。

1. `heatsink.py` の `make_mesh` が、外側の面を位置で分類し、`bottom` や `air` という名前を付けます。フィンの枚数が変わっても規則は同じです。
2. `elmer.py` が、変換後のメッシュから名前と番号の対応を読みます。
3. `make_sif` で `"air": {"Heat Transfer Coefficient": 50.0, ...}` のように、名前に対して条件を書きます。メッシュにない名前や、条件を書き忘れた境界があると、解析の前にエラーで止まります。キーワードの綴りの誤りも、エラーになります。

別の問題に使うときは、`make_mesh`(形状と面の分類)と `make_sif`(物理と条件)を書き換えてください。`elmer.py` はそのまま使えます。

## 実物の形状を解く(Stanford Bunny)

3D スキャンで作られた Stanford Bunny の定常熱伝導を、耳が 80 ℃ の場合と、床が 80 ℃ の場合で解く例です。穴のあるスキャンデータから、解析できるメッシュを作るまでの流れも分かります。

```bash
docker compose run --rm elmer python3 examples/bunny_heat/bunny.py
```

形状(約 2.4 MB)は初回に自動でダウンロードします。結果は `examples/bunny_heat/results/size_3mm/mesh/` の `ears_t0001.vtu`(耳が高温)と `floor_t0001.vtu`(床が高温)です。ParaView で開き、`temperature` で色を付けてください。

メッシュを細かくすると結果がどう変わるかは、辺の長さ [mm] を並べて指定すると比べられます。一覧は `results/summary.csv` に出力されます。

```bash
docker compose run --rm elmer python3 examples/bunny_heat/bunny.py --size 8 6 4 3 2
```

材料(素焼きの陶器、1.0 W/(m K))、温度、放熱の条件は仮定した値です。熱伝導率は `--conductivity` で、ほかは `bunny.py` の先頭で変えられます。

形状の出典は [Stanford University Computer Graphics Laboratory](https://graphics.stanford.edu/data/3Dscanrep/) です。研究目的での利用と無償の再配布が認められていますが、商用利用には許可が必要です。

## GUI を使う

```bash
docker compose up gui
```

ブラウザで <http://localhost:6080/vnc.html?autoconnect=1&resize=scale> を開くと、ElmerGUI が表示されます。終了は Ctrl+C です。パスワードはなく、自分の PC からのみ接続できます。

Gmsh の画面で形状やメッシュを作るときは、次を実行します。

```bash
docker compose up gmsh
```

ブラウザで <http://localhost:6081/vnc.html?autoconnect=1&resize=scale> を開き、File > Open で `.geo` や CAD(STEP など)を読み込みます。キーボードの `2` で 2 次元、`3` で 3 次元のメッシュを作り、File > Save Mesh で `.msh` に保存します。ElmerGUI と同時に使えます。

画面サイズは `compose.yaml` の `gui` や `gmsh` に環境変数 `GUI_SIZE`(既定値 `1440x900`)を足すと変わります。

## 補足

- `OMP_NUM_THREADS` は 1 にしてあります。スレッド並列を使うときは `export OMP_NUM_THREADS=4` のように変更してください。
- 直接法の CHOLMOD は対称行列専用です。`Linear System Symmetric = True` を併記しないと、エラーが出ないまま誤った値になります。
- 別の版を使うには、`docker compose build --build-arg ELMER_VERSION=<タグ名>` とします。
