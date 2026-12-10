import pathlib,sys,re
rows = [bytes.fromhex(x) for x in "e00100 e10193 e20165 e301f8 800103 e00101 000100 01016a 030100 04016c 170100 1801d7 190101 1a0100 1b01d7 1c0101 1f0170 20012d 21012d 22017e 350128 370119 380105 390100 3a0101 3c017c 3d01ff 3e01ff 3f017f 400106 4101a0 43011e 44010b 450128 55010f 5701a9 59010a 5a012e 5b011a 5c0115 5d017f 5e0157 5f0143 600136 610131 620122 630127 640111 65012a 66012a 67012a 680149 690138 6a0140 6b0132 6c012e 6d0121 6e0110 6f0102 70017f 710157 720143 730136 740131 750122 760127 770111 78012a 79012a 7a012a 7b0149 7c0138 7d0140 7e0132 7f012e 800121 810110 820102 e00102 000152 010155 020155 030150 040177 050157 060155 07014e 08014c 09015f 0a014a 0b0148 0c0155 0d0146 0e0144 0f0140 100155 110155 120155 130155 140155 150155 160153 170155 180155 190151 1a0177 1b0157 1c0155 1d014f 1e014d 1f015f 20014b 210149 220155 230147 240145 250141 260155 270155 280155 290155 2a0155 2b0155 2c0113 2d0115 2e0115 2f0101 300137 310117 320115 33010d 34010f 350115 360105 370107 380115 390109 3a010b 3b0111 3c0115 3d0115 3e0115 3f0115 400115 410115 420112 430115 440115 450100 460137 470117 480115 49010c 4a010e 4b0115 4c0104 4d0106 4e0115 4f0108 50010a 510110 520115 530115 540115 550115 560115 570115 580140 5b0110 5c0106 5d0140 5e0100 5f0100 600140 610103 620104 63016c 64016c 650175 660108 6701b4 680108 69016c 6a016c 6b010c 6d0100 6e0100 6f0188 7501bb 760100 770105 78012a e00104 090111 0e0148 2b012b 2d0103 2e0144 e00105 120172 e00100 e60102 e7010c 110000 fefe78 290000 fefe05 ffff00".split()]
assert len(rows)==208 and rows[-1]==bytes.fromhex('ffff00')
rows=rows[:-1]
assert sum(r[1] in (0,1) for r in rows)==205
assert [r[2] for r in rows if r[1]==254]==[120,5]
entries='\n'.join('        { %d, 0, 0, 0 },'%v if n==254 else '        { 0, 0x%02x, %d, 0x%02x },'%(c,n+1,v) for c,n,v in rows)
fn = r'''/* Experimental Gecko R1 LCD register sequence; hardware untested. */
static int jd9366_gecko_r1_init(struct mipi_dsi_device *dsi)
{
    static const struct { u8 delay_ms, cmd, len, value; } seq[] = {
ENTRIES
    };
    unsigned int i;
    ssize_t ret;
    u8 buf[2];
    for (i = 0; i < ARRAY_SIZE(seq); i++) {
        if (seq[i].delay_ms) {
            msleep(seq[i].delay_ms);
            continue;
        }
        buf[0] = seq[i].cmd;
        buf[1] = seq[i].value;
        ret = mipi_dsi_dcs_write_buffer(dsi, buf, seq[i].len);
        if (ret < 0) {
            dev_err(&dsi->dev, "Gecko R1: DCS record %u failed: %zd\n", i, ret);
            return ret;
        }
    }
    dev_info(&dsi->dev, "Gecko R1: stock LCD sequence completed\n");
    return 0;
}

'''.replace('ENTRIES',entries)
p=pathlib.Path(sys.argv[1])/'kernel/drivers/jd9366-ga36mbv1-2.c'
s=p.read_text()
anchor='static int jd9366_prepare(struct drm_panel *panel)'
assert s.count(anchor)==1 and 'jd9366_gecko_r1_init' not in s
old=r'if\s*\(ctx->panel_id\s*==\s*2\)\s*\{\s*jd9366_panel_2_init_sequence\(dsi\);\s*\}'
new='''if (ctx->panel_id == 2) {
        ret = jd9366_gecko_r1_init(dsi);
        if (ret < 0) {
            if (ctx->reset_gpio)
                gpiod_set_value_cansleep(ctx->reset_gpio, 1);
            regulator_disable(ctx->supply);
            return ret;
        }
        ctx->prepared = true;
        return 0;
    }'''
s,n=re.subn(old,new,s)
assert n==1
s,n=re.subn(r'static int\s+jd9366_panel_2_init_sequence\(', 'static int __maybe_unused jd9366_panel_2_init_sequence(',s)
assert n==1
p.write_text(s.replace(anchor,fn+anchor))
print('Gecko R1 patch applied')
