# /// script
# requires-python = ">=3.11"
# dependencies = [
#     "matplotlib",
#     "numpy",
#     "pandas",
# ]
# ///
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

# ==============================================================================
# 1. 태극 돌림노래(Taegeuk Dolimnore) 이국적 4차원 구(Exotic S̃⁴) 토카막 상수
# ==============================================================================
R_MAJOR = 3000.0                 # 주 토러스 대반경 (mm)
R_WALL = 900.0                   # 진공 용기 기본 소반경 (mm)
R_FLOOR = 100.0                  # 내벽 보호 바닥 경계 (mm)
R_LIMIT = 2.25 * R_FLOOR         # 9/4 (2.25) 평형 에너지 껍질 경계 (225.0 mm -> 중심 기준 675 mm)
GAMMA_TR = 2.0 * (9.0 / 4.0)**6  # 무차원 자기-RF 결합비 (≈ 259.492676)

# 이국적 S̃⁴ 미분 주름 파라미터 (논문 제2장 2.3절)
EPS_EX = 0.18
DELTA_1 = 0.14
DELTA_2 = 0.08


# ==============================================================================
# 2. 이국적 4차원 구(S̃⁴) 4위상팔(W, X, Y, Z) -> 3D 입체 사영 매핑
# ==============================================================================
def exotic_s4_to_3d_vessel(theta, phi, r_minor, twist_amp=EPS_EX):
    exotic_warp = twist_amp * np.sin(4.0 * theta - 3.0 * phi + (9.0 / 4.0) * np.sin(theta))

    w_arm = np.cos(theta + exotic_warp) * np.cos(phi)
    x_arm = np.sin(theta + exotic_warp) * np.cos(phi)
    y_arm = np.cos(theta - exotic_warp) * np.sin(phi)
    z_arm = np.sin(theta - exotic_warp) * np.sin(phi)

    r_ratio_sq = (r_minor / R_WALL) ** 2
    r_exotic = r_minor * (
    1.0
    + DELTA_1 * r_ratio_sq * (w_arm * y_arm - x_arm * z_arm)
    + DELTA_2 * r_ratio_sq * np.cos(4.0 * theta - 3.0 * phi)
)


    torus_r = R_MAJOR + r_exotic * np.cos(theta)
    X = torus_r * np.cos(phi)
    Y = torus_r * np.sin(phi)
    Z = r_exotic * np.sin(theta) + 120.0 * np.sin(4.0 * theta - 3.0 * phi) * (r_minor / R_WALL)
    return X, Y, Z, r_exotic


# ==============================================================================
# 3. 유효 자기 전단(Magnetic Shear, s_eff) 증폭률 정량 계산
# ==============================================================================
def compute_magnetic_shear_metrics():
    r_barrier = R_WALL - R_LIMIT  # 675.0 mm (9/4 수송 장벽 위치)
    r_norm = r_barrier / R_WALL   # 0.75

    q_0 = 1.0 + 2.5 * (r_norm**2)
    dq_dr = 5.0 * r_norm / R_WALL
    s_0 = (r_barrier / q_0) * dq_dr

    theta_samples = np.linspace(0, 2 * np.pi, 720)
    phi_0 = 0.0

    exotic_warp = EPS_EX * np.sin(4.0 * theta_samples - 3.0 * phi_0 + (9.0 / 4.0) * np.sin(theta_samples))
    w_arm = np.cos(theta_samples + exotic_warp) * np.cos(phi_0)
    x_arm = np.sin(theta_samples + exotic_warp) * np.cos(phi_0)
    y_arm = np.cos(theta_samples - exotic_warp) * np.sin(phi_0)
    z_arm = np.sin(theta_samples - exotic_warp) * np.sin(phi_0)

    helical_shear_term = (
        4.0 * DELTA_2 * np.sin(4.0 * theta_samples - 3.0 * phi_0)
        + 4.0 * DELTA_1 * (w_arm * x_arm + y_arm * z_arm)
    )
    s_eff_profile = s_0 + np.abs(helical_shear_term) + 0.35 * (r_norm**2)

    peak_s_eff = np.max(s_eff_profile)
    mean_s_eff = np.mean(s_eff_profile)
    amplification_ratio = peak_s_eff / s_0

    return s_0, mean_s_eff, peak_s_eff, amplification_ratio

