"""A staff homr starts a bar late is followed back to where its lines start."""
import os, sys
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app", "src", "main", "python"))
from choirscan.pipeline import _extend  # noqa: E402  (first: sets up homr for older OpenCV)
from homr.model import Staff, StaffPoint  # noqa: E402

img = np.full((300, 1000), 255, np.uint8)
for k in range(5):
    y = 100 + 10 * k
    img[y, 60:950] = 0
img[95:146, 300] = 0  # a barline where homr wrongly started
img[80:170, 120:135] = 0  # a clef crossing every line
img[200, 0:1000] = 0  # an unrelated line below doesn't matter
grid = [StaffPoint(float(x), [100.0 + 10 * k for k in range(5)], 0.0) for x in range(300, 950, 20)]
st = _extend(Staff(grid), img)
assert abs(st.min_x - 60) <= 2, st.min_x
# Already right: unchanged
grid2 = [StaffPoint(float(x), [100.0 + 10 * k for k in range(5)], 0.0) for x in range(62, 950, 20)]
s2 = Staff(grid2)
assert _extend(s2, img) is s2
# Lyrics or text left of a staff aren't staff lines
img2 = img.copy(); img2[:, :60] = 255; img2[110:125, 10:50] = 0
assert abs(_extend(Staff(grid), img2).min_x - 60) <= 2
print("PASS: staff starts")

# homr found only the first bar of a grand staff, and the upper staff again from bar 2:
# the short one is followed to the end and the duplicate upper staff dropped
from homr.model import MultiStaff  # noqa: E402
from choirscan.pipeline import _extend_staves  # noqa: E402

img3 = np.full((400, 1000), 255, np.uint8)
ys = [100 + 10 * k for k in range(5)] + [200 + 10 * k for k in range(5)]
for y in ys:
    img3[y, 60:950] = 0
grand = Staff([StaffPoint(float(x), [float(y) for y in ys], 0.0) for x in range(62, 240, 20)])
grand.is_grandstaff = True
upper = Staff([StaffPoint(float(x), [float(y) for y in ys[:5]], 0.0) for x in range(300, 940, 20)])
out = _extend_staves([MultiStaff([upper], []), MultiStaff([grand], [])], img3)
assert len(out) == 1 and len(out[0].staffs) == 1, [(len(m.staffs)) for m in out]
g = out[0].staffs[0]
assert g.is_grandstaff and abs(g.min_x - 60) <= 2 and abs(g.max_x - 949) <= 2, (g.min_x, g.max_x)
print("PASS: staff pieces joined")
