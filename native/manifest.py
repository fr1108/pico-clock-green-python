# Built into the firmware: MicroPython's usual extras, then the box's own code.
include("$(PORT_DIR)/boards/manifest.py")
require("bundle-networking")
package("ledbox", base_path="..")
module("main.py", base_path="..")
module("launcher.py", base_path="..")
module("ledbox_build.py")  # written by build.sh
module("radio_probe.py", base_path="radio")  # see README.md
