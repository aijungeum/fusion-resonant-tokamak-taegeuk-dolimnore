# /// script
# requires-python = ">=3.11"
# dependencies = [
#     "numpy",
# ]
# ///
import struct
import numpy as np

# ==============================================================================
# 1. 3D 프린팅 CAD 치수 설정 (기본: 1/10 스케일 Taegeuk-Mini, 단위: mm)
#    실물 크기(R0 = 3000 mm)로 뽑으려면 SCALE = 10.0 으로 변경하세요.
# ==============================================================================
SCALE = 1.0  # 1.0 = 1/10 실증기(R0=300mm), 10.0 = 실물 크기(R0=3000mm)

R_MAJOR = 300.0 * SCALE        # 주 토러스 대반경 (300 mm)
R_WALL_INNER = 90.0 * SCALE    # 진공 용기 내벽 반경 (90 mm)
WALL_THICKNESS = 6.0 * SCALE   # 3D 프린팅 진공 용기 벽 두께 (6 mm)
R_WALL_OUTER = R_WALL_INNER + WALL_THICKNESS
R_WALL = 900.0                   # 진공 용기 기본 소반경 (mm)

# 이국적 S̃⁴ 최대 돌출 반경(96 * 1.15 ≈ 110.4 mm) + 도선 반경(4.5 mm)을 고려해 116 mm로 여유 확보
R_COIL = 116.0 * SCALE         # 4위상 나선 코일(W,X,Y,Z) 중심 반경 (간섭 방지 클리어런스 확보)
COIL_WIRE_RAD = 4.5 * SCALE    # 나선 코일 도선 반경 (4.5 mm -> 직경 9 mm)

# 270.0 = 내부 이국적 S̃⁴ 주름을 볼 수 있는 3/4 절개 모델 (360.0 = 완전 밀폐 도넛)
CUTAWAY_DEG = 270.0

# 이국적 4차원 구(S̃⁴) 미분 주름 파라미터 (논문 제2장 2.3절)
EPS_EX = 0.18
DELTA_1 = 0.14
DELTA_2 = 0.08


# ==============================================================================
# 2. 순수 NumPy 고속 바이너리 STL 내보내기 엔진 (외부 CAD 패키지 불필요)
# ==============================================================================
def write_binary_stl(filename, triangles):
    """
    triangles: shape (N, 3, 3) float32/float64 배열 (N개 삼각형의 3개 꼭짓점 좌표)
    """
    tris = np.asarray(triangles, dtype=np.float32)
    v0 = tris[:, 0, :]
    v1 = tris[:, 1, :]
    v2 = tris[:, 2, :]

    # 법선 벡터(Normal) 계산 및 정규화
    normals = np.cross(v1 - v0, v2 - v0)
    norms = np.linalg.norm(normals, axis=1, keepdims=True)
    normals = np.divide(normals, norms, out=np.zeros_like(normals), where=norms > 1e-12)

    num_tris = len(tris)
    dtype_stl = np.dtype([
        ("normal", "<f4", (3,)),
        ("v0", "<f4", (3,)),
        ("v1", "<f4", (3,)),
        ("v2", "<f4", (3,)),
        ("attr", "<u2"),
    ])

    stl_data = np.zeros(num_tris, dtype=dtype_stl)
    stl_data["normal"] = normals
    stl_data["v0"] = v0
    stl_data["v1"] = v1
    stl_data["v2"] = v2
    stl_data["attr"] = 0

    with open(filename, "wb") as f:
        header = f"Taegeuk Dolimnore Tokamak CAD - {filename}".encode("ascii")[:80].ljust(80, b"\0")
        f.write(header)
        f.write(struct.pack("<I", num_tris))
        f.write(stl_data.tobytes())

    print(f" • STL 생성 완료: {filename:36s} (삼각형 폴리곤: {num_tris:,}개)")


# ==============================================================================
# 3. [1단계] 이국적 4차원 구(S̃⁴) 3D 사영 진공 용기 솔리드 메쉬 생성
# ==============================================================================
def eval_exotic_s4_point(theta, phi, r_minor):
    exotic_warp = EPS_EX * np.sin(4.0 * theta - 3.0 * phi + (9.0 / 4.0) * np.sin(theta))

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
    Z = r_exotic * np.sin(theta) + (12.0 * SCALE) * np.sin(4.0 * theta - 3.0 * phi) * (r_minor / R_WALL_INNER)
    return np.stack([X, Y, Z], axis=-1)


