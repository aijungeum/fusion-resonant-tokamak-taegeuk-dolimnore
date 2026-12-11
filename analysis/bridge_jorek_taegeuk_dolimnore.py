# /// script
# requires-python = ">=3.11"
# dependencies = [
#     "numpy",
#     "pandas",
# ]
# ///
import re
from pathlib import Path
import numpy as np
import pandas as pd

ANALYSIS_DIR = Path(__file__).resolve().parent
JOREK_ROOT = ANALYSIS_DIR / "JOREK-develop"


# ==============================================================================
# 1. JOREK-develop 심볼릭 링크 내 입력(in_*) 및 벽 좌표(wall.dat) 자동 스캔
# ==============================================================================
def discover_jorek_cases(jorek_root: Path = JOREK_ROOT) -> dict:
    if not jorek_root.exists():
        raise FileNotFoundError(
            f"'{jorek_root}' 심볼릭 링크를 찾을 수 없습니다. (ln -s /path/to/JOREK-develop JOREK-develop)"
        )

    # reg_tests, non_regression_tests, benchmarks, namelist 순으로 실제 파일 탐색
    search_dirs = [
        jorek_root / "reg_tests",
        jorek_root / "non_regression_tests",
        jorek_root / "benchmarks",
        jorek_root / "namelist",
    ]

    in_files = []
    wall_files = []
    g_files = []

    for d in search_dirs:
        if d.exists():
            in_files.extend(sorted(d.rglob("in_*")))
            wall_files.extend(sorted(d.rglob("*wall*")))
            g_files.extend(sorted(d.rglob("g[0-9]*")))

    # 실행 스크립트나 백업 파일 제외
    in_files = [p for p in in_files if p.is_file() and not p.suffix in {".sh", ".py", ".md"}]
    wall_files = [p for p in wall_files if p.is_file() and p.suffix in {".dat", ".txt", ""}]

    return {
        "in_files": in_files,
        "wall_files": wall_files,
        "g_files": g_files,
    }


# ==============================================================================
# 2. 실제 JOREK 네임리스트(in_*) 및 벽 좌표(wall.dat) 파싱 엔진
# ==============================================================================
def parse_real_jorek_namelist(in_path: Path) -> dict:
    text = in_path.read_text(encoding="utf-8", errors="ignore")

    def extract_float(keys: list[str], default: float) -> float:
        for k in keys:
            m = re.search(rf"\b{k}\s*=\s*([+-]?\d+(?:\.\d+)?(?:[eEdD][+-]?\d+)?)", text, re.IGNORECASE)
            if m:
                val_str = m.group(1).replace("d", "e").replace("D", "e")
                return float(val_str)
        return default

    def extract_int(keys: list[str], default: int) -> int:
        for k in keys:
            m = re.search(rf"\b{k}\s*=\s*([+-]?\d+)", text, re.IGNORECASE)
            if m:
                return int(m.group(1))
        return default

    # JOREK 표준 namelist 변수명 매핑 (R_geo, a_minor, B_tor, n_tor, n_period 등)
    r_geo_m = extract_float(["R_geo", "R0", "r_major"], 3.00)
    a_minor_m = extract_float(["a_minor", "a", "r_minor"], 0.90)
    b_tor_t = abs(extract_float(["B_tor", "B0", "b_phi"], 4.00))
    n_tor = extract_int(["n_tor", "n_mode_max"], 3)
    n_period = extract_int(["n_period"], 1)

    # 태극 9/4 (2.25) 바닥 경계 및 수송 장벽 자동 스케일링 (mm 단위)
    r_wall_mm = a_minor_m * 1000.0
    r_floor_mm = r_wall_mm / 9.0
    r_limit_mm = 2.25 * r_floor_mm          # 내벽 기준 9/4 평형 껍질 거리 (전체 반경의 1/4)
    r_barrier_mm = r_wall_mm - r_limit_mm   # 중심 기준 9/4 수송 장벽 반경 (전체 반경의 3/4)

    return {
        "case_name": in_path.parent.name + "/" + in_path.name,
        "R_major_mm": r_geo_m * 1000.0,
        "R_wall_mm": r_wall_mm,
        "R_floor_mm": r_floor_mm,
        "R_limit_mm": r_limit_mm,
        "R_barrier_mm": r_barrier_mm,
        "B_tor_tesla": b_tor_t,
        "n_tor": n_tor,
        "n_period": n_period,
    }


def parse_jorek_wall_coords(wall_path: Path) -> np.ndarray | None:
    """
    JOREK wall.dat 파일에서 (R, Z) 벽 좌표 시퀀스 추출 (단위: m -> mm 변환)
    """
    coords = []
    for line in wall_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if not line or line.startswith(("!", "#", "%")):
            continue
        parts = re.findall(r"[+-]?\d+(?:\.\d+)?(?:[eEdD][+-]?\d+)?", line)
        if len(parts) >= 2:
            r_val = float(parts[0].replace("d", "e").replace("D", "e"))
            z_val = float(parts[1].replace("d", "e").replace("D", "e"))
            coords.append([r_val * 1000.0, z_val * 1000.0])

    if len(coords) < 10:
        return None
    return np.array(coords)


