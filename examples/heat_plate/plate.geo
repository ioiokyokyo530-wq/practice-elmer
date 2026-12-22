// 1 m x 0.1 m の長方形板
SetFactory("OpenCASCADE");
L = 1.0;
H = 0.1;
Rectangle(1) = {0, 0, 0, L, H};

Transfinite Curve{1, 3} = 41;
Transfinite Curve{2, 4} = 5;
Transfinite Surface{1};
Recombine Surface{1};

Physical Surface("plate", 1) = {1};
Physical Curve("bottom", 1) = {1};
Physical Curve("right", 2) = {2};
Physical Curve("top", 3) = {3};
Physical Curve("left", 4) = {4};
