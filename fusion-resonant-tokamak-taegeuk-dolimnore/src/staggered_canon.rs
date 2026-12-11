// 돌림노래 위상 선행 제어 엔진 (HW 배럴 시프터 + AESA 공간 간섭 서브-슬롯 보간)

use crate::constants::NUM_AZIMUTH_AESA;
use std::f64::consts::PI;

pub struct StaggeredCanonResult {
    pub tau_lag_us: f64,
    pub shift_slots: isize,
    pub sub_slot_interp_deg: f64,
    pub final_phase_error_deg: f64,
    pub locked_in: bool,
    pub async_final_error_deg: f64,
}

pub fn simulate_staggered_canon_lockin(
    tau_lag_us: f64,
    total_time_ms: f64,
) -> StaggeredCanonResult {
    let omega_helical = 2.0 * PI * 12_500.0; // 플라즈마 나선 회오리 회전 주파수: 12.5 kHz
    let delta_omega = 2.0 * PI * 180.0; // 난류로 인한 회전 속도 미세 요동 (±180 Hz)
    let tau_lag = tau_lag_us * 1e-6;

    // 1. [1단계 거친 조향] HW 배럴 시프터 정수 슬롯 계산: Δs = round(72 * ω * τ / 2π)
    let total_lag_phase = omega_helical * tau_lag;
    let exact_slots = (NUM_AZIMUTH_AESA as f64) * total_lag_phase / (2.0 * PI);
    let delta_s = exact_slots.round() as isize;
    let theta_shift = 2.0 * PI * (delta_s as f64) / (NUM_AZIMUTH_AESA as f64);

    // 72방위각 트릿 배열 순환 시프트(rotate_right) 무결성 확인
    let mut aesa_trit_ring: [i8; NUM_AZIMUTH_AESA] = [0; NUM_AZIMUTH_AESA];
    aesa_trit_ring[0] = 1;
    aesa_trit_ring[36] = -1;
    let shift_mod = (delta_s.rem_euclid(NUM_AZIMUTH_AESA as isize)) as usize;
    aesa_trit_ring.rotate_right(shift_mod);
    assert_eq!(aesa_trit_ring[shift_mod], 1);

    // 2. [2단계 미세 조향] 인접 AESA 소자 간 공간 위상 간섭(Sub-slot Beam Interpolation)
    //    정수 슬롯 시프트 후 남는 반 슬롯(±2.5°) 이내 잔여 위상을 64링 AESA 공간 간섭으로 연속 보간
    let raw_sub_slot_phase = total_lag_phase - theta_shift;
    // 64링(64-PE) 공간 밀도 양자화 분해능(1/64 슬롯 ≈ 0.078°) 반영
    let ring_quant_step = (2.0 * PI / (NUM_AZIMUTH_AESA as f64)) / 64.0;
    let theta_sub_interp = (raw_sub_slot_phase / ring_quant_step).round() * ring_quant_step;

    // 3. 아놀드 혀(Arnold Tongue) 결합 이득 및 단열 램프업 적분
    let dt = 1e-7; // 100 ns 타임스텝
    let steps = ((total_time_ms * 1e-3) / dt) as usize;

    let mut delta_phi = 0.85; // 초기 관측 위상 오차 (약 48.7도)
    let mut delta_phi_async = 0.85; // 비교군: 돌림노래 미적용 비동기 지연 제어
    let mut eta_act = 0.15; // 초기 점화 시 Trit=0 85% 유지
    let target_eta = 0.50; // 목표 활성 비율 50%

    let k_max = 2.0 * PI * 4_500.0; // 최대 RF-플라즈마 위상 결합 이득

    for step in 0..steps {
        let t = (step as f64) * dt;

        // 단열 램프업 조건: d(eta)/dt << kappa_0 * eta^2
        if eta_act < target_eta {
            eta_act += 0.35 * eta_act * eta_act * (dt * 1000.0);
            if eta_act > target_eta {
                eta_act = target_eta;
            }
        }

        let k_sync = k_max * (eta_act / target_eta);
        let perturb = delta_omega * (2.0 * PI * 400.0 * t).sin();

        // [돌림노래 + AESA 공간 간섭 제어] 배럴 시프트(theta_shift) + 공간 간섭(theta_sub_interp)
        let residual_lag_phase = total_lag_phase - (theta_shift + theta_sub_interp);
        let d_phi = perturb - k_sync * (delta_phi - residual_lag_phase).sin();
        delta_phi += d_phi * dt;

        // [비동기 대조군]
        let d_phi_async = perturb - k_sync * (delta_phi_async - total_lag_phase).sin();
        delta_phi_async += d_phi_async * dt;
    }

    let norm_phi = (delta_phi + PI).rem_euclid(2.0 * PI) - PI;
    let final_deg = norm_phi.abs().to_degrees();

    let norm_async = (delta_phi_async + PI).rem_euclid(2.0 * PI) - PI;
    let async_deg = norm_async.abs().to_degrees();

    StaggeredCanonResult {
        tau_lag_us,
        shift_slots: delta_s,
        sub_slot_interp_deg: theta_sub_interp.to_degrees(),
        final_phase_error_deg: final_deg,
        locked_in: final_deg <= 2.5,
        async_final_error_deg: async_deg,
    }
}