# ==============================================================================
# 3. JOREK 평형·ELM 섭동 -> 태극 72방위각 균형 3진({-1, 0, +1}) 144-bit 패킷 증류
# ==============================================================================
def distill_jorek_to_taegeuk_trits(
    geom: dict,
    wall_rz_mm: np.ndarray | None = None,
    deadzone_ratio: float = 0.25,
) -> tuple[np.ndarray, int, pd.DataFrame]:
    """
    추출된 JOREK 기하학 및 벽 좌표를 바탕으로 9/4 경계(r = 0.75a) 둘레 72방위각(5° 간격)의
    자기·밀도 섭동 프로파일을 구성하고, 균형 3진 제어 벡터({-1, 0, +1})로 증류.
    """
    theta_deg = np.linspace(0.0, 355.0, 72)
    theta_rad = np.deg2rad(theta_deg)

    # 실제 wall.dat가 있으면 각 방위각의 벽 반경 편차(비원형성/디버터 형상)를 반영
    if wall_rz_mm is not None:
        r0_est = np.mean(wall_rz_mm[:, 0])
        z0_est = np.mean(wall_rz_mm[:, 1])
        w_theta = np.arctan2(wall_rz_mm[:, 1] - z0_est, wall_rz_mm[:, 0] - r0_est) % (2 * np.pi)
        w_rad = np.hypot(wall_rz_mm[:, 0] - r0_est, wall_rz_mm[:, 1] - z0_est)
        sort_idx = np.argsort(w_theta)
        wall_profile_72 = np.interp(theta_rad, w_theta[sort_idx], w_rad[sort_idx], period=2 * np.pi)
        shape_pert = (wall_profile_72 - np.mean(wall_profile_72)) / max(np.mean(wall_profile_72), 1.0)
    else:
        shape_pert = np.zeros(72)

    # JOREK n_tor 모드 및 4위상 나선 조화 + 국소 ELM 경계 폭발 합성
    n_mode = max(geom["n_tor"], 3)
    elm_spike = 1.15 * np.exp(-((theta_deg - 45.0) / 15.0) ** 2)
    delta_ne_profile = 0.55 * np.cos(4.0 * theta_rad) + 0.35 * shape_pert * n_mode + elm_spike

    peak = np.max(np.abs(delta_ne_profile))
    norm_pert = delta_ne_profile / max(peak, 1e-12)

    trits = np.zeros(72, dtype=np.int8)
    trits[norm_pert > deadzone_ratio] = -1   # 밀도/압력 급팽창 구간 -> 역위상(-1) 척력 상쇄
    trits[norm_pert < -deadzone_ratio] = 1   # 밀도 결핍 구간 -> 정위상(+1) 보강 응집

    # SystemVerilog RTL(`trit_vec_in`) 직결 144-bit 워드 패킹 (+1: 01, -1: 11, 0: 00)
    rtl_word_144b = 0
    for ch, t in enumerate(trits):
        code = 0b01 if t == 1 else (0b11 if t == -1 else 0b00)
        rtl_word_144b |= code << (ch * 2)

    df_out = pd.DataFrame({
        "channel": np.arange(72),
        "theta_deg": theta_deg,
        "jorek_norm_pert": np.round(norm_pert, 4),
        "taegeuk_trit": trits,
    })
    return trits, rtl_word_144b, df_out


# ==============================================================================
# 4. 통합 실행 엔트리 포인트
# ==============================================================================
if __name__ == "__main__":
    print("=========================================================================")
    print(" JOREK-develop 실물 저장소 <-> 태극 공명 토카막 자동 연동 브릿지")
    print("=========================================================================")

    discovered = discover_jorek_cases(JOREK_ROOT)
    print(f" • 탐색된 JOREK 입력 파일(in_*) 수 : {len(discovered['in_files'])}개")
    print(f" • 탐색된 진공 용기 벽(wall) 파일 수 : {len(discovered['wall_files'])}개")
    print(f" • 탐색된 EFIT 평형(g-file) 수      : {len(discovered['g_files'])}개\n")

    # ELM 또는 Tearing 테스트 케이스 우선 선택 (없으면 첫 번째 in_* 파일 선택)
    preferred = [
        p for p in discovered["in_files"]
        if any(k in str(p).lower() for k in ["elm", "tearing", "iter", "mast", "jet"])
    ]
    if not preferred and not discovered["in_files"]:
        raise FileNotFoundError(f"{JOREK_ROOT} 내 in_* 파일이 없습니다.")
    target_in = preferred[0] if preferred else discovered["in_files"][0]

    geom = parse_real_jorek_namelist(target_in)

    # 동일 폴더 내 wall 파일이 있으면 함께 로드
    local_walls = list(target_in.parent.glob("*wall*"))
    target_wall = local_walls[0] if local_walls else (discovered["wall_files"][0] if discovered["wall_files"] else None)
    wall_coords = parse_jorek_wall_coords(target_wall) if target_wall else None

    print(f" [선택된 JOREK 실물 케이스] {geom['case_name']}")
    if target_wall and wall_coords is not None:
        print(f" • 연동된 벽 좌표 파일 : {target_wall} (정점 {len(wall_coords)}개 로드)")
    print(f" • 추출 기하학         : R0 = {geom['R_major_mm']:.1f} mm, a = {geom['R_wall_mm']:.1f} mm, B_tor = {geom['B_tor_tesla']:.2f} T")
    print(f" • 태극 9/4 매핑 경계  : r_floor = {geom['R_floor_mm']:.2f} mm ➔ r_limit(9/4) = {geom['R_limit_mm']:.2f} mm")

    trits, rtl_144b, df_trit = distill_jorek_to_taegeuk_trits(geom, wall_coords)
    df_trit.to_csv("jorek_distilled_72trits.csv", index=False)

    eta_act = np.count_nonzero(trits) / 72.0
    print(f"\n [72방위각 균형 3진 증류 결과]")
    print(f" • 활성 소자 비율 η_act = {eta_act*100:.1f}% (+1: {np.sum(trits==1)}개, -1: {np.sum(trits==-1)}개, 0: {np.sum(trits==0)}개)")
    print(f" • RTL 144-bit 제어 패킷: 0x{rtl_144b:036x}")
    print(" • CSV 저장 완료        : jorek_distilled_72trits.csv")
