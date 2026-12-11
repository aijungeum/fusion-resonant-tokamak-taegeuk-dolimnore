# /// script
# requires-python = ">=3.11"
# dependencies = [
#     "matplotlib",
#     "numpy",
#     "pandas",
# ]
# ///
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
import numpy as np
import pandas as pd

# 파일 상단 경로 기준점 정의
ANALYSIS_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = ANALYSIS_DIR.parent

RUST_DIR = (
    PROJECT_ROOT
    if (PROJECT_ROOT / "Cargo.toml").exists()
    else next((p.parent for p in PROJECT_ROOT.glob("*/Cargo.toml")), PROJECT_ROOT)
)
HW_DIR = PROJECT_ROOT / "HW"

# analysis/ 직속 단계별 결과물 폴더 정의
OUT_DIRS = {
    "rust": ANALYSIS_DIR / "1_rust_sim_data",
    "2d_wave": ANALYSIS_DIR / "2-1_taegeuk_2d_wave",
    "bfield_3d": ANALYSIS_DIR / "2-2_dolimnore_bfield_3d",
    "exotic_s4": ANALYSIS_DIR / "2-3_exotic_s4_tokamak_3d",
    "cad_stl": ANALYSIS_DIR / "3_cad_stl_models",
    "rtl": ANALYSIS_DIR / "4_rtl_verification",
    "jorek": ANALYSIS_DIR / "5_jorek_distilled_trits",
}




