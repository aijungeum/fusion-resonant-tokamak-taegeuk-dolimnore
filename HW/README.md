## 시뮬레이션 실행 명령어

--- 

### Verilator 실행 

```
rm -rf obj_dir && verilator --binary -Wall --top-module tb_taegeuk_ternary_power_ctrl \
  taegeuk_ternary_power_ctrl.sv tb_taegeuk_ternary_power_ctrl.sv && \
  ./obj_dir/Vtb_taegeuk_ternary_power_ctrl
```

---

### Yosys 0.71+ 합성 
```
brew install yosys  
```

```
yosys -p "
  read_verilog -sv taegeuk_ternary_power_ctrl.sv;
  hierarchy -check -top taegeuk_ternary_power_ctrl;
  proc; opt; fsm; opt; memory; opt;
  techmap; opt;
  stat
"
```
