"""Use the LCD sequence actually referenced by the Gecko U-Boot open callback."""
import argparse
import hashlib
from pathlib import Path
import re
import subprocess
import sys

STOCK_SEQUENCE_SHA = "605fdc8b5ac88b9858b0f8520a0da03e7383eed80e4b49d9712bc9e80a9f3caf"


def replace_once(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f"Expected one anchor: {old!r}")
    return source.replace(old, new, 1)


def patch(root):
    subprocess.run([sys.executable, str(Path(__file__).with_name("patch_r2.py")), str(root)], check=True)
    path = root / "kernel/drivers/jd9366-ga36mbv1-2.c"
    source = path.read_text()
    start = source.index("static int jd9366_panel_1_init_sequence(")
    end = source.index("\n}\n", start) + 3
    original = source[start:end]
    gecko = replace_once(original, "jd9366_panel_1_init_sequence", "jd9366_gecko_selected_init")
    # Both writes were present when upstream reverse engineered the kernel driver.
    # The Gecko bootloader's open-flow callback references a table without them.
    gecko = replace_once(gecko, "    mipi_dsi_dcs_write_seq(dsi, 0xE0, 0x00);\n", "")
    gecko = replace_once(gecko, "    mipi_dsi_dcs_write_seq(dsi, 0x20, 0x90);\n", "")
    statements = re.findall(
        r"^\s*(?:mipi_dsi_dcs_write_seq\(dsi, 0x([0-9a-f]{2})(?:, 0x([0-9a-f]{2}))?\)|"
        r"msleep\((\d+)\));", gecko, flags=re.I | re.M,
    )
    encoded = bytearray()
    for command, value, delay in statements:
        if delay:
            encoded.extend((0xfe, 0xfe, int(delay)))
        else:
            encoded.extend((int(command, 16), int(bool(value))))
            if value:
                encoded.append(int(value, 16))
    encoded.extend((0xff, 0xff, 0))
    if len(statements) != 149 or hashlib.sha256(encoded).hexdigest() != STOCK_SEQUENCE_SHA:
        raise ValueError("Reconstructed sequence differs from the table referenced by U-Boot")
    gecko = replace_once(gecko, "    return 0;\n",
        '    dev_info(&dsi->dev, "Gecko R3 selected: U-Boot LCD sequence completed\\n");\n'
        '    return 0;\n')
    discard_start = source.index("/* Experimental Gecko R1")
    discard_end = source.index("static int jd9366_prepare(", discard_start)
    source = source[:discard_start] + gecko + "\n" + source[discard_end:]
    source = replace_once(source, "ret = jd9366_gecko_r1_init(dsi);",
                          "ret = jd9366_gecko_selected_init(dsi);")
    path.write_text(source)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("upstream", type=Path)
    patch(parser.parse_args().upstream)
