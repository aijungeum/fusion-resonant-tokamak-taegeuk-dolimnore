# /// script
# requires-python = ">=3.11"
# dependencies = [
#     "matplotlib",
#     "numpy",
#     "pandas",
# ]
# ///
from pathlib import Path
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt

ANALYSIS_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = ANALYSIS_DIR.parent

# CSV 위치 자동 탐색 (analysis/ -> 루트 -> Rust 크레이트 폴더 순)
csv_candidates = [
    ANALYSIS_DIR / "taegeuk_2d_wave_lattice.csv",
    PROJECT_ROOT / "taegeuk_2d_wave_lattice.csv",
    *PROJECT_ROOT.glob("*/taegeuk_2d_wave_lattice.csv"),
]
csv_file = next((p for p in csv_candidates if p.exists()), None)
if csv_file is None:
    raise FileNotFoundError("taegeuk_2d_wave_lattice.csv를 찾을 수 없습니다. cargo run --release를 먼저 실행하세요.")

#
df = pd.read_csv(csv_file)
N = int(np.sqrt(len(df)))
X = df["x_mm"].values.reshape(N, N)
Y = df["y_mm"].values.reshape(N, N)
Z = df["rf_amplitude"].values.reshape(N, N)

fig, ax = plt.subplots(figsize=(7, 6), dpi=300)
im = ax.pcolormesh(X, Y, Z, cmap="RdBu_r", vmin=-10, vmax=18, shading="auto")

# 진공 용기 내벽(900mm) 및 9/4 수송 장벽(675mm) 경계선 표시
theta = np.linspace(0, 2 * np.pi, 500)
ax.plot(900 * np.cos(theta), 900 * np.sin(theta), "k-", lw=2, label="Wall (900 mm)")
ax.plot(675 * np.cos(theta), 675 * np.sin(theta), "c--", lw=1.5, label="9/4 Barrier (675 mm)")

plt.colorbar(im, ax=ax, label="RF Interference Amplitude")
ax.set_title("Taegeuk 2D Poloidal Wave Lattice (+1 Pinch & -1 9/4 Barrier)")
ax.set_xlabel("X (mm)")
ax.set_ylabel("Y (mm)")
ax.set_aspect("equal")
ax.legend(loc="upper right")
plt.tight_layout()
plt.savefig(ANALYSIS_DIR / "taegeuk_2d_wave_lattice.png")
