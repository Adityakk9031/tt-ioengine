# SRAM simulation model

IHP's own Verilog model of the `RM_IHPSG13_1P_1024x32_c2_bm_bist` memory macro (1024 words x 32 bits),
copied unchanged from the IHP Open PDK (`ihp-sg13cmos5l/libs.ref/sg13cmos5l_sram/verilog`, PDK version
`e73adb4045731ddec21634146d536380057f6a26`). Copyright IHP PDK Authors, Apache 2.0.

The tests use it for the recorder's deep buffer (`src/rec_buffer.v`), on the source code and on the gates.
On the chip, the real macro from the PDK takes its place (`MACROS` in `src/config.json`).