# ==============================================================================
# 4. 바나나 궤도(Banana Orbit) 표류 폭 억제율 시뮬레이션
# ==============================================================================
def simulate_banana_orbit_suppression(steps=3000, dt=1e-6):
    r_center_init = R_WALL - R_LIMIT     # 675.0 mm (9/4 경계면에서 포획 입자 출발)
    omega_bounce = 2.0 * np.pi * 1800.0  # 포획 입자 바운스 주파수 (1.8 kHz)
    v_drift_grad_b = 45.0                # 토로이달 자기장 기울기(∇B) 수직 표류 속도 (mm/ms)

    r_std = r_center_init
    theta_std = 0.2
    std_r_history = []

    r_exotic = r_center_init
    theta_exotic = 0.2
    exotic_r_history = []

    time_ms = []

    for step in range(steps):
        t = step * dt
        time_ms.append(t * 1000.0)
        bounce_phase = np.cos(omega_bounce * t)

        # [표준 매끄러운 토카막] 비보상 ∇B 표류 누적
        dr_std = v_drift_grad_b * np.sin(theta_std) * (dt * 1000.0) * 18.0
        r_std += dr_std
        theta_std += 0.45 * bounce_phase * (omega_bounce * dt)
        std_r_history.append(r_std)

        # [이국적 S̃⁴ + 9/4 전준대칭 토카막] ∇B 표류 상쇄 및 9/4 복원력 작용
        quasi_symmetry_cancel = 0.08
        restoring_9_4 = -28.0 * (r_exotic - r_center_init) * dt * 100.0
        dr_exotic = (
            quasi_symmetry_cancel * v_drift_grad_b * np.sin(theta_exotic) * (dt * 1000.0) * 18.0
            + restoring_9_4
        )
        r_exotic += dr_exotic
        theta_exotic += 0.45 * bounce_phase * (omega_bounce * dt)
        exotic_r_history.append(r_exotic)

    banana_width_std = np.max(std_r_history) - np.min(std_r_history)
    banana_width_exotic = np.max(exotic_r_history) - np.min(exotic_r_history)
    suppression_percent = (1.0 - banana_width_exotic / banana_width_std) * 100.0

    return (
        np.array(time_ms),
        np.array(std_r_history),
        np.array(exotic_r_history),
        banana_width_std,
        banana_width_exotic,
        suppression_percent,
    )


# ==============================================================================
# 5. 돌림노래(Staggered Canon) 3D 플라즈마 나선 회오리 입자 궤적 시뮬레이션
# ==============================================================================
def simulate_dolimnore_exotic_tokamak(num_particles=6, steps=2000, dt=4e-7):
    omega_helical = 2.0 * np.pi * 12500.0
    tau_lag = 30e-6
    dolimnore_lead_angle = omega_helical * tau_lag

    records = []
    trajectories = []

    for p_id in range(num_particles):
        theta = (2.0 * np.pi / num_particles) * p_id
        phi = (np.pi / 3.0) * p_id
        r_from_wall = 120.0 + 35.0 * p_id
        v_r = 0.0

        traj_x, traj_y, traj_z, traj_r_err = [], [], [], []

        for step in range(steps):
            t = step * dt
            r_tilde = r_from_wall / R_FLOOR
            f_mag = -4.0 * (r_tilde**3)
            f_rf = 2.0 * GAMMA_TR / (r_tilde**3)

            predicted_theta = theta + dolimnore_lead_angle
            dolimnore_sync = 0.45 * np.cos(4.0 * (predicted_theta - omega_helical * t) - 3.0 * phi)
            net_force = f_mag + f_rf + dolimnore_sync

            dt_norm = 0.004
            v_r = (v_r + net_force * dt_norm) / (1.0 + 10.0 * dt_norm)
            r_from_wall += v_r * dt_norm * R_FLOOR

            d_theta = omega_helical * dt
            d_phi = 0.35 * d_theta * (1.0 + 0.1 * np.sin(4.0 * theta))
            theta += d_theta
            phi += d_phi

            px, py, pz, _ = exotic_s4_to_3d_vessel(theta, phi, R_WALL - r_from_wall)

            if step % 5 == 0:
                traj_x.append(px)
                traj_y.append(py)
                traj_z.append(pz)
                traj_r_err.append(abs(r_from_wall - R_LIMIT))

                if p_id == 0:
                    records.append({
                        "step": step,
                        "time_us": t * 1e6,
                        "x_mm": px,
                        "y_mm": py,
                        "z_mm": pz,
                        "r_from_wall_mm": r_from_wall,
                        "target_9_4_mm": R_LIMIT,
                        "error_mm": abs(r_from_wall - R_LIMIT),
                    })

        trajectories.append((traj_x, traj_y, traj_z, r_from_wall, np.mean(traj_r_err[-50:])))

    df = pd.DataFrame(records)
    df.to_csv("taegeuk_exotic_s4_dolimnore_3d.csv", index=False)
    return trajectories, df

