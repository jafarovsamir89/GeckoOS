"""R3 handoff experiment: preserve the bootloader's panel state on first enable."""
import argparse
from pathlib import Path
import subprocess
import sys


def replace_once(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f"Expected exactly one source anchor: {old!r}")
    return source.replace(old, new, 1)


def patch(root):
    r2 = Path(__file__).with_name("patch_r2.py")
    subprocess.run([sys.executable, str(r2), str(root)], check=True)
    path = root / "kernel/drivers/jd9366-ga36mbv1-2.c"
    src = path.read_text()
    src = replace_once(src, "\tbool prepared;", "\tbool prepared;\n\tbool gecko_first_prepare;")
    src = replace_once(
        src, 'devm_gpiod_get_optional(dev, "reset", GPIOD_OUT_LOW)',
        'devm_gpiod_get_optional(dev, "reset", ctx->panel_id == 2 ?\n'
        '                                             GPIOD_ASIS : GPIOD_OUT_LOW)',
    )
    src = replace_once(src, 'dev_info(dev, "Gecko R2: continuous DSI clock\\n");',
        'ctx->gecko_first_prepare = true;\n'
        '        dev_info(dev, "Gecko R3 handoff: lanes=%u format=%u flags=%#lx\\n",\n'
        '                 dsi->lanes, dsi->format, dsi->mode_flags);')
    # Give the DSI host its opportunity to defer without first resetting the
    # panel or taking a supply enable reference that would leak on deferral.
    anchor = "\tret = regulator_enable(ctx->supply);\n\tif (ret < 0)\n\t\treturn ret;\n\n\tmsleep(20);"
    src = replace_once(src, anchor,
        '\tif (ctx->panel_id == 2)\n\t\tgoto attach;\n\n' + anchor)
    src = replace_once(src,
        "\t// If we make it to this point, the display will initialize.\n",
        "attach:\n")
    src = replace_once(src, '\t\tdev_err(dev, "mipi_dsi_attach() failed: %d\\n", ret);\n'
        '\t\tdrm_panel_remove(&ctx->panel);\n\t\treturn ret;\n\t}\n\n\treturn 0;',
        '\t\tdrm_panel_remove(&ctx->panel);\n'
        '\t\tif (ctx->panel_id != 2)\n\t\t\tregulator_disable(ctx->supply);\n'
        '\t\treturn dev_err_probe(dev, ret, "DSI attach failed\\n");\n\t}\n'
        '\tdev_info(dev, "DSI attach complete\\n");\n\n\treturn 0;')
    src = replace_once(src,
        "    ret = regulator_enable(ctx->supply);\n    if (ret < 0) return ret;\n\n    msleep(120);",
        """    ret = regulator_enable(ctx->supply);
    if (ret < 0)
        return dev_err_probe(ctx->dev, ret, "panel supply enable failed\\n");

    if (ctx->gecko_first_prepare) {
        ctx->gecko_first_prepare = false;
        ctx->prepared = true;
        dev_info(ctx->dev, "Gecko R3 handoff: preserved boot panel; supply=%d reset=%d\\n",
                 regulator_is_enabled(ctx->supply),
                 ctx->reset_gpio ? gpiod_get_value_cansleep(ctx->reset_gpio) : -1);
        return 0;
    }

    msleep(120);""")
    src = replace_once(src,
        "    if (ctx->reset_gpio) {\n        gpiod_set_value_cansleep(ctx->reset_gpio, 1);\n"
        "        usleep_range(10000, 15000);",
        """    if (ctx->reset_gpio) {
        ret = gpiod_direction_output(ctx->reset_gpio, 1);
        if (ret) {
            regulator_disable(ctx->supply);
            return dev_err_probe(ctx->dev, ret, "failed to assert panel reset\\n");
        }
        usleep_range(10000, 15000);""")
    # A later disable must leave the software state and reference count
    # consistent even if sending DCS while leaving video mode fails.
    begin = src.index("static int jd9366_unprepare(")
    end = src.index("/* Experimental Gecko R1", begin)
    old = src[begin:end]
    new = replace_once(old, """	if (ret)
		return ret;

	ret = mipi_dsi_dcs_enter_sleep_mode(dsi);
	if (ret)
		return ret;
""", """	if (ret)
		dev_warn(ctx->dev, "display off failed: %d\\n", ret);

	ret = mipi_dsi_dcs_enter_sleep_mode(dsi);
	if (ret)
		dev_warn(ctx->dev, "sleep in failed: %d\\n", ret);
""")
    new = replace_once(new,
        "\t\tgpiod_set_value_cansleep(ctx->reset_gpio, 1);",
        '\t\tret = gpiod_direction_output(ctx->reset_gpio, 1);\n'
        '\t\tif (ret)\n\t\t\tdev_warn(ctx->dev, "reset assert failed: %d\\n", ret);')
    src = src[:begin] + new + src[end:]
    # Log DCS failures with the packet and reject incomplete writes.
    src = replace_once(src, """        if (ret < 0) {
            dev_err(&dsi->dev, "Gecko R1: DCS record %u failed: %zd\\n", i, ret);
            return ret;
        }""", """        if (ret != seq[i].len) {
            dev_err(&dsi->dev, "DCS record %u cmd %#02x len %u returned %zd\\n",
                    i, buf[0], seq[i].len, ret);
            return ret < 0 ? ret : -EIO;
        }
        dev_dbg(&dsi->dev, "DCS record %u cmd %#02x len %u sent\\n", i, buf[0], seq[i].len);""")
    path.write_text(src)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("upstream", type=Path)
    patch(parser.parse_args().upstream)


if __name__ == "__main__":
    main()
