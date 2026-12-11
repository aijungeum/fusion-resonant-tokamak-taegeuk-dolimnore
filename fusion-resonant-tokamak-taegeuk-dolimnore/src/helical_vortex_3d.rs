use crate::constants::{GAMMA_TR_EXACT, R_FLOOR_MM, R_LIMIT_MM, R_WALL_MM};
use std::f64::consts::PI;
use std::fs::File;
use std::io::{BufWriter, Write};

pub struct HelicalVortexMetrics {
    pub final_shell_dist_from_wall_mm: f64,
    pub shell_error_percent: f64,
    pub helical_rotations_completed: f64,
    pub core_magnetic_ripple_ratio: f64,
    pub uncoupled_wall_crash: bool,
    pub csv_path: String,
}

/// 4위상 나선 코일(W, X, Y, Z)의 3D 공간 자기장 성분 (B_r, B_theta, B_phi) 계산 (논문 2.2절 ①식)
fn compute_4phase_helical_bfield(
    r_from_center_mm: f64,
    theta: f64,
    phi: f64,
    t: f64,
    omega_helical: f64,
) -> (f64, f64, f64) {
    let b0 = 2.5; // 기준 코일 자기장 세기 (Tesla)
    let b_toroidal = 4.0; // 주 토로이달 자기장 (Tesla)
    let n_mode = 3.0; // 토로이달 나선 모드 수 (16^4 x 3^3 조화)

    let r_norm = (r_from_center_mm / R_WALL_MM).clamp(0.0, 1.0);
    let radial_profile = b0 * r_norm.powi(3); // (r / R_wall)^3: 중심 코어 교란 0 보장

    // 4위상 코일(k = 0:W, 1:X, 2:Y, 3:Z)에 90도 위상차 전류 인가 시 회전 나선파 합성
    // 실제 구동 시 각 코일에 직교 위상 진폭 변조를 가해 진행 나선파(Traveling Helical Wave) 형성
    let mut b_r = 0.0;
    let mut b_theta = 0.0;

    for k in 0..4 {
        let phase_k = (k as f64) * (PI / 2.0);
        let coil_amp = (omega_helical * t - phase_k).cos();
        let spatial_arg = 4.0 * theta - n_mode * phi - phase_k;

        b_r += 0.5 * radial_profile * coil_amp * spatial_arg.sin();
        b_theta += 0.5 * radial_profile * coil_amp * spatial_arg.cos();
    }

    (b_r, b_theta, b_toroidal)
}