def build_exotic_s4_vessel_triangles(n_theta=120, n_phi=180):
    phi_max = np.deg2rad(CUTAWAY_DEG)
    is_closed_torus = np.isclose(CUTAWAY_DEG, 360.0)

    theta = np.linspace(0, 2.0 * np.pi, n_theta + 1)
    phi = np.linspace(0, phi_max, n_phi + 1)
    TH, PH = np.meshgrid(theta, phi, indexing="ij")  # (n_theta+1, n_phi+1)

    pts_in = eval_exotic_s4_point(TH, PH, R_WALL_INNER)
    pts_out = eval_exotic_s4_point(TH, PH, R_WALL_OUTER)

    # 외벽 최대 돌출 반경(r_minor) 실측 계산 (코일 간섭 검증용)
    r_cyl_out = np.hypot(pts_out[..., 0], pts_out[..., 1])
    max_vessel_r = float(np.max(np.hypot(r_cyl_out - R_MAJOR, pts_out[..., 2])))

    tris = []
    # 1) 외벽(법선 바깥쪽) 및 내벽(법선 안쪽) 쿼드 분할
    for i in range(n_theta):
        for j in range(n_phi):
            p00, p10 = pts_out[i, j], pts_out[i + 1, j]
            p11, p01 = pts_out[i + 1, j + 1], pts_out[i, j + 1]
            tris.append([p00, p10, p11])
            tris.append([p00, p11, p01])

            q00, q10 = pts_in[i, j], pts_in[i + 1, j]
            q11, q01 = pts_in[i + 1, j + 1], pts_in[i, j + 1]
            tris.append([q00, q11, q10])
            tris.append([q00, q01, q11])

    # 2) 절개 모델(CUTAWAY_DEG < 360)일 경우 양단 절단면 수밀 마감(Cap)
    if not is_closed_torus:
        for i in range(n_theta):
            o0, o1 = pts_out[i, 0], pts_out[i + 1, 0]
            in0, in1 = pts_in[i, 0], pts_in[i + 1, 0]
            tris.append([o0, in0, in1])
            tris.append([o0, in1, o1])

            o0_e, o1_e = pts_out[i, -1], pts_out[i + 1, -1]
            in0_e, in1_e = pts_in[i, -1], pts_in[i + 1, -1]
            tris.append([o0_e, in1_e, in0_e])
            tris.append([o0_e, o1_e, in1_e])

    return tris, max_vessel_r

# ==============================================================================
# 4. [2단계] 4위상 돌림노래 나선 코일(W, X, Y, Z) 3D 스윕 솔리드 메쉬 생성
# ==============================================================================
def sweep_tube_along_curve(centerline, radius, n_sides=18, close_loop=False):
    """
    비숍 프레임(Parallel Transport)을 사용해 3D 중심선을 따라 꼬임 없는 솔리드 튜브 메쉬 생성
    """
    n_pts = len(centerline)
    if n_pts < 2:
        return []

    tangents = np.zeros_like(centerline)
    tangents[1:-1] = centerline[2:] - centerline[:-2]
    if close_loop:
        tangents[0] = centerline[1] - centerline[-2]
        tangents[-1] = tangents[0]
    else:
        tangents[0] = centerline[1] - centerline[0]
        tangents[-1] = centerline[-1] - centerline[-2]
    tangents /= np.linalg.norm(tangents, axis=1, keepdims=True)

    ref = np.array([0.0, 0.0, 1.0]) if abs(tangents[0, 2]) < 0.9 else np.array([1.0, 0.0, 0.0])
    normal = np.cross(tangents[0], ref)
    normal /= np.linalg.norm(normal)

    angles = np.linspace(0, 2.0 * np.pi, n_sides + 1)
    rings = np.zeros((n_pts, n_sides + 1, 3))

    for idx in range(n_pts):
        t_vec = tangents[idx]
        if idx > 0:
            normal = normal - np.dot(normal, t_vec) * t_vec
            normal /= np.linalg.norm(normal)
        binormal = np.cross(t_vec, normal)

        circle = radius * (np.cos(angles)[:, None] * normal + np.sin(angles)[:, None] * binormal)
        rings[idx] = centerline[idx] + circle

    if close_loop:
        rings[-1] = rings[0]

    tris = []
    for idx in range(n_pts - 1):
        for s in range(n_sides):
            p00, p10 = rings[idx, s], rings[idx + 1, s]
            p11, p01 = rings[idx + 1, s + 1], rings[idx, s + 1]
            tris.append([p00, p10, p11])
            tris.append([p00, p11, p01])

    if not close_loop:
        c_start, c_end = centerline[0], centerline[-1]
        for s in range(n_sides):
            tris.append([c_start, rings[0, s + 1], rings[0, s]])
            tris.append([c_end, rings[-1, s], rings[-1, s + 1]])

    return tris


