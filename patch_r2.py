"""R2: isolate MIPI DSI clock mode; preserve R1 LCD writes and timings."""
import hashlib
import pathlib
import re
import subprocess
import sys

root=pathlib.Path(sys.argv[1])
r1=pathlib.Path(__file__).with_name("patch_gecko.py")
rows=re.search(r'bytes.fromhex\(x\) for x in "([0-9a-f ]+)"',r1.read_text())
assert rows
assert hashlib.sha256(bytes.fromhex(rows[1])).hexdigest()=="f6930d59548c2d0e0a1ab5162dcc5d6846c2a2222634c2ff9be8a5c8cdee550d", "R1 table differs from original dump"
subprocess.run([sys.executable,str(r1),str(root)],check=True)
p=root/"kernel/drivers/jd9366-ga36mbv1-2.c"
s=p.read_text()
old="dsi->mode_flags = MIPI_DSI_MODE_VIDEO | MIPI_DSI_MODE_VIDEO_BURST | MIPI_DSI_MODE_LPM | MIPI_DSI_CLOCK_NON_CONTINUOUS;"
assert s.count(old)==1
new=old+"""
    if (ctx->panel_id == 2) {
        dsi->mode_flags &= ~MIPI_DSI_CLOCK_NON_CONTINUOUS;
        dev_info(dev, "Gecko R2: continuous DSI clock\\n");
    }"""
p.write_text(s.replace(old,new))
print("R2: only clock mode changed for Panel 2; stock table verified.")
