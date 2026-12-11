// 이중 방어선 9/4 인터록 복원

#[derive(Debug, PartialEq, Eq)]
pub enum InterlockState {
    Normal,        // r >= r_limit (225 mm 이상: 정상 운전)
    ActiveRestore, // r_floor <= r < r_limit (100 ~ 225 mm: 9/4 경계 침범 -> AESA 척력 자동 증폭)
    EmergencyCut,  // r < r_floor (100 mm 미만: 바닥 경계 침범 -> 2 ns 0 W 물리 차단)
}

/// 제곱근/나눗셈 0%로 r_limit^2 = (4 + 1 + 1/16) * r_floor^2 및 이중 방어선 판정
#[inline]
pub fn hw_check_9_4_interlock(
    r_plasma_from_wall_um: u64,
    r_floor_um: u64,
) -> (InterlockState, u128, u128) {
    let r_sq = (r_plasma_from_wall_um as u128) * (r_plasma_from_wall_um as u128);
    let r_floor_sq = (r_floor_um as u128) * (r_floor_um as u128);

    // 36비트 이상 무손실 수용: r_limit^2 = (r_floor^2 << 2) + r_floor^2 + (r_floor^2 >> 4)
    let r_limit_sq = (r_floor_sq << 2) + r_floor_sq + (r_floor_sq >> 4);

    let state = if r_sq < r_floor_sq {
        InterlockState::EmergencyCut
    } else if r_sq < r_limit_sq {
        InterlockState::ActiveRestore
    } else {
        InterlockState::Normal
    };

    (state, r_sq, r_limit_sq)
}