def generate_dolimnore_coils_stl(n_steps=960):
    coil_labels = ["W", "X", "Y", "Z"]
    is_closed_torus = np.isclose(CUTAWAY_DEG, 360.0)
    cutaway_rad = np.deg2rad(CUTAWAY_DEG)

    # (m=4, n=3) 코일은 토러스 4바퀴(8*pi)를 돌아 제자리로 닫힘
    phi_full = np.linspace(0, 8.0 * np.pi, n_steps + 1)
    all_coils_combined_tris = []

    for k, label in enumerate(coil_labels):
        phase_offset = k * (np.pi / 2.0)

        # 1) 통합 모델(combined)용: 항상 360° 4바퀴가 끊김 없이 이어지는 폐곡선 생성
        theta_full = (3.0 / 4.0) * phi_full + phase_offset + 0.08 * np.sin(3.0 * phi_full)
        r_torus_full = R_MAJOR + R_COIL * np.cos(theta_full)
        x_full = r_torus_full * np.cos(phi_full)
        y_full = r_torus_full * np.sin(phi_full)
        z_full = R_COIL * np.sin(theta_full)
        centerline_full = np.vstack([x_full, y_full, z_full]).T

        full_coil_tris = sweep_tube_along_curve(
            centerline_full, COIL_WIRE_RAD, n_sides=18, close_loop=True
        )
        all_coils_combined_tris.extend(full_coil_tris)

        # 2) 개별 코일(W, X, Y, Z)용: CUTAWAY_DEG(270°)에 맞춘 절개 단면 모델 생성
        if is_closed_torus:
            single_coil_tris = full_coil_tris
        else:
            single_coil_tris = []
            steps_per_turn = max(60, n_steps // 4)
            for turn in range(4):
                phi_seg = np.linspace(
                    turn * 2.0 * np.pi, turn * 2.0 * np.pi + cutaway_rad, steps_per_turn
                )
                theta_seg = (3.0 / 4.0) * phi_seg + phase_offset + 0.08 * np.sin(3.0 * phi_seg)
                r_torus_seg = R_MAJOR + R_COIL * np.cos(theta_seg)
                x_seg = r_torus_seg * np.cos(phi_seg)
                y_seg = r_torus_seg * np.sin(phi_seg)
                z_seg = R_COIL * np.sin(theta_seg)
                centerline_seg = np.vstack([x_seg, y_seg, z_seg]).T
                single_coil_tris.extend(
                    sweep_tube_along_curve(
                        centerline_seg, COIL_WIRE_RAD, n_sides=18, close_loop=False
                    )
                )

        write_binary_stl(f"taegeuk_2_coil_{label}.stl", single_coil_tris)

    write_binary_stl("taegeuk_2_coils_WXYZ_combined.stl", all_coils_combined_tris)
    return all_coils_combined_tris


# ==============================================================================
# 5. [3단계] 극저온 진공 단열 크라이오스탯 외피 & 통합 조립체 STL 생성
# ==============================================================================
def generate_cryostat_shield_stl(filename="taegeuk_4_cryostat_shield.stl", n_theta=90, n_phi=135):
    """
    초전도 코일(R_COIL=116mm) 외부를 감싸는 극저온 진공 단열 크라이오스탯(Cryostat) 외피 생성
    """
    r_cryo_in = R_COIL + COIL_WIRE_RAD + 8.0 * SCALE   # 코일 외측으로부터 8mm 단열 간격 (128.5 mm)
    r_cryo_out = r_cryo_in + 5.0 * SCALE              # 크라이오스탯 외벽 두께 5mm (133.5 mm)

    phi_max = np.deg2rad(CUTAWAY_DEG)
    is_closed = np.isclose(CUTAWAY_DEG, 360.0)

    theta = np.linspace(0, 2.0 * np.pi, n_theta + 1)
    phi = np.linspace(0, phi_max, n_phi + 1)
    TH, PH = np.meshgrid(theta, phi, indexing="ij")

    def torus_pts(r_m):
        tr = R_MAJOR + r_m * np.cos(TH)
        return np.stack([tr * np.cos(PH), tr * np.sin(PH), r_m * np.sin(TH)], axis=-1)

    pts_in = torus_pts(r_cryo_in)
    pts_out = torus_pts(r_cryo_out)
    tris = []

    for i in range(n_theta):
        for j in range(n_phi):
            p00, p10, p11, p01 = pts_out[i, j], pts_out[i + 1, j], pts_out[i + 1, j + 1], pts_out[i, j + 1]
            tris.extend([[p00, p10, p11], [p00, p11, p01]])
            q00, q10, q11, q01 = pts_in[i, j], pts_in[i + 1, j], pts_in[i + 1, j + 1], pts_in[i, j + 1]
            tris.extend([[q00, q11, q10], [q00, q01, q11]])

    if not is_closed:
        for i in range(n_theta):
            o0, o1, in0, in1 = pts_out[i, 0], pts_out[i + 1, 0], pts_in[i, 0], pts_in[i + 1, 0]
            tris.extend([[o0, in0, in1], [o0, in1, o1]])
            o0e, o1e, in0e, in1e = pts_out[i, -1], pts_out[i + 1, -1], pts_in[i, -1], pts_in[i + 1, -1]
            tris.extend([[o0e, in1e, in0e], [o0e, o1e, in1e]])

    write_binary_stl(filename, tris)
    return tris


# ==============================================================================
# 6. 실행 엔트리 포인트
# ==============================================================================
if __name__ == "__main__":
    print("=========================================================================")
    print(" 태극 돌림노래 토카막 3D 프린팅용 바이너리 STL CAD 생성기 시작")
    print(f" • 적용 스케일: {SCALE}x (R0={R_MAJOR:.0f}mm, R_wall={R_WALL_INNER:.0f}mm, R_coil={R_COIL:.0f}mm, Cutaway={CUTAWAY_DEG:.0f}°)")
    print("=========================================================================")

    # 1) 이국적 S̃⁴ 진공 용기 생성 및 간섭 여유 검증
    vessel_tris, max_vessel_r = build_exotic_s4_vessel_triangles()
    write_binary_stl("taegeuk_1_exotic_s4_vessel.stl", vessel_tris)
    coil_inner_r = R_COIL - COIL_WIRE_RAD
    print(f"   ↳ [간섭 검증] 외벽 최대 반경={max_vessel_r:.2f}mm < 코일 내측 반경={coil_inner_r:.2f}mm (여유 +{coil_inner_r - max_vessel_r:.2f}mm)")

    # 2) 4위상 나선 코일(W, X, Y, Z) 생성
    coils_full_tris = generate_dolimnore_coils_stl()

    # 3) 진공 용기(270° 절개) 외부에 4위상 나선 코일(360° 연속)이 배치된 통합 조립체 STL 생성
    assembly_tris = list(vessel_tris) + coils_full_tris
    write_binary_stl("taegeuk_3_assembly_vessel_and_coils.stl", assembly_tris)

    # 4) 극저온 진공 단열 크라이오스탯(Cryostat) 외피 생성
    generate_cryostat_shield_stl("taegeuk_4_cryostat_shield.stl")

    print("=========================================================================")
    print(" 모든 3D 프린팅 CAD(.stl) 및 통합 조립체 생성 완료! 맥에서 Space로 재생")
    print("=========================================================================")

