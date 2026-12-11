# ============================================================================
# 태극 공명 토카막 500 MHz (2.0 ns) Zero-MUL 타이밍 및 물리 제약 파일 (.xdc)
# ============================================================================

# 1. 500 MHz 주 시스템 클럭 정의 (주기 = 2.000 ns, 듀티 50%)
create_clock -period 2.000 -name sys_clk_500m -waveform {0.000 1.000} [get_ports clk]

# 2. 비동기 리셋(rst_n) 거짓 경로 지정 (zeroize_trig는 동기식 최우선 입력으로 처리)
set_false_path -from [get_ports rst_n]

# 3. 입력 지연 제약 (500 MHz 주기 2.0 ns 기준 신호별 셋업/홀드 여유 세분화)
set_input_delay -clock [get_clocks sys_clk_500m] -max 0.650 [get_ports {enc_trit_vec_in[*]}]
set_input_delay -clock [get_clocks sys_clk_500m] -min 0.150 [get_ports {enc_trit_vec_in[*]}]

set_input_delay -clock [get_clocks sys_clk_500m] -max 0.550 [get_ports {session_key_in[*]}]
set_input_delay -clock [get_clocks sys_clk_500m] -min 0.150 [get_ports {session_key_in[*]}]

set_input_delay -clock [get_clocks sys_clk_500m] -max 0.650 [get_ports {sensor_mag_in[*]}]
set_input_delay -clock [get_clocks sys_clk_500m] -min 0.150 [get_ports {sensor_mag_in[*]}]

set_input_delay -clock [get_clocks sys_clk_500m] -max 0.400 [get_ports {cfar_noise_est[*]}]
set_input_delay -clock [get_clocks sys_clk_500m] -min 0.120 [get_ports {cfar_noise_est[*]}]

set_input_delay -clock [get_clocks sys_clk_500m] -max 0.500 [get_ports {
    valid_in
    shift_slots_in[*]
    cancel_mode_rho
    r_plasma_sq_in[*]
    r_floor_sq_in[*]
    zeroize_trig
}]
set_input_delay -clock [get_clocks sys_clk_500m] -min 0.120 [get_ports {
    valid_in
    shift_slots_in[*]
    cancel_mode_rho
    r_plasma_sq_in[*]
    r_floor_sq_in[*]
    zeroize_trig
}]

# 4. 출력 지연 제약 (H-브리지 게이트 드라이버 및 이중 방어선 인터록 출력)
set_output_delay -clock [get_clocks sys_clk_500m] -max 0.600 [get_ports {
    valid_out
    envelope_warn_9_4
    safety_envelope_ok
    r_limit_9_4_sq_out[*]
    elm_cfar_det_flags[*]
    hbridge_gate_out[*]
}]
set_output_delay -clock [get_clocks sys_clk_500m] -min 0.100 [get_ports {
    valid_out
    envelope_warn_9_4
    safety_envelope_ok
    r_limit_9_4_sq_out[*]
    elm_cfar_det_flags[*]
    hbridge_gate_out[*]
}]
