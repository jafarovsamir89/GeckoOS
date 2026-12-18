"""Defer Gecko panel reset and DCS initialization until the DSI host is attached."""
import argparse
import hashlib
from pathlib import Path
import re
import subprocess
import sys


STOCK_SEQUENCE_SHA = "605fdc8b5ac88b9858b0f8520a0da03e7383eed80e4b49d9712bc9e80a9f3caf"


def replace_once(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f"Expected exactly one source anchor: {old!r}")
    return source.replace(old, new, 1)


def checked_sequence(source):
    pattern = re.compile(
        r"^\s*(?:mipi_dsi_dcs_write_seq\(dsi, 0x([0-9a-f]{2})(?:, 0x([0-9a-f]{2}))?\)|"
        r"msleep\((\d+)\));",
        flags=re.I | re.M,
    )
    statements = pattern.findall(source)
    encoded = bytearray()
    rows = []
    for command, value, delay in statements:
        if delay:
            amount = int(delay)
            encoded.extend((0xfe, 0xfe, amount))
            rows.append(f"        {{ .delay_ms = {amount} }},")
            continue

        command_value = int(command, 16)
        argc = int(bool(value))
        encoded.extend((command_value, argc))
        if value:
            data_value = int(value, 16)
            encoded.append(data_value)
            rows.append(
                f"        {{ .cmd = 0x{command_value:02x}, .argc = 1, .value = 0x{data_value:02x} }},"
            )
        else:
            rows.append(f"        {{ .cmd = 0x{command_value:02x}, .argc = 0 }},")

    encoded.extend((0xff, 0xff, 0))
    if len(statements) != 149 or hashlib.sha256(encoded).hexdigest() != STOCK_SEQUENCE_SHA:
        raise ValueError("Reconstructed sequence differs from the U-Boot table")
    return rows


def patch(root):
    selected = Path(__file__).with_name("patch_r3_selected.py")
    subprocess.run([sys.executable, str(selected), str(root)], check=True)

    path = root / "kernel/drivers/jd9366-ga36mbv1-2.c"
    source = path.read_text()

    start = source.index("static int jd9366_gecko_selected_init(")
    end = source.index("\n}\n", start) + 3
    original = source[start:end]
    rows = checked_sequence(original)
    function = """static int jd9366_gecko_selected_init(struct mipi_dsi_device *dsi)
{
    struct gecko_init_cmd {
        u8 cmd;
        u8 value;
        u8 argc;
        u16 delay_ms;
    };
    static const struct gecko_init_cmd seq[] = {
%s
    };
    unsigned int i;
    u8 packet[2];
    ssize_t ret;
    u8 mode;
    u8 pixel_format;
    u8 display_mode;

    for (i = 0; i < ARRAY_SIZE(seq); i++) {
        if (seq[i].delay_ms) {
            msleep(seq[i].delay_ms);
            continue;
        }

        if (seq[i].cmd == 0x29) {
            packet[0] = 0x3a;
            packet[1] = 0x77;
            ret = mipi_dsi_dcs_write_buffer(dsi, packet, sizeof(packet));
            if (ret != sizeof(packet))
                dev_warn(&dsi->dev,
                         "Gecko R9: SET_PIXEL_FORMAT 0x77 returned %%zd\\n", ret);
            else
                dev_info(&dsi->dev, "Gecko R9: SET_PIXEL_FORMAT 0x77 sent\\n");
        }

        packet[0] = seq[i].cmd;
        if (seq[i].argc)
            packet[1] = seq[i].value;
        ret = mipi_dsi_dcs_write_buffer(dsi, packet, 1 + seq[i].argc);
        if (ret != 1 + seq[i].argc) {
            dev_err(&dsi->dev,
                    "Gecko R4 selected: DCS record %%u cmd %%#02x len %%u returned %%zd\\n",
                    i, packet[0], 1 + seq[i].argc, ret);
            return ret < 0 ? ret : -EIO;
        }
    }

    ret = mipi_dsi_dcs_read(dsi, MIPI_DCS_GET_POWER_MODE, &mode, sizeof(mode));
    if (ret != sizeof(mode))
        dev_warn(&dsi->dev,
                 "Gecko R7: GET_POWER_MODE read returned %%zd\\n", ret);
    else
        dev_info(&dsi->dev, "Gecko R7: GET_POWER_MODE=%%#02x\\n", mode);

    ret = mipi_dsi_dcs_get_pixel_format(dsi, &pixel_format);
    if (ret)
        dev_warn(&dsi->dev,
                 "Gecko R9: GET_PIXEL_FORMAT read returned %%d\\n", ret);
    else
        dev_info(&dsi->dev,
                 "Gecko R9: GET_PIXEL_FORMAT=%%#02x\\n", pixel_format);

    ret = mipi_dsi_dcs_read(dsi, MIPI_DCS_GET_DISPLAY_MODE,
                            &display_mode, sizeof(display_mode));
    if (ret != sizeof(display_mode))
        dev_warn(&dsi->dev,
                 "Gecko R8: GET_DISPLAY_MODE read returned %%zd\\n", ret);
    else
        dev_info(&dsi->dev,
                 "Gecko R8: GET_DISPLAY_MODE=%%#02x\\n", display_mode);

    dev_info(&dsi->dev, "Gecko R3 selected: U-Boot LCD sequence completed\\n");
    return 0;
}
""" % "\n".join(rows)
    source = source[:start] + function + source[end:]

    source = replace_once(
        source,
        'devm_gpiod_get_optional(dev, "reset", GPIOD_OUT_LOW)',
        'devm_gpiod_get_optional(dev, "reset", ctx->panel_id == 2 ? GPIOD_ASIS : GPIOD_OUT_LOW)',
    )

    probe = source.index("static int jd9366_probe(")
    start = source.index("\tret = regulator_enable(ctx->supply);", probe)
    end = source.index("\n\t// If we make it to this point, the display will initialize.\n", start)
    block = source[start:end]
    guarded = "\tif (ctx->panel_id != 2) {\n"
    guarded += "".join("\t" + line if line.strip() else line for line in block.splitlines(keepends=True))
    guarded += "\t} else {\n"
    guarded += '\t\tdev_info(dev, "Gecko R4: defer reset and DCS init until DSI host is ready\\n");\n'
    guarded += "\t}\n"
    source = source[:start] + guarded + source[end:]

    source = replace_once(
        source,
        "    if (ctx->reset_gpio) {\n"
        "        gpiod_set_value_cansleep(ctx->reset_gpio, 1);\n"
        "        usleep_range(10000, 15000);",
        "    if (ctx->reset_gpio) {\n"
        "        ret = gpiod_direction_output(ctx->reset_gpio, 1);\n"
        "        if (ret) {\n"
        "            regulator_disable(ctx->supply);\n"
        "            return dev_err_probe(ctx->dev, ret, \"failed to configure panel reset\\n\");\n"
        "        }\n"
        "        usleep_range(10000, 15000);",
    )

    path.write_text(source)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("upstream", type=Path)
    patch(parser.parse_args().upstream)


if __name__ == "__main__":
    main()

