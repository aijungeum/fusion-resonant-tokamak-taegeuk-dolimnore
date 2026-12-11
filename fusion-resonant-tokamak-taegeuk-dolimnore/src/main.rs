// cargo run --release      # simulation
// cargo test --release     # unit test
//
mod constants;
mod helical_vortex_3d;
mod hw_interlock;
mod potential_well;
mod staggered_canon;
mod ternary_power;
mod wave_lattice_2d;

#[cfg(test)]
mod tests;

use constants::{GAMMA_TR_EXACT, R_FLOOR_MM, R_WALL_MM};
use helical_vortex_3d::simulate_3d_helical_vortex;
use hw_interlock::{InterlockState, hw_check_9_4_interlock};
use potential_well::simulate_potential_well_convergence;
use staggered_canon::{simulate_adiabatic_soft_rampup, simulate_staggered_canon_lockin};
use ternary_power::simulate_ternary_hbridge_power;
use wave_lattice_2d::simulate_and_export_2d_wave_lattice;

fn main() {
    println!("=========================================================================");
    println!(
        " 태극 공명 토카막(R_wall={:.0}mm) 수식 모델 수치 검증 시뮬레이터",
        R_WALL_MM
    );
    println!("=========================================================================\n");

    // [검증 1] 9/4 유효 퍼텐셜 우물 U_eff(r) 자발적 에너지 껍질 수렴
    println!("[1] 9/4 (2.25) 유효 퍼텐셜 우물 U_eff(r) 평형 반경 수렴 검증");
    println!(
        "    이론적 무차원 자기-RF 결합비 Gamma_TR = {:.6}",
        GAMMA_TR_EXACT
    );
    for &init_r in &[130.0, 180.0, 290.0, 350.0] {
        let res = simulate_potential_well_convergence(init_r, 50_000, 0.0005);
        println!(
            "    • 초기 경계 r0 = {:5.1} mm ➔ 수렴 평형 r* = {:7.3} mm (목표 {:5.1} mm, Γ={:.2}, 오차 {:.4}%)",
            res.initial_r_mm, res.converged_r_mm, res.target_r_mm, res.gamma_tr, res.error_percent
        );
    }
    println!();

    // [검증 2] 균형 3진 H-브리지 전력 제어기 에너지 회생률 검증
    println!("[2] 균형 3진 H-브리지 전력 제어기 소비 전력 및 에너지 회생률 검증 (4,608소자)");
    for &eta in &[0.35, 0.45, 0.56] {
        let p = simulate_ternary_hbridge_power(eta);
        println!(
            "    • 활성 비율 η_act = {:4.0}% ➔ 기존 {:7.2} kW vs 3진 {:6.2} kW (회생 {:5.2} kW) | 절감률: {:5.2}%",
            p.eta_act * 100.0,
            p.p_conv_kw,
            p.p_ternary_kw,
            p.p_recovered_kw,
            p.power_save_percent
        );
    }
    println!();

    // [검증 3] '돌림노래(Staggered Canon)' 위상 잠금 ΔΦ(t) 및 지연 보상 검증
    println!("[3] 관측 지연(τ_lag) 환경에서의 돌림노래 위상 선행 제어 잠금(Lock-in) 검증");
    for &lag_us in &[15.0, 45.0, 85.0] {
        let sc = simulate_staggered_canon_lockin(lag_us, 5.0);
        println!(
            "    • 지연 τ_lag = {:4.1} μs (시프트 Δs = {:2}슬롯) ➔ 돌림노래 최종 오차: {:5.2}° [잠금: {}] | 미보상 대조군 오차: {:6.2}°",
            sc.tau_lag_us,
            sc.shift_slots,
            sc.final_phase_error_deg,
            sc.locked_in,
            sc.async_final_error_deg
        );
    }
    println!();

    // [검증 4] Zero-MUL 비트 시프트 9/4 이중 방어선 하드웨어 안전 인터록 검증
    println!("[4] Zero-MUL 정수 비트 시프트 기반 2.25(9/4) 이중 방어선 안전 인터록 검증");
    let floor_um = (R_FLOOR_MM * 1000.0) as u64; // 100,000 um
    for &test_r_mm in &[225.0, 120.0, 100.0, 95.0, 50.0] {
        let r_um = (test_r_mm * 1000.0) as u64;
        let (state, r_sq, r_lim_sq) = hw_check_9_4_interlock(r_um, floor_um);
        let status_str = match state {
            InterlockState::Normal => "SAFE (NORMAL)",
            InterlockState::ActiveRestore => "WARN (9/4 RESTORE)",
            InterlockState::EmergencyCut => "BLOCKED (0W CUT)",
        };
        println!(
            "    • 내벽 거리 r = {:5.1} mm ➔ 판정: {:18} (r² = {:12}, 9/4 경계 r_lim² = {:12})",
            test_r_mm, status_str, r_sq, r_lim_sq
        );
    }

    // [검증 5] 72방위각 2D 폴로이달 파동 격자(Wave Lattice) 및 ELM 캔슬링 CSV 출력
    println!("\n[5] 72방위각 2D 폴로이달 파동 격자(200x200) 및 ELM 노이즈 캔슬링 검증");
    match simulate_and_export_2d_wave_lattice(200, "taegeuk_2d_wave_lattice.csv") {
        Ok(wl) => {
            println!(
                "    • 중심 코어(+1 핀치) 진폭: {:+.4} | 9/4 수송 장벽(r=675mm) 진폭: {:+.4}",
                wl.core_amplitude, wl.barrier_9_4_amplitude
            );
            println!(
                "    • 국소 ELM 난류 진폭: {:.4} ➔ 극성 반전(ρ=-1) 상쇄 후 잔류 에너지: {:.4}",
                wl.elm_raw_amplitude, wl.elm_cancelled_residual
            );
            println!("    • 2D 시각화 데이터 저장 완료: {}", wl.csv_path);
        }
        Err(e) => eprintln!("    • CSV 출력 오류: {}", e),
    }

    // [검증 6] 4위상 나선 코일(W,X,Y,Z) 3D 자기장 및 Gamma_TR 플라즈마 회오리 궤적 검증
    println!("\n[6] 4위상 나선 코일(W,X,Y,Z) 3D 자기장 및 플라즈마 회오리 궤적 검증");
    match simulate_3d_helical_vortex("taegeuk_3d_helical_vortex.csv") {
        Ok(hv) => {
            println!(
                "    • 3D 나선 회오리 수렴 껍질 위치: 내벽 기준 {:.3} mm (목표 225.0 mm, 오차 {:.4}%)",
                hv.final_shell_dist_from_wall_mm, hv.shell_error_percent
            );
            println!(
                "    • 800 μs 동안 완료된 나선 회오리 회전수: {:.2}회 | 중심 코어 자기장 교란비: {:.2e}",
                hv.helical_rotations_completed, hv.core_magnetic_ripple_ratio
            );
            println!(
                "    • [대조군] Gamma_TR 비평형(Γ=20) 시 내벽 보호층(100mm) 침범 충돌 발생: {}",
                hv.uncoupled_wall_crash
            );
            println!(
                "    • 3D 나선 궤적 시각화 데이터 저장 완료: {}",
                hv.csv_path
            );
        }
        Err(e) => eprintln!("    • 3D 나선 시뮬레이션 오류: {}", e),
    }

    // [검증 7] 초기 저출력 레이더 스캔(87.5% Trit=0 개방) 및 단열 램프업(Soft Ramp-up) 시동 검증
    println!("\n[7] 초기 저출력 레이더 스캔 및 단열 램프업(Adiabatic Soft Ramp-up) 시동 검증");
    let ramp = simulate_adiabatic_soft_rampup();
    println!(
        "    • [단열 램프업 시동 검증] 초기활성={:.1}% -> 최종={:.1}%, 레이더추정={:.1}Hz (실제={:.1}Hz), 단열오차={:.2}° (충격램프오차={:.2}°)",
        ramp.initial_active_ratio * 100.0,
        ramp.final_active_ratio * 100.0,
        ramp.estimated_freq_hz,
        ramp.true_freq_hz,
        ramp.adiabatic_max_phase_err_deg,
        ramp.shock_hard_ramp_max_err_deg
    );
}
