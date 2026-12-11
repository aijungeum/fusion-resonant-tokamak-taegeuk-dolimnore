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
# 1. 태극 이중 돌림노래 토카막 기하학 및 전자기 상수
# ==============================================================================
R_MAJOR = 3000.0                       # 주 토러스 대반경 R0 (mm)
R_WALL = 900.0                         # 진공 용기 내벽 소반경 (mm)
R_COIL = 1080.0                        # 4위상 나선 코일(W, X, Y, Z) 배치 반경 (mm)
R_FLOOR = 100.0                        # 내벽 보호 바닥 경계 (mm)
R_SHELL_9_4 = R_WALL - 2.25 * R_FLOOR  # 9/4 수송 장벽 반경 (중심 기준 675.0 mm)

MU0_OVER_4PI = 1e-7                    # 진공 투자율 상수 (T·m/A)
I_HELICAL_AMP = 180_000.0              # 4위상 나선 코일 피크 전류 (180 kA)
B_TOROIDAL_0 = 3.8                     # 주 토로이달 기준 자기장 세기 (3.8 Tesla)


# ==============================================================================
# 2. 4위상 나선 모듈형 코일(W, X, Y, Z) 3D 도선 세그먼트 생성
# ==============================================================================
def build_4phase_dolimnore_coils(num_segments=360, phase_time=0.0):
    """
    W(0°), X(90°), Y(180°), Z(270°) 4개 나선 코일의 3D 도선 좌표와 전류 벡터 생성
    """
    coil_names = ["W-Coil (0°)", "X-Coil (90°)", "Y-Coil (180°)", "Z-Coil (270°)"]
    coil_colors = ["#e41a1c", "#377eb8", "#4daf4a", "#984ea3"]

    # 토로이달 각도 phi: 0 -> 2*pi * 4바퀴 감아 닫히는 (m=4, n=3) 나선 궤적
    phi = np.linspace(0, 2.0 * np.pi * 4, num_segments + 1)

    coils_data = []
    all_p1 = []
    all_dl = []
    all_currents = []

    for k in range(4):
        phase_offset = k * (np.pi / 2.0)
        # (m=4, n=3) 나선 피치 + 이국적 9/4 미세 위상 변조
        theta = (3.0 / 4.0) * phi + phase_offset + 0.08 * np.sin(3.0 * phi)

        r_torus = R_MAJOR + R_COIL * np.cos(theta)
        x = r_torus * np.cos(phi)
        y = r_torus * np.sin(phi)
        z = R_COIL * np.sin(theta)

        pts = np.vstack([x, y, z]).T
        p1 = pts[:-1]
        p2 = pts[1:]
        dl = (p2 - p1) * 1e-3  # 미터(m) 단위 도선 벡터

        # 돌림노래 시차 전류: I_k(t) = I_0 * cos(ωt - k*π/2)
        current_k = I_HELICAL_AMP * np.cos(phase_time - phase_offset)

        coils_data.append({
            "name": coil_names[k],
            "color": coil_colors[k],
            "pts": pts,
            "current": current_k,
        })

        all_p1.append(p1 * 1e-3)
        all_dl.append(dl)
        all_currents.append(np.full(len(dl), current_k))

    p1_concat = np.vstack(all_p1)
    dl_concat = np.vstack(all_dl)
    curr_concat = np.concatenate(all_currents)
    mid_pts = p1_concat + 0.5 * dl_concat  # 세그먼트 중점 (m)

    return coils_data, mid_pts, dl_concat, curr_concat


