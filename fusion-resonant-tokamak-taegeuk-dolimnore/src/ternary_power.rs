// [HW] 균형 3진 H-브리지 전력 제어기 모델

use crate::constants::TOTAL_AESA_ELEMS;

pub struct TernaryPowerMetrics {
    pub eta_act: f64,
    pub p_conv_kw: f64,
    pub p_ternary_kw: f64,
    pub p_recovered_kw: f64,
    pub power_save_percent: f64,
}

pub fn simulate_ternary_hbridge_power(eta_act: f64) -> TernaryPowerMetrics {
    let p_rf_per_elem = 250.0; // 활성 RF 출력 (W)
    let p_bias_per_elem = 35.0; // 기존 아날로그 PA 상시 바이어스 대기 전력 (W)
    let p_sw_per_elem = 4.5; // GaN/SiC 3진 H-브리지 스위칭 손실 (W)

    // 공진 회로 무효 에너지 회생 파라미터 (Trit = 0 High-Z 개방 시 커패시터 뱅크 환류)
    let eta_conv = 0.94; // 환류 다이오드 변환 효율 94%
    let f_s = 1.0e6; // 3진 전력 게이팅 스위칭 주파수 (1 MHz)
    let e_reactive = 42.0e-6; // 소자당 공진 무효 전자기 에너지 (42 uJ -> f_s * E = 42 W)

    let n = TOTAL_AESA_ELEMS as f64;
    let eta_0 = 1.0 - eta_act;

    // 기존 아날로그 감쇠 방식 총 소비 전력 (W)
    let p_conv = n * (p_rf_per_elem + p_bias_per_elem);

    // 3진 H-브리지 회생 전력 (W)
    let p_rec = n * eta_0 * eta_conv * f_s * e_reactive;

    // 3진 H-브리지 순수 소비 전력 (W)
    let p_ternary = (n * eta_act * (p_rf_per_elem + p_sw_per_elem) - p_rec).max(0.0);

    let save_ratio = 1.0 - (p_ternary / p_conv);

    TernaryPowerMetrics {
        eta_act,
        p_conv_kw: p_conv / 1000.0,
        p_ternary_kw: p_ternary / 1000.0,
        p_recovered_kw: p_rec / 1000.0,
        power_save_percent: save_ratio * 100.0,
    }
}