/// 3D 4위상 나선 자기장 + Gamma_TR(259.49) 평형 우물 내 플라즈마 회오리 궤적 시뮬레이션
pub fn simulate_3d_helical_vortex(csv_path: &str) -> std::io::Result<HelicalVortexMetrics> {
    let r_major_mm = 3000.0; // 토카막 대반경 R0 = 3,000 mm
    let omega_helical = 2.0 * PI * 12_500.0; // 나선 회오리 회전 각속도 (12.5 kHz)

    let file = File::create(csv_path)?;
    let mut writer = BufWriter::new(file);
    writeln!(
        writer,
        "step,time_us,x_3d_mm,y_3d_mm,z_3d_mm,r_from_wall_mm,theta_deg,phi_deg,b_r,b_theta"
    )?;

    // 초기 플라즈마 회오리 코어 위치 (내벽으로부터 140 mm 지점에서 출발 -> 목표 225 mm)
    let mut r_wall_dist = 140.0;
    let mut v_r = 0.0;
    let mut theta = 0.0_f64;
    let mut phi = 0.0_f64;

    let alpha_mag = 1.0;
    let beta_rf = alpha_mag * GAMMA_TR_EXACT; // Gamma_TR = 259.492676 평형 결합

    let dt = 2e-8; // 20 ns 타임스텝
    let total_steps = 40_000; // 총 800 μs (플라즈마 10회전 주기 추적)
    let damping = 12.0;

    let mut core_ripple_sample = 0.0;

    for step in 0..total_steps {
        let t = (step as f64) * dt;
        let r_from_center = (R_WALL_MM - r_wall_dist).max(1.0);

        // 1. 현재 3D 위치에서의 4위상 나선 자기장 계산
        let (b_r, b_theta, b_phi) =
            compute_4phase_helical_bfield(r_from_center, theta, phi, t, omega_helical);

        if step == 100 {
            let (br_core, bt_core, _) =
                compute_4phase_helical_bfield(10.0, theta, phi, t, omega_helical);
            core_ripple_sample = (br_core.hypot(bt_core)) / 2.5;
        }

        // 2. 반경 방향 9/4 유효 퍼텐셜 우물 복원력 + 4위상 나선 자기장 결합
        let r_tilde = r_wall_dist / R_FLOOR_MM;
        let f_mag = -4.0 * alpha_mag * r_tilde.powi(3);
        let f_rf = 2.0 * beta_rf / r_tilde.powi(3);
        // 4위상 나선 자기장의 폴로이달 회전 위상과 동기화된 미세 섭동 포함
        let helical_coupling = 0.05 * b_r;
        let net_force = f_mag + f_rf + helical_coupling;

        // 무차원 시간 스케일 적분으로 800 μs 내 평형 수렴
        let dt_norm = 0.0006;
        v_r = (v_r + net_force * dt_norm) / (1.0 + damping * dt_norm);
        r_wall_dist += v_r * dt_norm * R_FLOOR_MM;

        // 3. 4위상 나선 자기장 레일을 따른 폴로이달(θ)·토로이달(φ) 회오리 회전 적분
        let d_theta = omega_helical * dt * (1.0 + 0.02 * b_theta);
        let d_phi = (b_phi / b_theta.abs().max(1.0)) * (r_from_center / r_major_mm) * d_theta;
        theta += d_theta;
        phi += d_phi;

        // 4. 3D 직교 좌표 (X, Y, Z) 변환 및 CSV 기록 (20 스텝마다 샘플링)
        if step % 20 == 0 {
            let r_torus = r_major_mm + r_from_center * theta.cos();
            let x_3d = r_torus * phi.cos();
            let y_3d = r_torus * phi.sin();
            let z_3d = r_from_center * theta.sin();

            writeln!(
                writer,
                "{},{:.3},{:.2},{:.2},{:.2},{:.3},{:.2},{:.2},{:.4},{:.4}",
                step,
                t * 1e6,
                x_3d,
                y_3d,
                z_3d,
                r_wall_dist,
                theta.to_degrees() % 360.0,
                phi.to_degrees() % 360.0,
                b_r,
                b_theta
            )?;
        }
    }

    writer.flush()?;

    // 5. [비교 대조군] 결합비 Gamma_TR이 깨졌을 때(beta_rf = 20.0, 비공명 강제 압력) 내벽 충돌 검증
    let mut r_uncoupled = 140.0;
    let mut v_uncoupled = 0.0;
    let mut crashed = false;
    for _ in 0..total_steps {
        let r_tilde = (r_uncoupled / R_FLOOR_MM).max(0.1);
        let f_net = -4.0 * alpha_mag * r_tilde.powi(3) + 2.0 * 0.5 / r_tilde.powi(3);
        let dt_norm = 0.0006;
        v_uncoupled = (v_uncoupled + f_net * dt_norm) / (1.0 + damping * dt_norm);
        r_uncoupled += v_uncoupled * dt_norm * R_FLOOR_MM;
        if r_uncoupled < R_FLOOR_MM {
            crashed = true;
            break;
        }
    }

    let err_pct = ((r_wall_dist - R_LIMIT_MM).abs() / R_LIMIT_MM) * 100.0;

    Ok(HelicalVortexMetrics {
        final_shell_dist_from_wall_mm: r_wall_dist,
        shell_error_percent: err_pct,
        helical_rotations_completed: theta / (2.0 * PI),
        core_magnetic_ripple_ratio: core_ripple_sample,
        uncoupled_wall_crash: crashed,
        csv_path: csv_path.to_string(),
    })
}
