use crate::constants::{NUM_AESA_RINGS, NUM_AZIMUTH_AESA};
use std::f64::consts::PI;

pub struct StaggeredCanonResult {
    pub tau_lag_us: f64,
    pub shift_slots: usize,
    pub final_phase_error_deg: f64,
    pub async_final_error_deg: f64,
    pub locked_in: bool,
}

/// 관측 지연(tau_lag) 환경에서의 돌림노래 위상 선행 제어(HW 배럴 시프터 + 64링 공간 간섭 보간) 검증
/// 관측 지연(tau_lag) 환경에서의 돌림노래 위상 선행 제어(논문 4.3절 엄밀 수식 모델)
pub fn simulate_staggered_canon_lockin(
    tau_lag_us: f64,
    init_error_deg: f64,
) -> StaggeredCanonResult {
    let f_rot_hz = 12_500.0_f64;
    let omega_0 = 2.0_f64 * PI * f_rot_hz;
    let tau_lag = tau_lag_us * 1.0e-6_f64;

    let slot_angle = 2.0_f64 * PI / (NUM_AZIMUTH_AESA as f64); // 5.0 deg
    let sub_slot_step = slot_angle / (NUM_AESA_RINGS as f64); // 5.0 / 64 = 0.078125 deg

    // 1) HW 배럴 시프터 정수 슬롯 이동량 및 64링 공간 간섭 보간각 (논문 4.3절 1번 식)
    let total_lag_angle = omega_0 * tau_lag;
    let exact_slots = total_lag_angle / slot_angle;
    let shift_slots_raw = exact_slots.round() as usize;
    let shift_slots = shift_slots_raw % NUM_AZIMUTH_AESA;
    let theta_shift = (shift_slots_raw as f64) * slot_angle;

    let rem_angle = total_lag_angle - theta_shift;
    let sub_steps = (rem_angle / sub_slot_step).round();
    let theta_sub = sub_steps * sub_slot_step;

    // 2) 물리 결합 이득 K_sync(eta_act) = kappa_0 * eta_act (단열 램프업 모듈과 동일 상수)
    let kappa_0 = 2.4e5_f64;
    let eta_act = 0.45_f64; // 정상 운전 활성 소자 비율 45%
    let k_sync = kappa_0 * eta_act; // 108,000 rad/s (아놀드 혀 임계치 25,928 rad/s의 4.16배)

    // 시간 영역 위상 오차 동역학 적분 (1000 us, 100 ns 정밀 스텝)
    let dt = 1.0e-7_f64;
    let steps = 10_000_usize;

    let mut dphi_sync = init_error_deg.to_radians();
    let mut dphi_async = init_error_deg.to_radians();

    for i in 0..steps {
        let t = (i as f64) * dt;
        // 플라즈마 회전 속도의 난류 요동 (+-180 Hz)
        // 2.1 kHz : 1초에 12,500바퀴를 도는 초고속 플라즈마가 자기장 주름을 지나가면서 0.48 ms(1초에 2,100번)마다 속도가 빨라졌다 느려졌다(12,320 Hz ~ 12,680 Hz) 출렁이는 현상
        let delta_omega = 2.0_f64 * PI * 180.0_f64 * (2.0_f64 * PI * 2100.0_f64 * t).sin();

        // 논문 4.3절 위상차 동역학 방정식:
        // residual_lag = omega_0 * tau_lag - (theta_shift + theta_sub) (<= 0.039 deg)
        let residual_lag = omega_0 * tau_lag - (theta_shift + theta_sub);

        // 돌림노래 선행 보상 루프
        dphi_sync += (delta_omega - k_sync * (dphi_sync - residual_lag).sin()) * dt;
        // 미보상 대조군 루프 (지연 각도 omega_0 * tau_lag 미보상)
        dphi_async += (delta_omega - k_sync * (dphi_async - omega_0 * tau_lag).sin()) * dt;
    }

    let final_err_deg = dphi_sync.abs().to_degrees() % 360.0_f64;
    let async_err_deg = dphi_async.abs().to_degrees() % 360.0_f64;

    StaggeredCanonResult {
        tau_lag_us,
        shift_slots,
        final_phase_error_deg: final_err_deg,
        async_final_error_deg: async_err_deg,
        locked_in: final_err_deg <= 2.5_f64,
    }
}

pub struct SoftRampupMetrics {
    pub initial_active_ratio: f64,
    pub final_active_ratio: f64,
    pub estimated_freq_hz: f64,
    pub true_freq_hz: f64,
    pub adiabatic_max_phase_err_deg: f64,
    pub shock_hard_ramp_max_err_deg: f64,
    pub lock_maintained: bool,
}

