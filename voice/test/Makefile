# Tests of the voice part. BENCH=block (voice block alone) or BENCH=chip (plugged into the IO Engine).
SIM ?= icarus
FST ?= -fst
TOPLEVEL_LANG ?= verilog
BENCH ?= block
# This folder, through the space-free link (make cannot handle the space in "jane street").
HERE ?= $(PWD)/
RTL = $(HERE)../rtl
SRC = $(HERE)../../src
export PYTHONPATH := $(HERE):$(HERE)../model:$(HERE)../../test:$(PYTHONPATH)

VERILOG_SOURCES = $(addprefix $(RTL)/,voice_block.v voice_features.v voice_net.v voice_rom.v)
ifeq ($(BENCH),block)
VERILOG_SOURCES += $(HERE)tb_block.v
TOPLEVEL = tb_block
COCOTB_TEST_MODULES ?= test_voice_block
else
VERILOG_SOURCES += $(RTL)/voice_chip.v $(addprefix $(SRC)/,io_core.v engine.v host_link.v spi_target.v prog_mem.v fifo.v recorder.v rec_buffer.v)
# The core's recorder uses an SRAM macro: IHP's simulation model of it.
VERILOG_SOURCES += $(addprefix $(HERE)../../test/sram_model/,RM_IHPSG13_1P_1024x32_c2_bm_bist.v RM_IHPSG13_1P_core_behavioral_bm_bist.v)
COMPILE_ARGS += -DFUNCTIONAL -DSIM
VERILOG_SOURCES += $(HERE)tb_chip.v $(HERE)../../test/ref/uart_tx.v
TOPLEVEL = tb_chip
COCOTB_TEST_MODULES ?= test_voice_chip
endif
include $(shell cocotb-config --makefiles)/Makefile.sim
