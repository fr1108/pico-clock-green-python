# Built into the firmware: MicroPython's usual extras, then the box's own code.
include("$(PORT_DIR)/boards/manifest.py")
require("bundle-networking")
package("ledbox", base_path="..")
module("main.py", base_path="..")
