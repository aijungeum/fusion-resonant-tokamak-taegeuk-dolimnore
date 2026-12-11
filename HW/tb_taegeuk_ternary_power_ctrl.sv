`timescale 1ns / 1ps

module tb_taegeuk_ternary_power_ctrl;

    localparam int NUM_CHANNELS = 72;
    localparam int DIST_WIDTH = 32;
    localparam int SENSOR_WIDTH = 16;
    localparam real CLK_PERIOD = 2.0;  // 500 MHz (2.0 ns)

    // DUT 입출력 신호 선언
    logic                                 clk;
    logic                                 rst_n;
    logic                                 valid_in;
    logic [           NUM_CHANNELS*2-1:0] enc_trit_vec_in;
    logic [                         15:0] session_key_in;
    logic [                          6:0] shift_slots_in;
    logic                                 cancel_mode_rho;

    logic [NUM_CHANNELS*SENSOR_WIDTH-1:0] sensor_mag_in;
    logic [             SENSOR_WIDTH-1:0] cfar_noise_est;

    logic [               DIST_WIDTH-1:0] r_plasma_sq_in;
    logic [               DIST_WIDTH-1:0] r_floor_sq_in;
    logic                                 zeroize_trig;

    logic                                 valid_out;
    logic                                 envelope_warn_9_4;
    logic                                 safety_envelope_ok;
    logic [               DIST_WIDTH+3:0] r_limit_9_4_sq_out;
    logic [             NUM_CHANNELS-1:0] elm_cfar_det_flags;
    logic [           NUM_CHANNELS*4-1:0] hbridge_gate_out;

    int                                   pass_count = 0;
    int                                   fail_count = 0;

    // 500 MHz 클럭 생성
    initial begin
        clk = 1'b0;
        forever #(CLK_PERIOD / 2.0) clk = ~clk;
    end

    // DUT 인스턴스화
    taegeuk_ternary_power_ctrl #(
        .NUM_CHANNELS(NUM_CHANNELS),
        .DIST_WIDTH  (DIST_WIDTH),
        .SENSOR_WIDTH(SENSOR_WIDTH)
    ) dut (
        .clk               (clk),
        .rst_n             (rst_n),
        .valid_in          (valid_in),
        .enc_trit_vec_in   (enc_trit_vec_in),
        .session_key_in    (session_key_in),
        .shift_slots_in    (shift_slots_in),
        .cancel_mode_rho   (cancel_mode_rho),
        .sensor_mag_in     (sensor_mag_in),
        .cfar_noise_est    (cfar_noise_est),
        .r_plasma_sq_in    (r_plasma_sq_in),
        .r_floor_sq_in     (r_floor_sq_in),
        .zeroize_trig      (zeroize_trig),
        .valid_out         (valid_out),
        .envelope_warn_9_4 (envelope_warn_9_4),
        .safety_envelope_ok(safety_envelope_ok),
        .r_limit_9_4_sq_out(r_limit_9_4_sq_out),
        .elm_cfar_det_flags(elm_cfar_det_flags),
        .hbridge_gate_out  (hbridge_gate_out)
    );

    // 검증용 어서션 헬퍼 태스크
    task automatic check_cond(input bit cond, input string msg);
        if (cond) begin
            $display("[PASS] %s", msg);
            pass_count++;
        end else begin
            $display("[FAIL] %s (Time=%0t ns)", msg, $time);
            fail_count++;
        end
    endtask

    // 4위상팔(W, X, Y, Z) 세션키 회전-XOR 암호화 헬퍼 함수
    function automatic logic [1:0] encode_4phase_trit(
        input logic [1:0] arm_sel, input logic [1:0] plain_trit, input logic [15:0] key);
        logic [1:0] arm_mask;
        case (arm_sel)
            2'd0: arm_mask = key[1:0] ^ key[3:2];
            2'd1: arm_mask = key[5:4] ^ key[7:6];
            2'd2: arm_mask = key[9:8] ^ key[11:10];
            2'd3: arm_mask = key[13:12] ^ key[15:14];
        endcase
        return plain_trit ^ arm_mask;
    endfunction


    // 특정 채널의 4비트 H-브리지 게이트 상태 추출 함수
    function automatic logic [3:0] get_ch_gate(input int ch);
        return hbridge_gate_out[ch*4+:4];
    endfunction

    // 테스트 시나리오 실행
    initial begin
        $display("=========================================================================");
        $display(
            " taegeuk_ternary_power_ctrl 500 MHz RTL (원리 복원판) 검증 테스트벤치");
        $display("=========================================================================");

        // 초기 리셋
        rst_n           = 1'b0;
        valid_in        = 1'b0;
        session_key_in  = 16'h94A3;
        enc_trit_vec_in = '0;
        shift_slots_in  = 7'd0;
        cancel_mode_rho = 1'b0;
        sensor_mag_in   = '0;
        cfar_noise_est  = 16'd100;  // 배경 노이즈 100 -> 2.25 OS-CFAR 임계값 = 225
        r_floor_sq_in   = 32'd10_000;  // r_floor = 100 (r_floor^2 = 10,000)
        r_plasma_sq_in  = 32'd50_625;  // r_limit = 225 (225^2 = 50,625, 정상 범위)
        zeroize_trig    = 1'b0;

        repeat (3) @(posedge clk);
        #0.1 rst_n = 1'b1;
        repeat (2) @(posedge clk);

        // ---------------------------------------------------------------------
        // [TEST 1] 4위상팔 암호화 패킷 복호화 + 돌림노래 13슬롯 회전 + H-브리지 디코딩
        // ---------------------------------------------------------------------
        @(negedge clk);
        for (int i = 0; i < NUM_CHANNELS; i++) begin
            logic [1:0] pt;
            if (i == 0) pt = 2'b01;  // Ch0 = +1
            else if (i == 36) pt = 2'b11;  // Ch36 = -1
            else pt = 2'b00;  // 나머지 = 0 (High-Z)
            enc_trit_vec_in[i*2+:2] = encode_4phase_trit(2'(i), pt, session_key_in);
        end
        shift_slots_in  = 7'd13;
        cancel_mode_rho = 1'b0;
        valid_in        = 1'b1;

        repeat (3) @(posedge clk);
        #0.1;

        check_cond(valid_out === 1'b1 && safety_envelope_ok === 1'b1 && envelope_warn_9_4 === 1'b0,
                   "TEST 1-1: 3-Clock 파이프라인 출력 활성 및 9/4 안전 포락선 정상 유지");
        check_cond(r_limit_9_4_sq_out === 36'd50_625, $sformatf(
                   "TEST 1-2: 36-bit 무손실 9/4 경계 제곱값 일치 (기대=50625, 실측=%0d)",
                   r_limit_9_4_sq_out
                   ));
        check_cond(get_ch_gate(13) === 4'b1001, $sformatf(
                   "TEST 1-3: 4위상 복호화 후 Ch0(+1) -> Ch13 순환 시프트 & 정위상(4'b1001) 일치 (실측=%4b)",
                   get_ch_gate(
                       13
                   )
                   ));
        check_cond(get_ch_gate(49) === 4'b0110, $sformatf(
                   "TEST 1-4: 4위상 복호화 후 Ch36(-1) -> Ch49 순환 시프트 & 역위상(4'b0110) 일치 (실측=%4b)",
                   get_ch_gate(
                       49
                   )
                   ));
        check_cond(get_ch_gate(0) === 4'b0000,
                   "TEST 1-5: 비활성 채널 High-Z(4'b0000) 개방 확인");

        // ---------------------------------------------------------------------
        // [TEST 2] 돌림노래 40슬롯 회전 + 전역 극성 반전(cancel_mode_rho=1)
        // ---------------------------------------------------------------------
        @(negedge clk);
        shift_slots_in  = 7'd40;
        cancel_mode_rho = 1'b1;

        repeat (3) @(posedge clk);
        #0.1;

        check_cond(get_ch_gate(40) === 4'b0110,
                   "TEST 2-1: 40슬롯 회전(Ch0->Ch40) 및 rho=1 전역 반전(+1 -> -1, 4'b0110) 일치");
        check_cond(get_ch_gate(4) === 4'b1001,
                   "TEST 2-2: 40슬롯 모듈로 회전(Ch36->Ch4) 및 rho=1 전역 반전(-1 -> +1, 4'b1001) 일치");


        // ---------------------------------------------------------------------
        // [TEST 3] Zero-MUL 2.25 OS-CFAR 기반 1-Clock 국소 ELM 자율 진압 검증
        // 배경 잡음 = 100 (임계값 2.25x = 225). Ch10에 스파이크 250 주입 -> 대기(0) 상태였으나
        // SW 개입 없이 하드웨어 스스로 1클럭 만에 역위상(-1, 4'b0110) 방어 투입 검증
        // ---------------------------------------------------------------------
        @(negedge clk);
        cancel_mode_rho          = 1'b0;
        sensor_mag_in[10*16+:16] = 16'd250;  // 250 > 225 (ELM 돌발 폭발!)
        sensor_mag_in[11*16+:16] = 16'd220;  // 220 <= 225 (정상 요동)

        @(posedge clk);  // 단 1클럭(2ns) 경과
        #0.1;

        check_cond(elm_cfar_det_flags === (72'd1 << 10),
                   "TEST 3-1: Zero-MUL 2.25 OS-CFAR 임계값(225) 판별 정확도 일치 (72채널 중 Ch10 단독 감지)");

        check_cond(get_ch_gate(10) === 4'b0110,
                   "TEST 3-2: Ch10 ELM 감지 즉시 SW 개입 없이 1-Clock(2ns) 자율 역위상(4'b0110) 진압 투입");

        // ELM 진압 완료 후 센서 정상 복귀
        @(negedge clk);
        sensor_mag_in = '0;
        @(posedge clk);
        #0.1;
        check_cond(get_ch_gate(10) === 4'b0000,
                   "TEST 3-3: ELM 소멸 후 Ch10 High-Z(4'b0000) 자동 복귀");

        // [TEST 3-4] 활성 +1 채널(Ch40)에 CFAR ELM 스파이크 발생 -> 반드시 -1(4'b0110)로 강제 전환 검증
        @(negedge clk);
        sensor_mag_in[40*16+:16] = 16'd260;  // 활성 +1 채널(Ch40)에 ELM 스파이크 주입
        sensor_mag_in[4*16  +: 16] = 16'd260; // 이미 역위상 -1인 채널(Ch4)에도 ELM 스파이크 주입

        @(posedge clk);  // 1클럭(2ns) 경과
        #0.1;
        check_cond(get_ch_gate(40) === 4'b0110,
                   "TEST 3-4: 활성 +1 채널(Ch40) CFAR 감지 시 역위상 -1(4'b0110) 강제 전환 일치");
        check_cond(get_ch_gate(4) === 4'b0110,
                   "TEST 3-5: 기존 -1 채널(Ch4) CFAR 감지 시 정위상 오반전 없이 -1(4'b0110) 방어 유지 일치");

        // 센서 초기화 후 원래 상태(+1, -1) 복귀 확인
        @(negedge clk);
        sensor_mag_in = '0;
        @(posedge clk);
        #0.1;

        // ---------------------------------------------------------------------
        // [TEST 4] 9/4 이중 방어선 인터록 검증
        // 1단계: r = 150 mm (22,500) -> 10,000 <= 22,500 < 50,625 -> 1차 경보(envelope_warn_9_4=1)
        // 2단계: r =  95 mm ( 9,025) -> 9,025 < 10,000 -> 2차 비상 0W 물리 차단(safety_envelope_ok=0)
        // ---------------------------------------------------------------------
        @(negedge clk);
        r_plasma_sq_in = 32'd22_500;  // 9/4 경계(225mm) 침범, 바닥(100mm) 이상
        @(posedge clk);
        #0.1;
        check_cond(envelope_warn_9_4 === 1'b1 && safety_envelope_ok === 1'b1,
                   "TEST 4-1: 9/4(225mm) 경계 침범 시 1차 능동 복원 경보(envelope_warn_9_4=1) 활성화");

        @(negedge clk);
        r_plasma_sq_in = 32'd9_025;  // 바닥 경계(100mm) 침범!
        @(posedge clk);
        #0.1;
        check_cond(safety_envelope_ok === 1'b0 && valid_out === 1'b0 && hbridge_gate_out === '0,
                   "TEST 4-2: 바닥 경계(100mm) 침범 시 1-Clock(2ns) 전 채널 High-Z(0W) 물리 차단 완료");

        // 경계 복구
        @(negedge clk);
        r_plasma_sq_in = 32'd50_625;
        repeat (3) @(posedge clk);
        #0.1;
        check_cond(safety_envelope_ok === 1'b1 && envelope_warn_9_4 === 1'b0,
                   "TEST 4-3: 경계 복구 시 정상 운전 자동 복귀");

        // ---------------------------------------------------------------------
        // [TEST 5] 비동기 긴급 보안 소거(zeroize_trig) 1-Clock 전 레지스터 물리 초기화
        // ---------------------------------------------------------------------
        @(negedge clk);
        zeroize_trig    = 1'b1;
        valid_in        = 1'b0;
        enc_trit_vec_in = '0;

        @(posedge clk);
        #0.1;
        check_cond(hbridge_gate_out === '0 && valid_out === 1'b0 && r_limit_9_4_sq_out === '0,
                   "TEST 5-1: zeroize_trig 인가 즉시 전 출력 및 파이프라인 물리 소거(0) 완료");

        @(negedge clk);
        zeroize_trig = 1'b0;
        repeat (3) @(posedge clk);
        #0.1;
        check_cond(hbridge_gate_out === '0 && valid_out === 1'b0,
                   "TEST 5-2: zeroize 해제 후 잔존 데이터 누출 0바이트 검증");

        // 최종 요약 출력
        $display("=========================================================================");
        $display(" 검증 요약: 총 %0d건 중 PASS = %0d건, FAIL = %0d건",
                 pass_count + fail_count, pass_count, fail_count);
        $display("=========================================================================");

        if (fail_count == 0) begin
            $display(" >>> ALL RTL VERIFICATION TESTS PASSED! <<<");
        end else begin
            $display(" >>> SOME TESTS FAILED! CHECK WAVEFORM! <<<");
        end

        $finish;
    end

endmodule