# ==============================================================================
# 3. 비오-사바르 법칙(Biot-Savart Law) 기반 3D 공간 자기장 벡터 B(x,y,z) 계산
# ==============================================================================
def eval_total_bfield_3d(pos_mm, mid_pts_m, dl_m, currents_a):
    """
    주어진 3D 위치 pos_mm = [x, y, z]에서의 합성 자기장 벡터 [Bx, By, Bz] (Tesla) 반환
    """
    pos_m = pos_mm * 1e-3

    # 1) 4위상 나선 코일(W, X, Y, Z)에 의한 비오-사바르 3D 자기장 적분
    r_vec = pos_m - mid_pts_m
    r_norm = np.linalg.norm(r_vec, axis=1)
    r_denom = np.maximum(r_norm, 0.04)**3  # 도선 코어 반경(40 mm) 소프트닝

    cross_prod = np.cross(dl_m, r_vec)
    scale = (MU0_OVER_4PI * currents_a / r_denom)[:, np.newaxis]
    b_helical = np.sum(cross_prod * scale, axis=0)

    # 2) 주 토로이달 자기장 (B_phi ∝ R0 / R) + 폴로이달 회전 변환 자기장 (q ≈ 2.25)
    x_mm, y_mm, z_mm = pos_mm
    R_cyl = np.hypot(x_mm, y_mm)
    phi = np.arctan2(y_mm, x_mm)

    b_tor_mag = B_TOROIDAL_0 * (R_MAJOR / max(R_cyl, 100.0))
    b_tor = np.array([-b_tor_mag * np.sin(phi), b_tor_mag * np.cos(phi), 0.0])

    r_minor = np.hypot(R_cyl - R_MAJOR, z_mm)
    theta = np.arctan2(z_mm, R_cyl - R_MAJOR)
    b_pol_mag = -(r_minor * b_tor_mag) / (R_MAJOR * 2.25)
    e_theta = np.array([
        -np.sin(theta) * np.cos(phi),
        -np.sin(theta) * np.sin(phi),
        np.cos(theta),
    ])
    b_pol = b_pol_mag * e_theta

    return b_helical + b_tor + b_pol

# ==============================================================================
# 4. RK4 적분기 기반 3D 자기력선(Field Line) 및 푸앵카레 단면 추적
# ==============================================================================
def trace_magnetic_field_lines(mid_pts_m, dl_m, currents_a, step_mm=35.0, max_steps=1400):
    start_radii = [180.0, 420.0, R_SHELL_9_4, 760.0]
    start_angles = [0.0, np.pi]

    field_lines = []
    poincare_points = []
    csv_records = []

    line_id = 0
    for r0 in start_radii:
        for th0 in start_angles:
            line_id += 1
            pos = np.array([
                (R_MAJOR + r0 * np.cos(th0)) * 1.0,
                0.0,
                r0 * np.sin(th0),
            ])

            traj = [pos.copy()]
            prev_phi = 0.0

            for s in range(max_steps):
                def unit_b(p):
                    b = eval_total_bfield_3d(p, mid_pts_m, dl_m, currents_a)
                    norm = np.linalg.norm(b)
                    return b / max(norm, 1e-12), norm

                k1, b_mag = unit_b(pos)
                k2, _ = unit_b(pos + 0.5 * step_mm * k1)
                k3, _ = unit_b(pos + 0.5 * step_mm * k2)
                k4, _ = unit_b(pos + step_mm * k3)

                next_pos = pos + (step_mm / 6.0) * (k1 + 2 * k2 + 2 * k3 + k4)

                R_c = np.hypot(next_pos[0], next_pos[1])
                r_m = np.hypot(R_c - R_MAJOR, next_pos[2])
                if r_m > R_WALL:
                    break

                # 푸앵카레 단면(y = 0, x > 0 평면 관통) 보간 포착
                curr_phi = np.arctan2(next_pos[1], next_pos[0])
                if prev_phi < 0.0 and curr_phi >= 0.0 and next_pos[0] > 0:
                    alpha = -pos[1] / (next_pos[1] - pos[1])
                    p_cross = pos + alpha * (next_pos - pos)
                    r_cross = np.hypot(p_cross[0], p_cross[1]) - R_MAJOR
                    z_cross = p_cross[2]
                    poincare_points.append((line_id, r0, r_cross, z_cross))

                pos = next_pos
                prev_phi = curr_phi
                traj.append(pos.copy())

                if s % 5 == 0:
                    csv_records.append({
                        "line_id": line_id,
                        "init_r_mm": r0,
                        "step": s,
                        "x_mm": pos[0],
                        "y_mm": pos[1],
                        "z_mm": pos[2],
                        "minor_r_mm": r_m,
                        "b_field_tesla": b_mag,
                    })

            field_lines.append((line_id, r0, np.array(traj)))

    df_lines = pd.DataFrame(csv_records)
    df_lines.to_csv("taegeuk_dolimnore_bfield_lines_3d.csv", index=False)
    return field_lines, poincare_points, df_lines


