use crate::constants::{GAMMA_TR_EXACT, R_FLOOR_MM, R_LIMIT_MM};

pub struct PotentialWellResult {
    pub initial_r_mm: f64,
    pub converged_r_mm: f64,
    pub target_r_mm: f64,
    pub error_percent: f64,
    pub gamma_tr: f64,
}

pub fn simulate_potential_well_convergence(
    initial_r_mm: f64,
    steps: usize,
    dt: f64,
) -> PotentialWellResult {
    let alpha_mag = 1.0;
    let beta_rf = alpha_mag * GAMMA_TR_EXACT;

    // 무차원 반경 r_tilde = r / r_floor 로 정규화하여 수치 적분 안정화
    let mut r_tilde = initial_r_mm / R_FLOOR_MM;
    let mut v_tilde = 0.0;
    let damping = 8.0;

    for _ in 0..steps {
        // 무차원 힘 F_tilde = -4 * alpha * r_tilde^3 + 2 * beta / r_tilde^3
        let force_mag = -4.0 * alpha_mag * r_tilde.powi(3);
        let force_rf = 2.0 * beta_rf / r_tilde.powi(3);
        let net_force = force_mag + force_rf;

        v_tilde = (v_tilde + net_force * dt) / (1.0 + damping * dt);
        r_tilde += v_tilde * dt;
    }

    let converged_r_mm = r_tilde * R_FLOOR_MM;
    let error_percent = ((converged_r_mm - R_LIMIT_MM).abs() / R_LIMIT_MM) * 100.0;

    PotentialWellResult {
        initial_r_mm,
        converged_r_mm,
        target_r_mm: R_LIMIT_MM,
        error_percent,
        gamma_tr: GAMMA_TR_EXACT,
    }
}
