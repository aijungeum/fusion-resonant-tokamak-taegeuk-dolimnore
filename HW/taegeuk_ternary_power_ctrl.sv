`timescale 1ns / 1ps
(* use_dsp = "no" *) module taegeuk_ternary_power_ctrl #(
    parameter int NUM_CHANNELS = 72,
    parameter int DIST_WIDTH   = 32,
    parameter int SENSOR_WIDTH = 16
) (
    input logic clk,
    input logic rst_n,

    // [1] 4위상팔 암호화 제어 패킷 & 세션키
    input logic                      valid_in,
    input logic [NUM_CHANNELS*2-1:0] enc_trit_vec_in,  // 4위상팔 회전-XOR 암호화 트릿
    input logic [              15:0] session_key_in,   // 4위상팔(W,X,Y,Z) 세션키
    input logic [               6:0] shift_slots_in,
    input logic                      cancel_mode_rho,

    // [2] 하드웨어 직결 2.25 OS-CFAR ELM 자율 감지 센서
    input logic [NUM_CHANNELS*SENSOR_WIDTH-1:0] sensor_mag_in,
    input logic [             SENSOR_WIDTH-1:0] cfar_noise_est,

    // [3] 이중 방어선 9/4 안전 인터록 & 긴급 소거(Zeroize)
    input logic [DIST_WIDTH-1:0] r_plasma_sq_in,
    input logic [DIST_WIDTH-1:0] r_floor_sq_in,
    input logic                  zeroize_trig,

    // [4] 출력 핀 (36-bit 무손실 9/4 경계값, 이중 안전 플래그, 288-bit H-브리지 게이트)
    output logic valid_out,
    output logic envelope_warn_9_4,  // 1: 9/4(225mm) 경계 침범 -> 자율 척력 증폭 활성
    output logic safety_envelope_ok,  // 1: 바닥 경계(100mm) 안전, 0: 즉시 물리 차단
    output logic [DIST_WIDTH+3:0] r_limit_9_4_sq_out,  // 36-bit 오버플로우 방지
    output logic [NUM_CHANNELS-1:0] elm_cfar_det_flags,  // 2.25 OS-CFAR ELM 감지 플래그
    output logic [NUM_CHANNELS*4-1:0] hbridge_gate_out
);

    // ------------------------------------------------------------------------
    // [조합 논리 A] 36-bit Zero-MUL 9/4 이중 경계 비교기 & 2.25 OS-CFAR 비교기
    // ------------------------------------------------------------------------
    logic [  DIST_WIDTH+3:0] r_limit_sq_comb;
    logic [  DIST_WIDTH+3:0] r_plasma_ext;
    logic [  DIST_WIDTH+3:0] r_floor_ext;
    logic                    interlock_safe_comb;
    logic                    warn_9_4_comb;

    // 2.25 OS-CFAR 임계값: T = 2.25 * noise = ((noise << 3) + noise) >> 2
    logic [SENSOR_WIDTH+3:0] cfar_thresh_2_25;
    logic [NUM_CHANNELS-1:0] cfar_flags_comb;

    always_comb begin
        r_plasma_ext        = {4'b0000, r_plasma_sq_in};
        r_floor_ext         = {4'b0000, r_floor_sq_in};
        r_limit_sq_comb     = (r_floor_ext << 2) + r_floor_ext + (r_floor_ext >> 4);

        interlock_safe_comb = (r_plasma_ext >= r_floor_ext) && (!zeroize_trig);
        warn_9_4_comb       = (r_plasma_ext < r_limit_sq_comb) && interlock_safe_comb;

        cfar_thresh_2_25    = (({4'b0000, cfar_noise_est} << 3) + {4'b0000, cfar_noise_est}) >> 2;
        for (int c = 0; c < NUM_CHANNELS; c++) begin
            logic [SENSOR_WIDTH-1:0] s_val;
            s_val = sensor_mag_in[c*SENSOR_WIDTH+:SENSOR_WIDTH];
            cfar_flags_comb[c] = ({4'b0000, s_val} > cfar_thresh_2_25);
        end
    end

    // ------------------------------------------------------------------------
    // [Stage 1] 0-클럭 4위상팔(W,X,Y,Z) 인라인 복호화 + 입력 래치
    // ------------------------------------------------------------------------
    logic [1:0] st1_trit[0:NUM_CHANNELS-1];
    logic [6:0] st1_shift;
    logic st1_rho;
    logic st1_valid;

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            st1_valid <= 1'b0;
            st1_shift <= 7'd0;
            st1_rho   <= 1'b0;
            for (int i = 0; i < NUM_CHANNELS; i++) st1_trit[i] <= 2'b00;
        end else if (zeroize_trig) begin
            st1_valid <= 1'b0;
            st1_shift <= 7'd0;
            st1_rho   <= 1'b0;
            for (int i = 0; i < NUM_CHANNELS; i++) st1_trit[i] <= 2'b00;
        end else begin
            st1_valid <= valid_in;
            st1_rho   <= cancel_mode_rho;
            st1_shift <= (shift_slots_in >= 7'd72) ? (shift_slots_in - 7'd72) : shift_slots_in;

            for (int i = 0; i < NUM_CHANNELS; i++) begin
                // 4위상팔(W=0, X=4, Y=8, Z=12비트 회전) 복호화 마스크
                logic [1:0] arm_mask;
                logic [1:0] raw_dec;
                case (i[1:0])
                    2'd0: arm_mask = session_key_in[1:0] ^ session_key_in[3:2];
                    2'd1: arm_mask = session_key_in[5:4] ^ session_key_in[7:6];
                    2'd2: arm_mask = session_key_in[9:8] ^ session_key_in[11:10];
                    2'd3: arm_mask = session_key_in[13:12] ^ session_key_in[15:14];
                endcase
                raw_dec = enc_trit_vec_in[i*2+:2] ^ arm_mask;
                st1_trit[i] <= (raw_dec == 2'b10) ? 2'b00 : raw_dec;
            end
        end
    end

    // ------------------------------------------------------------------------
    // [Stage 2] 돌림노래 72-슬롯 배럴 순환 시프터
    // ------------------------------------------------------------------------
    logic [1:0] comb_shifted    [0:NUM_CHANNELS-1];
    logic [1:0] st2_trit_shifted[0:NUM_CHANNELS-1];
    logic       st2_rho;
    logic       st2_valid;

    always_comb begin
        logic [6:0] src_idx;
        for (int i = 0; i < NUM_CHANNELS; i++) begin
            logic [6:0] ch_idx;
            ch_idx = 7'(i);
            src_idx = (ch_idx >= st1_shift) ? (ch_idx - st1_shift) : (ch_idx + 7'd72 - st1_shift);
            comb_shifted[i] = st1_trit[src_idx];
        end
    end

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            st2_valid <= 1'b0;
            st2_rho   <= 1'b0;
            for (int i = 0; i < NUM_CHANNELS; i++) st2_trit_shifted[i] <= 2'b00;
        end else if (zeroize_trig) begin
            st2_valid <= 1'b0;
            st2_rho   <= 1'b0;
            for (int i = 0; i < NUM_CHANNELS; i++) st2_trit_shifted[i] <= 2'b00;
        end else begin
            st2_valid <= st1_valid;
            st2_rho   <= st1_rho;
            for (int i = 0; i < NUM_CHANNELS; i++) st2_trit_shifted[i] <= comb_shifted[i];
        end
    end

    // ------------------------------------------------------------------------
    // [긴급 보안 소거(Zeroize) 영구 잠금 래치]
    // ------------------------------------------------------------------------
    logic zeroize_latched;

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) zeroize_latched <= 1'b0;
        else if (zeroize_trig) zeroize_latched <= 1'b1;
    end

    // ------------------------------------------------------------------------
    // [Stage 3] 2.25 OS-CFAR 자율 ELM 역위상 진압 + 9/4 인터록 + H-브리지 출력
    // ------------------------------------------------------------------------
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            valid_out          <= 1'b0;
            envelope_warn_9_4  <= 1'b0;
            safety_envelope_ok <= 1'b0;
            r_limit_9_4_sq_out <= '0;
            elm_cfar_det_flags <= '0;
            hbridge_gate_out   <= '0;
        end else if (zeroize_trig) begin
            valid_out          <= 1'b0;
            envelope_warn_9_4  <= 1'b0;
            safety_envelope_ok <= 1'b0;
            r_limit_9_4_sq_out <= '0;
            elm_cfar_det_flags <= '0;
            hbridge_gate_out   <= '0;
        end else begin
            valid_out          <= st2_valid && interlock_safe_comb && (!zeroize_latched);
            envelope_warn_9_4  <= warn_9_4_comb && (!zeroize_latched);
            safety_envelope_ok <= interlock_safe_comb && (!zeroize_latched);
            r_limit_9_4_sq_out <= zeroize_latched ? '0 : r_limit_sq_comb;
            elm_cfar_det_flags <= zeroize_latched ? '0 : cfar_flags_comb;

            if (!interlock_safe_comb || zeroize_latched) begin
                hbridge_gate_out <= '0;
            end else begin
                for (int ch = 0; ch < NUM_CHANNELS; ch++) begin
                    logic [1:0] raw_t;
                    logic [1:0] eff_t;
                    logic       local_invert;
                    raw_t = st2_trit_shifted[ch];

                    // 전역 극성 반전(st2_rho) 또는 2.25 OS-CFAR 국소 ELM 감지 시 자율 역위상 전환
                    local_invert = st2_rho ^ cfar_flags_comb[ch];

                    if (cfar_flags_comb[ch] && (raw_t == 2'b00)) begin
                        // ELM 감지 채널이 대기(0) 상태였더라도 즉시 역위상(-1) 척력 방어 투입
                        eff_t = 2'b11;
                    end else if (local_invert && (raw_t[0] == 1'b1)) begin
                        eff_t = {~raw_t[1], 1'b1};
                    end else begin
                        eff_t = raw_t;
                    end

                    case (eff_t)
                        2'b01:   hbridge_gate_out[ch*4+:4] <= 4'b1001;  // +1 정위상
                        2'b11:   hbridge_gate_out[ch*4+:4] <= 4'b0110;  // -1 역위상
                        default: hbridge_gate_out[ch*4+:4] <= 4'b0000;  //  0 High-Z 회생
                    endcase
                end
            end
        end
    end

endmodule
