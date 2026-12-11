# ============================================================================
# 파일명: taegeuk_ternary_power_ctrl.xdc
# 대상  : 태극 공명 토카막 72방위각 균형 3진 H-브리지 전력 제어기 (500 MHz RTL)
# 목표  : 500 MHz (Period = 2.000 ns) 단일 클럭 도메인 타이밍 폐쇄(Timing Closure)
# 호환  : AMD Vivado / Synopsys Design Compiler / OpenLane SDC 표준 호환
# ============================================================================

# ----------------------------------------------------------------------------
# 1. 주 시스템 클럭 정의 (500 MHz -> 주기 2.000 ns, 듀티비 50%)
# ----------------------------------------------------------------------------
create_clock -period 2.000 -name sys_clk_500m -waveform {0.000 1.000} [get_ports clk]

# 클럭 불확실성 (Jitter + Skew 마진 설정: Setup 60 ps, Hold 20 ps)
set_clock_uncertainty -setup 0.060 [get_clocks sys_clk_500m]
set_clock_uncertainty -hold  0.020 [get_clocks sys_clk_500m]

# ----------------------------------------------------------------------------
# 2. 비동기 리셋 및 긴급 보안 소거(Zeroize) 비동기 경로 제약
# ----------------------------------------------------------------------------
# 비동기 액티브-로우 리셋(rst_n)의 복구/제거 타이밍 완화
set_false_path -from [get_ports rst_n]

# 긴급 보안 소거(zeroize_trig)는 비동기 외부 트리거로 1클럭 내 즉시 차단되므로
# 입력 셋업 경로를 비동기 예외 처리하고 출력 차단 속도만 최우선 보장
set_false_path -from [get_ports zeroize_trig]

# ----------------------------------------------------------------------------
# 3. 동기식 입력 포트 지연 제약 (SW AI 정책 및 9/4 센서 인터페이스)
#    2.000 ns 주기 내 외부 SoC/ADC 출력 지연 및 배선 여유분(0.45 ns ~ 0.65 ns) 반영
# ----------------------------------------------------------------------------
set_input_delay -clock [get_clocks sys_clk_500m] -max 0.600 [get_ports {valid_in cancel_mode_rho}]
set_input_delay -clock [get_clocks sys_clk_500m] -min 0.150 [get_ports {valid_in cancel_mode_rho}]

set_input_delay -clock [get_clocks sys_clk_500m] -max 0.650 [get_ports {trit_vec_in[*]}]
set_input_delay -clock [get_clocks sys_clk_500m] -min 0.150 [get_ports {trit_vec_in[*]}]

set_input_delay -clock [get_clocks sys_clk_500m] -max 0.550 [get_ports {shift_slots_in[*]}]
set_input_delay -clock [get_clocks sys_clk_500m] -min 0.150 [get_ports {shift_slots_in[*]}]

# 9/4 바닥 경계 안전 인터록 센서 입력 (초저지연 직결 경로)
set_input_delay -clock [get_clocks sys_clk_500m] -max 0.500 [get_ports {r_plasma_sq_in[*] r_floor_sq_in[*]}]
set_input_delay -clock [get_clocks sys_clk_500m] -min 0.120 [get_ports {r_plasma_sq_in[*] r_floor_sq_in[*]}]

# ----------------------------------------------------------------------------
# 4. 동기식 출력 포트 지연 제약 (288-bit H-브리지 게이트 드라이버 직결 핀)
#    GaN/SiC 게이트 드라이버 셋업 시간 및 보드 배선 스큐(Max 0.55 ns) 보장
# ----------------------------------------------------------------------------
set_output_delay -clock [get_clocks sys_clk_500m] -max 0.550 [get_ports {hbridge_gate_out[*]}]
set_output_delay -clock [get_clocks sys_clk_500m] -min -0.100 [get_ports {hbridge_gate_out[*]}]

set_output_delay -clock [get_clocks sys_clk_500m] -max 0.500 [get_ports {valid_out safety_envelope_ok}]
set_output_delay -clock [get_clocks sys_clk_500m] -min -0.100 [get_ports {valid_out safety_envelope_ok}]

set_output_delay -clock [get_clocks sys_clk_500m] -max 0.650 [get_ports {r_limit_9_4_sq_out[*]}]
set_output_delay -clock [get_clocks sys_clk_500m] -min -0.100 [get_ports {r_limit_9_4_sq_out[*]}]

# ----------------------------------------------------------------------------
# 5. 고팬아웃(High-Fanout) 및 물리적 합성 최적화 제약 (500 MHz WNS >= 0 보장)
# ----------------------------------------------------------------------------
# 72채널 H-브리지 출력 레지스터를 IOB(Input/Output Block) 플립플롭에 직접 배치하여
# 288개 게이트 드라이버 핀 간 채널 스큐(Channel-to-Channel Skew)를 최소화
set_property IOB TRUE [get_ports {hbridge_gate_out[*]}]
set_property IOB TRUE [get_ports {safety_envelope_ok valid_out}]

# 72-슬롯 배럴 시프터 제어 신호(st1_shift) 및 인터록 신호의 팬아웃 제한(최대 32)
set_max_fanout 32 [get_cells -hierarchical -filter {NAME =~ *st1_shift_reg*}]
set_max_fanout 32 [get_nets interlock_safe_comb]

# DSP 곱셈기 사용 금지 재확인 (순수 LUT/Carry 체인 합성 강제)
set_property USE_DSP NO [get_cells -hierarchical]