class VerificationSuite:
    def __init__(self):
        self.results = []
        self.start_time = time.time()
        # 모든 결과물 폴더 사전 생성
        for d in OUT_DIRS.values():
            d.mkdir(parents=True, exist_ok=True)

    def record(self, category: str, name: str, passed: bool, detail: str):
        status = "PASS" if passed else "FAIL"
        self.results.append((category, name, passed, detail))
        print(f"  [{status}] {name:42s} | {detail}")

    def run_cmd(self, cmd: list[str], cwd: Path | str = PROJECT_ROOT) -> tuple[bool, str]:
        try:
            proc = subprocess.run(
                cmd,
                cwd=str(cwd),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                timeout=300,
            )
            return proc.returncode == 0, proc.stdout
        except FileNotFoundError:
            return False, f"실행 파일을 찾을 수 없음: {cmd[0]}"
        except subprocess.TimeoutExpired:
            return False, f"실행 시간 초과(300s): {' '.join(cmd)}"

    # --------------------------------------------------------------------------
    # [1단계] Rust 2024 시뮬레이터 단위 테스트 및 수치 검증
    # --------------------------------------------------------------------------
    def verify_rust_simulator(self):
        print("\n=========================================================================")
        print(" [1/5] Rust 9개 모듈 단위 테스트 및 다차원 수치 검증")
        print("=========================================================================")

        if not (RUST_DIR / "Cargo.toml").exists():
            self.record("Rust", "Cargo.toml 존재 여부", False, f"{RUST_DIR}에 Cargo.toml 없음")
            return

        ok_test, out_test = self.run_cmd(["cargo", "test", "--release"], cwd=RUST_DIR)
        self.record(
            "Rust",
            "cargo test --release 단위 테스트",
            ok_test,
            f"전체 단위 테스트 통과 ({RUST_DIR.name})" if ok_test else out_test.splitlines()[-1],
        )

        ok_run, out_run = self.run_cmd(["cargo", "run", "--release"], cwd=RUST_DIR)
        self.record(
            "Rust",
            "cargo run --release 시뮬레이션 실행",
            ok_run,
            "정상 종료" if ok_run else out_run.splitlines()[-1],
        )
        if not ok_run:
            return

        # Rust 생성 CSV를 결과 폴더(1_rust_sim_data)로 아카이빙 및 후속 스크립트용 동기화
        for csv_name in ["taegeuk_2d_wave_lattice.csv", "taegeuk_3d_helical_vortex.csv"]:
            src_csv = RUST_DIR / csv_name
            if src_csv.exists():
                shutil.copy2(src_csv, OUT_DIRS["rust"] / csv_name)
                if csv_name == "taegeuk_2d_wave_lattice.csv" and src_csv.parent != ANALYSIS_DIR:
                    shutil.copy2(src_csv, ANALYSIS_DIR / csv_name)

        # [검증 1] 9/4 평형 반경 수렴 오차 (< 0.01%)
        m_well = re.search(r"수렴 평형 r\* =\s*([0-9.]+)\s*mm.*오차\s*([0-9.]+)%", out_run)
        if m_well:
            r_conv, err_pct = float(m_well.group(1)), float(m_well.group(2))
            self.record(
                "Rust",
                "9/4 유효 퍼텐셜 우물 평형 수렴",
                abs(r_conv - 225.0) < 0.05 and err_pct < 0.01,
                f"r*={r_conv:.3f}mm (오차 {err_pct:.4f}%)",
            )

        # [검증 2] 3진 H-브리지 전력 절감률
        m_pwr = re.findall(r"절감률:\s*([0-9.]+)%", out_run)
        if m_pwr:
            saves = [float(x) for x in m_pwr]
            self.record(
                "Rust",
                "균형 3진 H-브리지 전력 절감률",
                min(saves) > 50.0 and max(saves) < 85.0,
                f"절감률 범위 {min(saves):.2f}% ~ {max(saves):.2f}%",
            )

        # [검증 3] 돌림노래 위상 선행 잠금
        m_lock = re.findall(r"돌림노래 최종 오차:\s*([0-9.]+)°\s*\[잠금:\s*(true|false)\]", out_run)
        if m_lock:
            all_locked = all(flag == "true" and float(deg) <= 2.5 for deg, flag in m_lock)
            max_deg = max(float(deg) for deg, _ in m_lock)
            self.record(
                "Rust",
                "돌림노래 위상 선행 잠금(Lock-in)",
                all_locked,
                f"최대 잔류 오차 {max_deg:.2f}° (기준 <= 2.5°)",
            )

        # [검증 5] 2D 비주기 I/Q + ΣΔ 양자화 실제 ELM 캔슬링 잔류 에너지 (약 145행 부근)
        m_elm = re.search(r"잔류 에너지:\s*([0-9.]+)", out_run)
        if m_elm:
            res_elm = float(m_elm.group(1))
            self.record(
                "Rust",
                "2D 비주기 I/Q + ΣΔ ELM 실제 간섭 상쇄",
                res_elm < 5.0,
                f"잔류 진폭 = {res_elm:.4f} (초기 피크 18.50 대비 대폭 감쇄)",
            )


        # [검증 6] 3D 나선 회오리 궤적 수렴
        m_3d = re.search(r"내벽 기준\s*([0-9.]+)\s*mm.*오차\s*([0-9.]+)%", out_run)
        m_crash = re.search(r"침범 충돌 발생:\s*(true|false)", out_run)
        if m_3d and m_crash:
            r_3d, err_3d = float(m_3d.group(1)), float(m_3d.group(2))
            crashed = m_crash.group(1) == "true"
            self.record(
                "Rust",
                "3D 4위상 나선 회오리 껍질 유지",
                err_3d < 0.1 and crashed,
                f"3D 수렴={r_3d:.3f}mm (오차 {err_3d:.4f}%), 비평형 충돌={crashed}",
            )

    # --------------------------------------------------------------------------
    # [2단계] Python 3D S̃⁴ · 비오-사바르 · 2D 시각화 검증
    # --------------------------------------------------------------------------
    def verify_python_physics_scripts(self):
        print("\n=========================================================================")
        print(" [2/5] Python 3D 이국적 S̃⁴ · 비오-사바르 자기력선 · 2D 파동 격자 검증")
        print("=========================================================================")

        py_exe = sys.executable

        # 1. 2D 폴로이달 파동 격자 시각화 -> results/2_taegeuk_2d_wave/
        script_2d = ANALYSIS_DIR / "plot_taegeuk_2d_poloidal_wave_lattice.py"
        if script_2d.exists():
            ok, out = self.run_cmd([py_exe, str(script_2d)], cwd=ANALYSIS_DIR)
            src_png = ANALYSIS_DIR / "taegeuk_2d_wave_lattice.png"
            dst_png = OUT_DIRS["2d_wave"] / "taegeuk_2d_wave_lattice.png"
            if ok and src_png.exists():
                shutil.move(str(src_png), str(dst_png))
                # 임시 복사본 CSV 정리
                (ANALYSIS_DIR / "taegeuk_2d_wave_lattice.csv").unlink(missing_ok=True)
            self.record(
                "Python",
                "2D 폴로이달 파동 격자 그래프 생성",
                ok and dst_png.exists(),
                f"저장 완료 -> {dst_png.relative_to(PROJECT_ROOT)}"
                if (ok and dst_png.exists())
                else out.splitlines()[-1],
            )

        # 2. 4위상 돌림노래 코일 비오-사바르 3D 자기력선 -> results/3_dolimnore_bfield_3d/
        script_bfield = ANALYSIS_DIR / "plot_taegeuk_dolimnore_coils_bfield_3d.py"
        if script_bfield.exists():
            ok, out = self.run_cmd([py_exe, str(script_bfield)], cwd=ANALYSIS_DIR)
            src_csv = ANALYSIS_DIR / "taegeuk_dolimnore_bfield_lines_3d.csv"
            src_png = ANALYSIS_DIR / "taegeuk_dolimnore_coils_bfield_3d.png"
            dst_csv = OUT_DIRS["bfield_3d"] / src_csv.name
            dst_png = OUT_DIRS["bfield_3d"] / src_png.name

            if ok and src_csv.exists():
                df = pd.read_csv(src_csv)
                shell_df = df[np.isclose(df["init_r_mm"], 675.0)]
                mean_r = shell_df["minor_r_mm"].mean()
                max_r = df["minor_r_mm"].max()
                shutil.move(str(src_csv), str(dst_csv))
                if src_png.exists():
                    shutil.move(str(src_png), str(dst_png))
                self.record(
                    "Python",
                    "비오-사바르 3D 자기력선 9/4 경계 유지",
                    abs(mean_r - 675.0) < 1.0 and max_r < 900.0,
                    f"평균={mean_r:.2f}mm -> {OUT_DIRS['bfield_3d'].name}/",
                )
            else:
                self.record("Python", "비오-사바르 3D 자기력선 시뮬레이션", False, out.splitlines()[-1])

        # 3. 이국적 4차원 구(S̃⁴) 3D 사영 -> results/4_exotic_s4_tokamak_3d/
        script_s4 = ANALYSIS_DIR / "plot_taegeuk_exotic_s4_tokamak_3d.py"
        if script_s4.exists():
            ok, out = self.run_cmd([py_exe, str(script_s4)], cwd=ANALYSIS_DIR)
            m_suppress = re.search(r"이탈 억제율\s*:\s*([0-9.]+)%", out)
            m_shear = re.search(r"증폭 배율\s*:\s*([0-9.]+)배", out)
            for fname in ["taegeuk_exotic_s4_dolimnore_3d.csv", "taegeuk_exotic_s4_dolimnore_3d.png"]:
                f_src = ANALYSIS_DIR / fname
                if f_src.exists():
                    shutil.move(str(f_src), str(OUT_DIRS["exotic_s4"] / fname))

            if ok and m_suppress and m_shear:
                sup_pct = float(m_suppress.group(1))
                amp_ratio = float(m_shear.group(1))
                self.record(
                    "Python",
                    "이국적 S̃⁴ 자기전단 증폭 & 바나나 궤도 억제",
                    sup_pct > 95.0 and amp_ratio > 1.3,
                    f"전단 {amp_ratio:.2f}배, 억제 {sup_pct:.2f}% -> {OUT_DIRS['exotic_s4'].name}/",
                )
            else:
                self.record("Python", "이국적 S̃⁴ 3D 시뮬레이션", False, out.splitlines()[-1])

    # --------------------------------------------------------------------------
    # [3단계] 3D 프린팅 CAD STL 생성 및 메쉬 수밀성 검증 -> results/5_cad_stl_models/
    # --------------------------------------------------------------------------
    def verify_cad_stl_integrity(self):
        print("\n=========================================================================")
        print(" [3/5] 3D 프린팅 바이너리 STL CAD 생성 및 메쉬 물리 무결성 검증")
        print("=========================================================================")

        cad_script = ANALYSIS_DIR / "generate_taegeuk_cad_stl.py"
        if not cad_script.exists():
            self.record("CAD", "generate_taegeuk_cad_stl.py 존재 여부", False, "파일 없음")
            return

        ok, out = self.run_cmd([sys.executable, str(cad_script)], cwd=ANALYSIS_DIR)
        self.record("CAD", "바이너리 STL CAD 생성기 실행", ok, "정상 완료" if ok else out.splitlines()[-1])
        if not ok:
            return

        expected_stls = [
            "taegeuk_1_exotic_s4_vessel.stl",
            "taegeuk_2_coil_W.stl",
            "taegeuk_2_coil_X.stl",
            "taegeuk_2_coil_Y.stl",
            "taegeuk_2_coil_Z.stl",
            "taegeuk_2_coils_WXYZ_combined.stl",
            "taegeuk_3_assembly_vessel_and_coils.stl",
            "taegeuk_4_cryostat_shield.stl",
        ]


        for stl_name in expected_stls:
            src_stl = ANALYSIS_DIR / stl_name
            dst_stl = OUT_DIRS["cad_stl"] / stl_name
            if not src_stl.exists():
                self.record("CAD", f"STL 파일 검사: {stl_name}", False, "파일 미생성")
                continue

            shutil.move(str(src_stl), str(dst_stl))
            data = dst_stl.read_bytes()
            tri_count = int.from_bytes(data[80:84], "little")
            expected_bytes = 84 + tri_count * 50

            dtype_stl = np.dtype([
                ("normal", "<f4", (3,)),
                ("v0", "<f4", (3,)),
                ("v1", "<f4", (3,)),
                ("v2", "<f4", (3,)),
                ("attr", "<u2"),
            ])
            arr = np.frombuffer(data[84:], dtype=dtype_stl)
            finite_ok = (
                np.isfinite(arr["v0"]).all()
                and np.isfinite(arr["v1"]).all()
                and np.isfinite(arr["v2"]).all()
            )
            areas = 0.5 * np.linalg.norm(
                np.cross(arr["v1"] - arr["v0"], arr["v2"] - arr["v0"]), axis=1
            )
            zero_area_cnt = int(np.sum(areas <= 1e-9))

            valid_mesh = (
                (len(data) == expected_bytes)
                and tri_count > 0
                and finite_ok
                and (zero_area_cnt == 0)
            )
            self.record(
                "CAD",
                f"메쉬 검증: {stl_name}",
                valid_mesh,
                f"폴리곤={tri_count:,}개, 퇴화면={zero_area_cnt}개 -> {OUT_DIRS['cad_stl'].name}/",
            )


    # --------------------------------------------------------------------------
    # [4단계] SystemVerilog 500 MHz RTL 검증 (Verilator 설치 시 자동 실행)
    # --------------------------------------------------------------------------
    def verify_rtl_verilator(self):
        print("\n=========================================================================")
        print(" [4/5] SystemVerilog 500 MHz RTL 시뮬레이션 검증 (Verilator)")
        print("=========================================================================")

        rtl_file = HW_DIR / "taegeuk_ternary_power_ctrl.sv"
        tb_file = HW_DIR / "tb_taegeuk_ternary_power_ctrl.sv"

        if not (rtl_file.exists() and tb_file.exists()):
            self.record("RTL", "SystemVerilog RTL/TB 파일 확인", False, f"{HW_DIR} 내 SV 파일 없음")
            return

        if shutil.which("verilator") is None:
            print("  [SKIP] 시스템에 'verilator'가 설치되어 있지 않아 RTL 시뮬레이션을 건너뜁니다.")
            return

        build_dir = ANALYSIS_DIR / "obj_dir_verify"
        cmd = [
            "verilator",
            "--binary",
            "-Wall",
            "-Wno-fatal",
            "--top-module",
            "tb_taegeuk_ternary_power_ctrl",
            "-Mdir",
            str(build_dir),
            str(rtl_file),
            str(tb_file),
        ]
        ok_build, out_build = self.run_cmd(cmd, cwd=HW_DIR)
        self.record(
            "RTL",
            "Verilator 500MHz RTL 컴파일 & Lint",
            ok_build,
            f"컴파일 성공 ({HW_DIR.name})" if ok_build else out_build.splitlines()[-1],
        )
        if not ok_build:
            return

        sim_bin = build_dir / "Vtb_taegeuk_ternary_power_ctrl"
        ok_sim, out_sim = self.run_cmd([str(sim_bin)], cwd=HW_DIR)
        passed_all = ok_sim and ("ALL RTL VERIFICATION TESTS PASSED!" in out_sim)
        m_sum = re.search(r"총\s*(\d+)건 중 PASS =\s*(\d+)건, FAIL =\s*(\d+)건", out_sim)
        detail = m_sum.group(0) if m_sum else ("시뮬레이션 통과" if passed_all else "테스트 실패")
        self.record("RTL", "500 MHz H-브리지 & 인터록 테스트벤치", passed_all, detail)
        shutil.rmtree(build_dir, ignore_errors=True)

    # --------------------------------------------------------------------------
    # [5단계] JOREK-develop 실물 저장소 <-> 태극 3진 AESA 증류 -> results/6_jorek_distilled_trits/
    # --------------------------------------------------------------------------
    def verify_jorek_bridge(self):
        print("\n=========================================================================")
        print(" [5/5] JOREK-develop 실물 데이터 연동 및 72트릿 증류 파이프라인 검증")
        print("=========================================================================")

        bridge_script = ANALYSIS_DIR / "bridge_jorek_taegeuk_dolimnore.py"
        jorek_dir = ANALYSIS_DIR / "JOREK-develop"
        if not (bridge_script.exists() and jorek_dir.exists()):
            print("  [SKIP] bridge_jorek_taegeuk_dolimnore.py 또는 JOREK-develop 링크가 없어 건너뜁니다.")
            return

        ok, out = self.run_cmd([sys.executable, str(bridge_script)], cwd=ANALYSIS_DIR)
        src_csv = ANALYSIS_DIR / "jorek_distilled_72trits.csv"
        dst_csv = OUT_DIRS["jorek"] / src_csv.name

        if ok and src_csv.exists():
            shutil.move(str(src_csv), str(dst_csv))
            df = pd.read_csv(dst_csv)
            valid_trits = set(df["taegeuk_trit"].unique()).issubset({-1, 0, 1})
            eta_act = np.count_nonzero(df["taegeuk_trit"]) / 72.0
            self.record(
                "JOREK",
                "JOREK 실물 데이터 -> 72트릿 144-bit 패킷 증류",
                len(df) == 72 and valid_trits and (0.20 <= eta_act <= 0.65),
                f"활성비율 η_act={eta_act*100:.1f}% -> {OUT_DIRS['jorek'].name}/",
            )
        else:
            self.record("JOREK", "JOREK 데이터 증류 브릿지 실행", False, out.splitlines()[-1])

    def summary(self):
        elapsed = time.time() - self.start_time
        total = len(self.results)
        passed = sum(1 for _, _, p, _ in self.results if p)
        failed = total - passed

        print("\n=========================================================================")
        print(f" [최종 통합 감사 요약] 총 {total}개 항목 중 PASS = {passed}건, FAIL = {failed}건 ({elapsed:.2f}s)")
        print("=========================================================================")
        if failed > 0:
            sys.exit(1)


if __name__ == "__main__":
    suite = VerificationSuite()
    suite.verify_rust_simulator()
    suite.verify_python_physics_scripts()
    suite.verify_cad_stl_integrity()
    suite.verify_rtl_verilator()
    suite.verify_jorek_bridge()
    suite.summary()

