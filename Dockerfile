# syntax=docker/dockerfile:1

# ---- ビルド用ステージ ----
FROM ubuntu:24.04 AS build

ARG ELMER_VERSION=release-26.2.1
ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential ca-certificates cmake gfortran git pkg-config \
        libopenblas-dev libopenmpi-dev openmpi-bin \
        libmumps-dev libparmetis-dev libhypre-dev libsuitesparse-dev \
        qtbase5-dev qtscript5-dev libqt5svg5-dev libqt5opengl5-dev libqwt-qt5-dev \
        libvtk9-dev libvtk9-qt-dev libglvnd-dev \
        occt-misc libocct-data-exchange-dev libocct-draw-dev \
    && rm -rf /var/lib/apt/lists/*

RUN git clone --depth 1 --branch "${ELMER_VERSION}" \
        --recurse-submodules --shallow-submodules \
        https://github.com/ElmerCSC/elmerfem.git /src

RUN cmake -S /src -B /build \
        -DCMAKE_BUILD_TYPE=Release \
        -DCMAKE_INSTALL_PREFIX=/opt/elmer \
        -DWITH_MPI=ON \
        -DWITH_OpenMP=ON \
        -DWITH_LUA=ON \
        -DWITH_Zoltan=ON \
        -DWITH_Mumps=ON \
        -DWITH_Hypre=ON -DHYPRE_INCLUDE_DIR=/usr/include/hypre \
        -DWITH_CHOLMOD=ON \
        -DWITH_ELMERGUI=ON -DWITH_VTK=ON -DWITH_OCC=ON -DWITH_PARAVIEW=OFF \
    && cmake --build /build -j"$(nproc)" \
    && cmake --install /build

# ---- 実行用ステージ ----
FROM ubuntu:24.04

ARG UID=1000
ARG GID=1000
ENV DEBIAN_FRONTEND=noninteractive

# gfortran と libopenmpi-dev は、elmerf90 でユーザー定義関数をコンパイルするために必要。
RUN apt-get update && apt-get install -y --no-install-recommends \
        gfortran libopenmpi-dev openmpi-bin \
        libopenblas0 libmumps-5.6t64 libparmetis4.0 libhypre-2.28.0 \
        libcholmod5 libspqr4 libumfpack6 libpython3.12t64 \
        libqt5script5 libqt5svg5 libqt5printsupport5t64 libqt5opengl5t64 libqt5xml5t64 libqwt-qt5-6 \
        libvtk9.1t64-qt \
        libocct-data-exchange-7.6t64 libocct-visualization-7.6t64 \
        gmsh python3 python3-gmsh python3-numpy \
        tigervnc-standalone-server novnc websockify openbox \
        libgl1-mesa-dri fonts-noto-cjk \
    && rm -rf /var/lib/apt/lists/*

COPY --from=build /opt/elmer /opt/elmer
COPY docker/start-gui.sh /usr/local/bin/start-gui

ENV ELMER_HOME=/opt/elmer \
    ELMERGUI_HOME=/opt/elmer/share/ElmerGUI \
    PATH=/opt/elmer/bin:$PATH \
    LD_LIBRARY_PATH=/opt/elmer/lib/elmersolver:/opt/elmer/share/elmersolver/lib \
    OMP_NUM_THREADS=1 \
    OMPI_MCA_btl_vader_single_copy_mechanism=none

# ホスト側のファイル所有者と揃えるため、UID/GID はビルド引数で変更できる。
RUN if getent passwd ubuntu >/dev/null; then userdel -r ubuntu 2>/dev/null; fi; \
    (getent group "${GID}" >/dev/null || groupadd -g "${GID}" elmer) \
    && useradd -m -u "${UID}" -g "${GID}" -s /bin/bash elmer \
    && install -d -o "${UID}" -g "${GID}" /work
USER elmer
WORKDIR /work

CMD ["bash"]
