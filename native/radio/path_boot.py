# Copied to the box as boot.py, to run path.py once when it next gets power. path.py removes this.
import os

try:
    with open("path.starts") as f:
        starts = int(f.read())
except (OSError, ValueError):
    starts = 0
if starts >= 3:
    os.remove("boot.py")
    os.remove("path.starts")
else:
    with open("path.starts", "w") as f:
        f.write(str(starts + 1))
    import path

    path.run()