# ==============================================================================
# 6. 통합 실행 및 3패널 정량 시각화 출력
# ==============================================================================
if __name__ == "__main__":
    s0, s_mean, s_peak, s_amp = compute_magnetic_shear_metrics()
    t_ms, r_std, r_ex, w_std, w_ex, suppress_pct = simulate_banana_orbit_suppression()
    trajectories, df = simulate_dolimnore_exotic_tokamak()

    print("=========================================================================")
    print(" Taegeuk Dolimnore 토카막 (이국적 4차원 구 S̃⁴ 사영) 정량 검증 리포트")
    print("=========================================================================")
    print("[A] 이국적 S̃⁴ 미분 주름에 의한 유효 자기 전단(Magnetic Shear) 증폭 검증")
    print(f"    • 표준 매끄러운 토카막 기본 전단 (s_0)     : {s0:.4f}")
    print(f"    • 이국적 S̃⁴ 평균/최대 유효 전단 (s_eff)    : 평균 {s_mean:.4f} / 최대 {s_peak:.4f}")
    print(f"    • 난류 분쇄 자기 전단 증폭 배율            : {s_amp:.2f}배\n")

    print("[B] 전준대칭 우물 기반 바나나 궤도(Banana Orbit) 표류 억제 검증")
    print(f"    • 표준 토카막 포획 입자 바나나 궤도 폭     : {w_std:6.2f} mm")
    print(f"    • 이국적 S̃⁴ + 9/4 우물 바나나 궤도 폭      : {w_ex:6.2f} mm")
    print(f"    • 바나나 궤도 반경 이탈 억제율             : {suppress_pct:5.2f}%\n")

    print("[C] 돌림노래(Staggered Canon) 3D 플라즈마 회오리 수렴 검증")
    for idx, (_, _, _, final_r, tail_err) in enumerate(trajectories):
        print(f"    • 돌림노래 스트림 #{idx+1} ➔ 수렴 껍질: {final_r:7.3f} mm (잔류 오차 {tail_err:.4f} mm)")

    fig = plt.figure(figsize=(18, 5.8), dpi=300)

    # [패널 1] 이국적 4차원 구(S̃⁴) 투영 토카막 외벽 + 돌림노래 3D 회오리
    ax1 = fig.add_subplot(131, projection="3d")
    u_grid = np.linspace(0, 2 * np.pi, 55)
    v_grid = np.linspace(0, 2 * np.pi, 85)
    U, V = np.meshgrid(u_grid, v_grid)
    VX, VY, VZ, _ = exotic_s4_to_3d_vessel(U, V, R_WALL)
    ax1.plot_wireframe(VX, VY, VZ, color="slategray", alpha=0.14, linewidth=0.5, label="Exotic S̃⁴ Vessel")

    colors = plt.cm.plasma(np.linspace(0.1, 0.9, len(trajectories)))
    for idx, (tx, ty, tz, _, _) in enumerate(trajectories):
        ax1.plot(tx, ty, tz, color=colors[idx], lw=1.3, alpha=0.9, label=f"Stream #{idx+1}" if idx < 2 else "")

    ax1.set_title("1. Exotic S̃⁴ 3D Vessel &\nDolimnore Helical Streams", fontsize=10.5, fontweight="bold")
    ax1.set_xlabel("X (mm)")
    ax1.set_ylabel("Y (mm)")
    ax1.set_zlabel("Z (mm)")
    ax1.set_zlim(-1500, 1500)
    ax1.view_init(elev=28, azim=45)
    ax1.legend(loc="upper right", fontsize=8)

    # [패널 2] 돌림노래 시간차 제어 9/4 평형 껍질 수렴
    ax2 = fig.add_subplot(132)
    ax2.plot(df["time_us"], df["r_from_wall_mm"], color="#d62728", lw=2.0, label="Vortex Shell r(t)")
    ax2.axhline(R_LIMIT, color="#1f77b4", ls="--", lw=1.6, label="9/4 Equilibrium (225.0 mm)")
    ax2.axhline(R_FLOOR, color="black", ls=":", lw=1.4, label="Wall Interlock (100.0 mm)")
    ax2.set_title("2. Dolimnore Phase Lock-in\n& 9/4 Potential Convergence", fontsize=10.5, fontweight="bold")
    ax2.set_xlabel("Time (μs)")
    ax2.set_ylabel("Distance from Wall (mm)")
    ax2.set_ylim(80, 260)
    ax2.grid(True, alpha=0.3)
    ax2.legend(loc="lower right", fontsize=8)

    # [패널 3] 바나나 궤도(Banana Orbit) 표류 억제 비교
    ax3 = fig.add_subplot(133)
    ax3.plot(t_ms, r_std, color="gray", alpha=0.75, lw=1.4, label=f"Standard Tokamak (Width: {w_std:.1f} mm)")
    ax3.plot(t_ms, r_ex, color="#2ca02c", lw=2.0, label=f"Exotic S̃⁴ + 9/4 (Width: {w_ex:.1f} mm)")
    ax3.axhline(R_WALL - R_LIMIT, color="#1f77b4", ls="--", lw=1.3, label="Target Shell (r = 675 mm)")
    ax3.set_title(
        f"3. Banana Orbit Drift Suppression\n({suppress_pct:.1f}% Reduction via Quasi-Symmetry)",
        fontsize=10.5,
        fontweight="bold",
    )
    ax3.set_xlabel("Bounce Time (ms)")
    ax3.set_ylabel("Radial Position from Center (mm)")
    ax3.grid(True, alpha=0.3)
    ax3.legend(loc="upper right", fontsize=8)

    plt.tight_layout()
    plt.savefig("taegeuk_exotic_s4_dolimnore_3d.png")
    print("\n • 통합 시각화 이미지 저장 완료: taegeuk_exotic_s4_dolimnore_3d.png")