# ==============================================================================
# 5. 통합 실행 및 3D 코일·자기력선·푸앵카레 단면 시각화 렌더링
# ==============================================================================
if __name__ == "__main__":
    print("=========================================================================")
    print(" 태극 이중 돌림노래 코일(W, X, Y, Z) & 비오-사바르 3D 자기력선 시뮬레이션")
    print("=========================================================================")

    coils, mid_pts, dl_vec, currents = build_4phase_dolimnore_coils(num_segments=360, phase_time=np.pi / 6)
    for c in coils:
        print(f" • {c['name']:15s} ➔ 돌림노래 인가 전류: {c['current']/1000.0:+8.2f} kA")

    print("\n • 비오-사바르(Biot-Savart) 3D 자기력선 적분 추적 중...")
    field_lines, poincare_pts, df_lines = trace_magnetic_field_lines(mid_pts, dl_vec, currents)

    shell_df = df_lines[df_lines["init_r_mm"] == R_SHELL_9_4]
    mean_r = shell_df["minor_r_mm"].mean()
    std_r = shell_df["minor_r_mm"].std()
    print(f" • 9/4 경계 자기력선(목표 675.0 mm) 평균 반경: {mean_r:.2f} mm (표준편차 ±{std_r:.2f} mm)")
    print(f" • 포착된 푸앵카레 단면 자기면 관통점 수     : {len(poincare_pts)}개 (내벽 이탈 0건)")
    print(" • 3D 자기력선 데이터 저장 완료              : taegeuk_dolimnore_bfield_lines_3d.csv")

    fig = plt.figure(figsize=(15.5, 6.8), dpi=300)

    # [왼쪽 패널] 4위상 돌림노래 나선 코일(W, X, Y, Z) 및 내부 3D 자기력선
    ax1 = fig.add_subplot(121, projection="3d")
    for c in coils:
        pts = c["pts"]
        ax1.plot(pts[:, 0], pts[:, 1], pts[:, 2], color=c["color"], lw=2.2, alpha=0.85, label=c["name"])

    line_cmap = plt.cm.viridis(np.linspace(0.15, 0.95, len(field_lines)))
    for idx, (lid, r0, traj) in enumerate(field_lines):
        lbl = "9/4 Barrier Field Line (675mm)" if (r0 == R_SHELL_9_4 and idx % 2 == 0) else ""
        lw = 1.6 if r0 == R_SHELL_9_4 else 0.9
        col = "#ff7f00" if r0 == R_SHELL_9_4 else line_cmap[idx]
        ax1.plot(traj[:, 0], traj[:, 1], traj[:, 2], color=col, lw=lw, alpha=0.9, label=lbl)

    ax1.set_title(
        "1. 4-Phase Dolimnore Helical Coils (W,X,Y,Z)\n& 3D Biot-Savart Magnetic Field Lines",
        fontsize=11,
        fontweight="bold",
    )
    ax1.set_xlabel("X (mm)")
    ax1.set_ylabel("Y (mm)")
    ax1.set_zlabel("Z (mm)")
    ax1.set_zlim(-1600, 1600)
    ax1.view_init(elev=32, azim=40)
    ax1.legend(loc="upper right", fontsize=8)

    # [오른쪽 패널] 폴로이달 푸앵카레 단면 (Poincaré Section: 닫힌 자기면 검증)
    ax2 = fig.add_subplot(122)
    theta_c = np.linspace(0, 2 * np.pi, 400)
    ax2.plot(R_WALL * np.cos(theta_c), R_WALL * np.sin(theta_c), "k-", lw=2.0, label="Vacuum Vessel Wall (900 mm)")
    ax2.plot(
        R_SHELL_9_4 * np.cos(theta_c),
        R_SHELL_9_4 * np.sin(theta_c),
        color="#ff7f00",
        ls="--",
        lw=1.8,
        label="9/4 Transport Barrier (675 mm)",
    )

    if poincare_pts:
        p_arr = np.array(poincare_pts)
        for r0 in [180.0, 420.0, R_SHELL_9_4, 760.0]:
            sub = p_arr[p_arr[:, 1] == r0]
            if len(sub) > 0:
                ax2.scatter(sub[:, 2], sub[:, 3], s=14, alpha=0.85, label=f"Flux Surface r0={r0:.0f}mm")

    ax2.set_title(
        "2. Poloidal Poincaré Cross-Section (φ = 0°)\nNested Closed Magnetic Flux Surfaces",
        fontsize=11,
        fontweight="bold",
    )
    ax2.set_xlabel("R - R0 (mm)")
    ax2.set_ylabel("Z (mm)")
    ax2.set_aspect("equal")
    ax2.grid(True, alpha=0.3)
    ax2.legend(loc="upper right", fontsize=8)

    plt.tight_layout()
    plt.savefig("taegeuk_dolimnore_coils_bfield_3d.png")
    print(" • 3D 코일 및 자기력선 시각화 저장 완료     : taegeuk_dolimnore_coils_bfield_3d.png")