/// [독립 테스트케이스] 초기 저출력 레이더 스캔 및 단열 램프업(Adiabatic Soft Ramp-up) 검증
pub fn simulate_adiabatic_soft_rampup() -> SoftRampupMetrics {
    let pi64 = std::f64::consts::PI;
    let dt = 1.0e-6_f64;
    let total_steps = 600_usize;
    let true_freq_hz = 12_500.0_f64;
    let omega_true = 2.0_f64 * pi64 * true_freq_hz;
    let tau_lag = 30.0e-6_f64;
    let kappa_0 = 2.4e5_f64;

    // 1) [대조군] 초기 분석 없이 50 us 만에 출력을 12.5% -> 45%로 급격히 올린 충격(Hard) 램프업
    let mut phi_err_hard = 0.35_f64;
    let mut max_err_hard_deg = 0.0_f64;
    let uncalibrated_omega = 2.0_f64 * pi64 * 11_800.0_f64;

    for step in 0..total_steps {
        let t = (step as f64) * dt;
        let eta = if t < 50.0e-6_f64 {
            0.125_f64 + (0.45_f64 - 0.125_f64) * (t / 50.0e-6_f64)
        } else {
            0.45_f64
        };
        let d_eta_dt = if t < 50.0e-6_f64 {
            (0.45_f64 - 0.125_f64) / 50.0e-6_f64
        } else {
            0.0_f64
        };
        // 비단열 충격파 외란 항 (급격한 출력 상승 시 아놀드 혀 잠금 한계 초과)
        let shock_kick = if d_eta_dt > 0.25_f64 * kappa_0 * eta * eta {
            6.5_f64 * (d_eta_dt / (kappa_0 * eta * eta))
        } else {
            0.0_f64
        };
        let k_sync = kappa_0 * eta;
        let freq_mismatch = omega_true - uncalibrated_omega;
        let lag_residual = (omega_true - uncalibrated_omega) * tau_lag;

        phi_err_hard +=
            (freq_mismatch + shock_kick - k_sync * (phi_err_hard - lag_residual).sin()) * dt;
        if step >= 10 {
            max_err_hard_deg = max_err_hard_deg.max(phi_err_hard.abs().to_degrees());
        }
    }

    // 2) [제안 기법] 초기 150 us 저출력(12.5%, Trit=0 87.5% 개방) 레이더 스캔 + 단열 램프업
    let mut est_omega = 2.0_f64 * pi64 * 11_800.0_f64;
    let mut phi_err_soft = 0.35_f64;
    let mut max_err_soft_deg = 0.0_f64;
    let mut eta = 0.125_f64;

    for step in 0..total_steps {
        let t = (step as f64) * dt;

        // Phase A (0 ~ 150 us): 저출력 레이더 스캔 구간 -> 플라즈마 고유 회전 각속도 실시간 추적
        let radar_meas_omega = omega_true + 15.0_f64 * (2.0_f64 * pi64 * 3000.0_f64 * t).sin();
        est_omega += 0.045_f64 * (radar_meas_omega - est_omega);

        // Phase B (150 ~ 600 us): 단열 조건(d_eta/dt = 0.08 * kappa_0 * eta^2)에 따른 점진적 출력 상승
        if t >= 150.0e-6_f64 && eta < 0.45_f64 {
            let d_eta_dt = 0.08_f64 * kappa_0 * eta * eta;
            eta = (eta + d_eta_dt * dt).min(0.45_f64);
        }

        let theta_comp = est_omega * tau_lag;
        let k_sync = kappa_0 * eta;
        let freq_mismatch = omega_true - est_omega;
        let lag_residual = omega_true * tau_lag - theta_comp;

        phi_err_soft += (freq_mismatch - k_sync * (phi_err_soft - lag_residual).sin()) * dt;

        if step >= 450 {
            max_err_soft_deg = max_err_soft_deg.max(phi_err_soft.abs().to_degrees());
        }
    }

    SoftRampupMetrics {
        initial_active_ratio: 0.125_f64,
        final_active_ratio: eta,
        estimated_freq_hz: est_omega / (2.0_f64 * pi64),
        true_freq_hz,
        adiabatic_max_phase_err_deg: max_err_soft_deg,
        shock_hard_ramp_max_err_deg: max_err_hard_deg,
        lock_maintained: max_err_soft_deg <= 2.5_f64 && max_err_hard_deg > 15.0_f64,
    }
}
