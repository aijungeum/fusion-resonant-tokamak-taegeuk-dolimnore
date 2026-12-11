use crate::constants::R_FLOOR_MM;
use crate::hw_interlock::{InterlockState, hw_check_9_4_interlock};
use crate::potential_well::simulate_potential_well_convergence;
use crate::staggered_canon::simulate_staggered_canon_lockin;
use crate::ternary_power::simulate_ternary_hbridge_power;

#[test]
fn test_potential_well_equilibrium() {
    let res = simulate_potential_well_convergence(150.0, 50_000, 0.001);
    assert!(
        res.error_percent < 0.01,
        "9/4 평형 수렴 오차 초과: {}",
        res.error_percent
    );
}

#[test]
fn test_ternary_hbridge_power_saving() {
    let p = simulate_ternary_hbridge_power(0.45);
    assert!(p.power_save_percent > 50.0 && p.power_save_percent < 70.0);
    assert!(p.p_recovered_kw > 0.0);
}

#[test]
fn test_staggered_canon_lockin_stability() {
    let sc = simulate_staggered_canon_lockin(45.0, 5.0);
    assert!(
        sc.locked_in,
        "위상 잠금 실패: {:.2}°",
        sc.final_phase_error_deg
    );
    assert!(
        sc.async_final_error_deg > 10.0,
        "비동기 대조군 불안정성 미재현"
    );
}

#[test]
fn test_zero_mul_9_4_interlock_exactness() {
    let floor_um = (R_FLOOR_MM * 1000.0) as u64;
    let (state_safe, _, r_lim_sq) = hw_check_9_4_interlock(225_000, floor_um);
    assert_eq!(state_safe, InterlockState::Normal);
    assert_eq!(r_lim_sq, 50_625_000_000);

    let (state_warn, _, _) = hw_check_9_4_interlock(120_000, floor_um);
    assert_eq!(state_warn, InterlockState::ActiveRestore);

    let (state_blocked, _, _) = hw_check_9_4_interlock(99_999, floor_um);
    assert_eq!(state_blocked, InterlockState::EmergencyCut);
}

#[test]
fn test_adiabatic_soft_rampup_radar_scan_lock() {
    let m = crate::staggered_canon::simulate_adiabatic_soft_rampup();
    assert!(
        (m.estimated_freq_hz - m.true_freq_hz).abs() < 5.0,
        "레이더 스캔 주파수 추정 오차 과다: est={} Hz",
        m.estimated_freq_hz
    );
    assert!(
        m.adiabatic_max_phase_err_deg <= 2.5,
        "단열 램프업 위상 잠금 이탈: {} deg",
        m.adiabatic_max_phase_err_deg
    );
    assert!(
        m.lock_maintained,
        "단열 램프업 대비 충격 램프업 안정성 차별화 검증 실패"
    );
}
