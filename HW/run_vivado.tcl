# vivado -mode batch -source run_vivado.tcl

read_verilog -sv taegeuk_ternary_power_ctrl.sv
read_xdc taegeuk_ternary_power_ctrl.xdc

# 대상 FPGA 칩 지정 (예: Xilinx UltraScale+ 고성능 칩)
synth_design -top taegeuk_ternary_power_ctrl -part xczu9eg-ffvb1156-2-e
opt_design
place_design
route_design

# 논문 첨부용 핵심 리포트 3종 자동 출력
report_timing_summary -file timing_500mhz.rpt
report_utilization    -file utilization_zeromul.rpt
report_power          -file power_500mhz.rpt
